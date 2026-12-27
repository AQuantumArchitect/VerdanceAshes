"""Build the public playtest feedback ZIP from player-visible text."""
from __future__ import annotations

import json
import re
import zipfile
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from verdance.common import utc_now
from verdance_kernel.paths import latest_result_path
from verdance_kernel.sortie import bar_config

MAX_MEMBER_BYTES = 4 * 1024 * 1024
MAX_INFOLOG_BYTES = 1024 * 1024

_PROFILE_PATH = (
    r'(?:[a-z]:|(?<![/\\])[/\\]{2,}[^/\\\s"<>|:]+)'
    r'(?:[/\\]+[^/\\\r\n"<>|:]+)*?[/\\]+(?:users|home)[/\\]+[^/\\\r\n"<>|:]+'
)
_ABSOLUTE_PATH = re.compile(r'^(?:[a-z]:[/\\]|/|\\\\)', re.IGNORECASE)
_BINARY_CONTROLS = re.compile(r'[\x00-\x08\x0e-\x1a\x1c-\x1f\x7f]')


def _redactor(workspace: Path, bar_roots: set[str]) -> Callable[[str], str]:
    roots = [(str(workspace), "<workspace>"), (str(Path.home()), "<home>")]
    roots.extend((root, "<bar>") for root in sorted(bar_roots))
    patterns = []
    replacements = []
    # BAR and the workspace can live inside the home folder.
    for root, replacement in sorted(roots, key=lambda pair: len(pair[0]), reverse=True):
        if not _ABSOLUTE_PATH.match(root):
            continue
        root = root.replace("\\", "/").rstrip("/")
        if not root:
            continue
        parts = root.lstrip("/").split("/")
        path = r'[/\\]+'.join(re.escape(part) for part in parts)
        if root.startswith("//"):
            path = r'(?<![/\\])[/\\]{2,}' + path
        elif root.startswith("/"):
            path = "/" + path
        patterns.append(rf'({path})(?![\w.-])')
        replacements.append(replacement)
    patterns.append(rf'({_PROFILE_PATH})')
    replacements.append("<home>")
    paths = re.compile("|".join(patterns), re.IGNORECASE)

    def redact(text: str) -> str:
        return paths.sub(lambda match: replacements[match.lastindex - 1], text)

    return redact


def _redact_json(value: Any, redact: Callable[[str], str], *, config: bool = False) -> Any:
    if isinstance(value, str):
        text = redact(value)
        # Keep the config's existing protection for absolute paths outside the known roots.
        return "<redacted path>" if config and _ABSOLUTE_PATH.match(text) else text
    if isinstance(value, list):
        return [_redact_json(item, redact, config=config) for item in value]
    if isinstance(value, dict):
        return {redact(key): _redact_json(item, redact, config=config) for key, item in value.items()}
    return value


def _banned(name: str) -> bool:
    name = name.lower()
    return name.startswith(("truth", "divergence")) or (
        name.startswith("intel.") and name != "intel.latest.json"
    )


def _newest(candidates: Iterable[Path]) -> Path | None:
    return max((path for path in candidates if path.is_file()),
               key=lambda path: (path.stat().st_mtime_ns, path.name), default=None)


def export_bundle(workspace: Path, notes: str) -> dict[str, Any]:
    included: list[str] = []
    skipped: list[str] = []
    invalid_json = object()

    def read_text(path: Path, name: str, *, tail: bool = False) -> str | None:
        try:
            with path.open("rb") as handle:
                if tail:
                    size = handle.seek(0, 2)
                    if size > MAX_INFOLOG_BYTES:
                        handle.seek(0)
                        header = handle.read(min(4096, MAX_INFOLOG_BYTES))
                        if _BINARY_CONTROLS.search(header.decode("latin-1")):
                            skipped.append(f"{name} (binary or invalid UTF-8)")
                            return None
                    handle.seek(max(0, size - MAX_INFOLOG_BYTES - 1))
                    raw = handle.read(MAX_INFOLOG_BYTES + 1)
                    if size > MAX_INFOLOG_BYTES:
                        # The first line could start mid-path or mid-character.
                        if b"\n" not in raw:
                            skipped.append(f"{name} (oversized line)")
                            return None
                        raw = raw.partition(b"\n")[2]
                else:
                    raw = handle.read(MAX_MEMBER_BYTES + 1)
                    if len(raw) > MAX_MEMBER_BYTES:
                        skipped.append(f"{name} (oversized)")
                        return None
            text = raw.decode("utf-8-sig")
            if not _BINARY_CONTROLS.search(text):
                return text
        except FileNotFoundError:
            return None
        except OSError as exc:
            skipped.append(f"{name} ({type(exc).__name__})")
            return None
        except UnicodeDecodeError:
            pass
        skipped.append(f"{name} (binary or invalid UTF-8)")
        return None

    def parse_json(name: str, text: str) -> Any:
        try:
            return json.loads(text)
        except (ValueError, RecursionError):
            skipped.append(f"{name} (invalid JSON)")
            return invalid_json

    config_name = "verdance_config.json"
    raw_config = read_text(workspace / config_name, config_name)
    # Parse JSON before redacting so escaped separators and Unicode are handled like log text.
    config = parse_json(config_name, raw_config) if raw_config is not None else invalid_json
    configured_root = config.get("barDataRoot") if isinstance(config, dict) else None
    bar_roots = {configured_root} if isinstance(configured_root, str) and configured_root else set()
    infolog = None
    try:
        bar = bar_config(workspace, config=config if isinstance(config, dict) else {})
        root = Path(bar["barDataRoot"])
        bar_roots.update((str(root), str(root.resolve())))
        infolog = _newest([Path(bar.get("infolog") or root / "infolog.txt"), *root.glob("infolog*.txt")])
    except (OSError, RuntimeError, TypeError) as exc:
        skipped.append(f"infolog ({type(exc).__name__})")
    redact = _redactor(workspace, bar_roots)

    def add_text(archive: zipfile.ZipFile, name: str, text: str, *, tail: bool = False) -> None:
        raw = redact(text).encode("utf-8", errors="replace")
        if tail and len(raw) > MAX_INFOLOG_BYTES:
            raw = raw[-MAX_INFOLOG_BYTES - 1:].partition(b"\n")[2]
        if len(raw) > MAX_MEMBER_BYTES:
            skipped.append(f"{name} (oversized)")
            return
        archive.writestr(name, raw)
        included.append(name)

    def add_json(archive: zipfile.ZipFile, name: str, value: Any) -> None:
        try:
            text = json.dumps(_redact_json(value, redact, config=name == config_name), separators=(",", ":"))
        except RecursionError:
            skipped.append(f"{name} (JSON nested too deeply)")
            return
        archive.writestr(name, text)
        included.append(name)

    def add_file(archive: zipfile.ZipFile, path: Path, name: str, *, tail: bool = False) -> None:
        text = read_text(path, name, tail=tail)
        if text is None:
            return
        if name.endswith(".json"):
            value = parse_json(name, text)
            if value is not invalid_json:
                add_json(archive, name, value)
        else:
            add_text(archive, name, text, tail=tail)

    try:
        out_dir = workspace / "export"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = out_dir / f"feedback_{stamp}.zip"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            if len(notes.encode("utf-8", errors="replace")) >= MAX_MEMBER_BYTES:
                skipped.append("notes.txt (oversized)")
            elif _BINARY_CONTROLS.search(notes):
                skipped.append("notes.txt (binary)")
            else:
                add_text(archive, "notes.txt", (notes or "(no notes)") + "\n")
            for name in (
                "state/campaign_state.json", "state/profile.json",
                "state/belief/verdance.engine.pkl.seen.json",
                "app/showoff/hub_state.json", "VERSION",
                "outbox/advance_report.v1.json", "outbox/next_mission_intent.json",
            ):
                add_file(archive, workspace / name, name)
            result = latest_result_path(workspace)
            add_file(archive, result, result.relative_to(workspace).as_posix())
            if config is not invalid_json:
                add_json(archive, config_name, config)
            for face in sorted((workspace / "outbox").glob("*.latest.json")):
                if _banned(face.name):
                    skipped.append(face.name)
                else:
                    add_file(archive, face, f"outbox/{face.name}")
            play_log = _newest((workspace / "logs").glob("play_*.txt"))
            if play_log is not None:
                add_file(archive, play_log, f"logs/{play_log.name}")
            if infolog is not None:
                add_file(archive, infolog, f"bar/{infolog.name}", tail=True)
    except (OSError, ValueError, zipfile.LargeZipFile) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "at": utc_now()}
    return {"ok": True, "at": utc_now(), "path": str(path), "included": included, "skipped": skipped}
