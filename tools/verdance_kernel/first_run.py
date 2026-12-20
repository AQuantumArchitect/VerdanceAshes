"""First-run setup that PLAY runs when a fresh copy has no campaign yet (issue #48).

A ship tree has an empty state\\ folder and no verdance_config.json. SETUP.bat
used to be a required first click; a shortcut straight to PLAY.bat printed
"no campaign yet" and the window closed before anyone could read it.

``run_setup`` does the same work SETUP.bat does, non-interactively: on Windows
it runs scripts\\player\\setup_play.ps1 -NonInteractive (auto-detect BAR, no
prompt). Elsewhere, or if PowerShell is missing, a Python path does the same
steps. If BAR cannot be found or has no engine, it prints why and returns a
non-zero code; PLAY.bat then pauses. It never prompts.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SETUP_EXIT = 5

# Written at the end of a failed first-run so PLAY.bat / the log say the same thing.
SETUP_FAIL_HINT = (
    "If SETUP could not find Beyond All Reason, run SETUP.bat yourself — "
    "it can ask for the path to BAR's data folder — then PLAY.bat again."
)


def needs_setup(workspace: str | Path) -> bool:
    """True when this copy has no campaign save or no BAR config yet."""
    ws = Path(workspace)
    return not (ws / "state" / "campaign_state.json").is_file() or not (
        ws / "verdance_config.json"
    ).is_file()


def run_setup(workspace: str | Path) -> int:
    """Run the SETUP steps non-interactively. 0 = the campaign is ready to launch."""
    ws = Path(workspace).resolve()
    print("First launch: no campaign yet. Running SETUP (the same steps as SETUP.bat)...")
    script = ws / "scripts" / "player" / "setup_play.ps1"
    if os.name == "nt" and script.is_file() and shutil.which("powershell"):
        return _run_setup_ps1(ws, script)
    return _run_setup_python(ws)


def _run_setup_ps1(ws: Path, script: Path) -> int:
    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Workspace",
        str(ws),
        "-NonInteractive",
    ]
    bar = os.environ.get("BAR_DATA_ROOT")
    if bar:
        cmd += ["-BarDataRoot", bar]
    print(f"  {script.name} -NonInteractive")
    try:
        # Forward PowerShell output through the same stream the play log tees.
        with subprocess.Popen(cmd, cwd=str(ws), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace") as setup:
            for line in setup.stdout:
                print(line, end="", flush=True)
            returncode = setup.wait()
    except OSError as e:
        print(f"SETUP could not start PowerShell ({e}).", file=sys.stderr)
        print(SETUP_FAIL_HINT, file=sys.stderr)
        return SETUP_EXIT
    if returncode != 0:
        print(f"SETUP did not finish (exit {returncode}). The lines above say why.", file=sys.stderr)
        print(SETUP_FAIL_HINT, file=sys.stderr)
        return returncode
    return _confirm_ready(ws)


def _run_setup_python(ws: Path) -> int:
    """The SETUP steps without PowerShell (tests, and a Windows box with no powershell)."""
    from verdance_kernel.sortie import find_bar_data_root, has_engine

    root = find_bar_data_root(ws)
    if not root:
        print(
            "No Beyond All Reason data directory found. Install BAR first "
            "(https://www.beyondallreason.info), then run SETUP.bat and enter the path "
            "to its 'data' folder when asked.",
            file=sys.stderr,
        )
        print(SETUP_FAIL_HINT, file=sys.stderr)
        return SETUP_EXIT
    if not has_engine(root):
        print(
            f"No engine with spring.exe found under {root}\\engine. "
            "Launch BAR once so it installs an engine, then run SETUP.bat again.",
            file=sys.stderr,
        )
        return SETUP_EXIT

    cfg = {
        "schemaVersion": "0.8",
        "barDataRoot": str(root),
        "workspace": str(ws),
        "gameType": "Verdance Ashes $VERSION",
    }
    import json

    (ws / "verdance_config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {ws / 'verdance_config.json'}")

    src = ws / "mod" / "VerdanceAshes.sdd"
    dest = Path(root) / "games" / "VerdanceAshes.sdd"
    if src.is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
        print(f"Installed mutator at {dest}")

    py = sys.executable
    env = dict(os.environ)
    tools = str(ws / "tools")
    env["PYTHONPATH"] = os.pathsep.join([tools] + [p for p in (env.get("PYTHONPATH") or "").split(os.pathsep) if p and p != tools])

    def _step(args: list[str], *, fatal: bool = True) -> int:
        r = subprocess.run([py, *args], cwd=str(ws), env=env)
        if r.returncode and fatal:
            print(f"SETUP step failed ({' '.join(args)}), exit {r.returncode}.", file=sys.stderr)
        return int(r.returncode)

    state = ws / "state" / "campaign_state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    if not state.is_file():
        rc = _step(["-m", "verdance.campaign.engine", "init-state", "--workspace", str(ws), "--write-state"])
        if rc:
            return rc
        print("Initialized a fresh campaign state (mission 1).")
    if not (ws / "outbox" / "next_mission_intent.json").is_file():
        rc = _step(["-m", "verdance.campaign.engine", "intent", "--workspace", str(ws)])
        if rc:
            return rc

    print("Campaign maps: checking BAR's maps folder, downloading any that are missing...")
    maps_rc = _step(["-m", "verdance.world.map_provisioner", "--workspace", str(ws), "--check-all"], fatal=False)
    if maps_rc:
        print("Not every campaign map could be downloaded (see above). PLAY tries again, and so does each drop.")

    print("Rebuilding hub surface...")
    rc = _step(["-m", "verdance_kernel", "rebuild", "--workspace", str(ws)])
    if rc:
        return rc
    return _confirm_ready(ws)


def _confirm_ready(ws: Path) -> int:
    if needs_setup(ws):
        print(
            "SETUP finished but the campaign is still not ready "
            "(missing state\\campaign_state.json or verdance_config.json).",
            file=sys.stderr,
        )
        return SETUP_EXIT
    print("SETUP finished. Opening the war map...")
    return 0


def bat_pauses_after_kernel_failure(text: str, command: str = "launch") -> bool:
    """True when, after the verdance_kernel <command> line, a non-zero exit is paused.

    Used by the PLAY.bat regression test and the ship dry-run check, so a shortcut
    double-click cannot swallow a failed start.
    """
    lines = text.splitlines()
    idx = None
    for i, line in enumerate(lines):
        low = line.lower()
        if "verdance_kernel" in low and command in low:
            idx = i
            break
    if idx is None:
        return False
    rest = "\n".join(lines[idx + 1 :]).lower()
    has_pause = "pause" in rest
    has_code = "errorlevel" in rest or "err%" in rest
    return has_pause and has_code


class PlayLog:
    """Tee stdout and stderr to logs/play_<timestamp>.txt and the console."""

    def __init__(self, path: Path, stdout, stderr, handle):
        self.path = path
        self._stdout = stdout
        self._stderr = stderr
        self._handle = handle

    def close(self) -> None:
        if getattr(self, "_closed", False):
            return
        self._closed = True
        try:
            self._handle.flush()
        except Exception:  # noqa: BLE001
            pass
        if sys.stdout is not self._stdout:
            sys.stdout = self._stdout
        if sys.stderr is not self._stderr:
            sys.stderr = self._stderr
        try:
            self._handle.close()
        except Exception:  # noqa: BLE001
            pass


class _Tee:
    def __init__(self, stream, handle):
        self._stream = stream
        self._handle = handle

    def write(self, s):
        if not isinstance(s, str):
            s = str(s)
        try:
            self._stream.write(s)
        except Exception:  # noqa: BLE001
            pass
        try:
            self._handle.write(s)
            self._handle.flush()
        except Exception:  # noqa: BLE001
            pass
        return len(s)

    def flush(self):
        try:
            self._stream.flush()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._handle.flush()
        except Exception:  # noqa: BLE001
            pass

    def fileno(self):
        return self._stream.fileno()

    def isatty(self):
        try:
            return self._stream.isatty()
        except Exception:  # noqa: BLE001
            return False

    @property
    def encoding(self):
        return getattr(self._stream, "encoding", "utf-8")

    def __getattr__(self, name):
        return getattr(self._stream, name)


def start_play_log(workspace: str | Path) -> PlayLog:
    ws = Path(workspace)
    log_dir = ws / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = log_dir / f"play_{ts}.txt"
    # If a file from the same second already exists, add a counter.
    if path.exists():
        n = 2
        while True:
            cand = log_dir / f"play_{ts}_{n}.txt"
            if not cand.exists():
                path = cand
                break
            n += 1
    handle = open(path, "w", encoding="utf-8", errors="replace", newline="\n")
    out, err = sys.stdout, sys.stderr
    sys.stdout = _Tee(out, handle)
    sys.stderr = _Tee(err, handle)
    print(f"Log: {path}")
    return PlayLog(path, out, err, handle)
