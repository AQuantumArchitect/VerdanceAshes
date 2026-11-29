#!/usr/bin/env python3
"""First PLAY on a fresh ship copy (issue #48): auto-SETUP or a clear message,
the PLAY.bat window stays open on a failed start, and the kernel tees a log.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from verdance_kernel.first_run import (  # noqa: E402
    bat_pauses_after_kernel_failure,
    needs_setup,
    run_setup,
    start_play_log,
)
from verdance_kernel.launcher import launch  # noqa: E402


def _fresh_ship_tree(tmp: Path) -> Path:
    """A minimal copy that looks like a just-unzipped ship: empty state, no config."""
    ws = tmp / "VerdanceAshes_v0.15.0"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("tools", "data", "mod", "scripts", "app"):
        shutil.copytree(ROOT / name, ws / name, ignore=skip)
    shutil.copy2(ROOT / "VERSION", ws / "VERSION")
    for d in ("state", "inbox", "outbox", "ledger", "playable_runs", "reports", "logs"):
        (ws / d).mkdir()
    return ws


def _campaign_archives() -> list[str]:
    pool = json.loads((ROOT / "data" / "map_pool" / "seven_maps.json").read_text(encoding="utf-8-sig"))
    return [str(m.get("archivePattern") or "") for m in pool.get("maps") or [] if m.get("archivePattern")]


def _fake_bar(tmp: Path, *, engine: bool = True) -> Path:
    bar = tmp / "Beyond-All-Reason" / "data"
    for name in ("packages", "pool", "engine", "maps"):
        (bar / name).mkdir(parents=True)
    if engine:
        (bar / "engine" / "2025.06.1").mkdir(parents=True)
        (bar / "engine" / "2025.06.1" / "spring.exe").write_bytes(b"")
        # The seven pinned archives, so SETUP's map check does not hit the network.
        for name in _campaign_archives():
            (bar / "maps" / name).write_bytes(b"")
    return bar


class PlayBatStatic(unittest.TestCase):
    def test_play_bat_pauses_when_the_kernel_exits_nonzero(self):
        text = (ROOT / "app" / "bin" / "PLAY.bat").read_text(encoding="utf-8")
        self.assertIn("verdance_kernel launch", text)
        self.assertTrue(
            bat_pauses_after_kernel_failure(text, "launch"),
            "app/bin/PLAY.bat must pause after a failed verdance_kernel launch "
            "so a shortcut double-click does not swallow the error",
        )
        # The pause after a failed launch is not only the one after a missing Python.
        launch_at = text.lower().index("verdance_kernel launch")
        self.assertIn("pause", text[launch_at:].lower())
        self.assertIn("logs\\play_", text)

    def test_join_bat_pauses_on_nonzero(self):
        text = (ROOT / "app" / "bin" / "JOIN.bat").read_text(encoding="utf-8")
        self.assertTrue(bat_pauses_after_kernel_failure(text, "join"))

    def test_missing_pause_after_launch_is_detected(self):
        # The helper must not be satisfied by the pause that only covers _env.bat.
        stub = (
            "@echo off\n"
            "call _env.bat\n"
            "if errorlevel 1 (\n"
            "  pause\n"
            "  exit /b 1\n"
            ")\n"
            '"%VERDANCE_PY%" -m verdance_kernel launch --workspace "%VERDANCE_ROOT%"\n'
            "exit /b %ERRORLEVEL%\n"
        )
        self.assertFalse(bat_pauses_after_kernel_failure(stub, "launch"))


class FreshShipLayout(unittest.TestCase):
    def test_ship_script_stages_empty_state_without_a_save(self):
        src = (ROOT / "scripts" / "ship.ps1").read_text(encoding="utf-8")
        self.assertIn('"state"', src)
        self.assertIn("New-Item -ItemType Directory", src)
        # The dist itself is a blank campaign; My Games may keep a previous save,
        # but that block copies into the install dest, not into the staged ship.
        self.assertNotIn('Copy-File (Join-Path $Workspace "state\\campaign_state.json")', src)
        self.assertNotIn('Copy-Into (Join-Path $Workspace "state")', src)

    def test_needs_setup_on_a_fresh_ship_copy(self):
        with tempfile.TemporaryDirectory() as raw:
            ws = _fresh_ship_tree(Path(raw))
            self.assertTrue(needs_setup(ws))
            self.assertFalse((ws / "state" / "campaign_state.json").is_file())
            self.assertFalse((ws / "verdance_config.json").is_file())

    def test_check_ship_dryrun_rejects_a_bundled_save_and_a_silent_play_bat(self):
        from check_ship_dryrun_v1 import check

        with tempfile.TemporaryDirectory() as raw:
            staging = Path(raw) / "VerdanceAshes_v0.15.0"
            # Minimal tree the dry-run walker accepts, plus the #48 checks.
            for rel in (
                "LICENSE",
                "NOTICE",
                "tools/_vendor/umwelt/LICENSE",
                "tools/_vendor/umwelt/__init__.py",
                "tools/_vendor/UMWELT_SNAPSHOT.txt",
            ):
                p = staging / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x\n", encoding="utf-8")
            (staging / "state").mkdir()
            (staging / "state" / "campaign_state.json").write_text("{}", encoding="utf-8")
            play = staging / "app" / "bin" / "PLAY.bat"
            play.parent.mkdir(parents=True, exist_ok=True)
            play.write_text(
                '"%VERDANCE_PY%" -m verdance_kernel launch --workspace "%VERDANCE_ROOT%"\n'
                "exit /b %ERRORLEVEL%\n",
                encoding="utf-8",
            )
            version = (ROOT / "VERSION").read_text(encoding="utf-8").split()[0]
            manifest = {
                "schemaVersion": "verdance-ship/1.0",
                "name": f"VerdanceAshes_v{version}",
                "version": version,
                "builtAt": "2026-11-28T00:00:00Z",
                "sourceCommit": "deadbeef",
                "umweltCommit": "cafe",
                "fileCount": 1,
                "playerEntry": ["SETUP.bat", "PLAY.bat"],
                "includesKernel": True,
                "includesMod": True,
                "includesPython": False,
                "includesScience": False,
                "includesUmwelt": True,
                "includesDevKit": False,
                "beliefWorks": False,
            }
            (staging / "release_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            # fileCount is wrong on purpose only if we care; the #48 checks should still fire.
            # Fix fileCount so other checks don't drown the assertion.
            n = sum(1 for p in staging.rglob("*") if p.is_file())
            manifest["fileCount"] = n - 1  # ship counts before writing the manifest
            (staging / "release_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            bad = check(staging)
            joined = "\n".join(bad)
            self.assertIn("state/campaign_state.json", joined, bad)
            self.assertTrue(any("PLAY.bat" in b and "pause" in b for b in bad), bad)


class AutoSetup(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name).resolve()
        self.ws = _fresh_ship_tree(self.tmp)
        # A leaked BAR_DATA_ROOT would make "no BAR" tests find a real install.
        self._old_bar = os.environ.get("BAR_DATA_ROOT")
        os.environ.pop("BAR_DATA_ROOT", None)

    def tearDown(self):
        if self._old_bar is None:
            os.environ.pop("BAR_DATA_ROOT", None)
        else:
            os.environ["BAR_DATA_ROOT"] = self._old_bar

    def test_without_bar_the_message_is_clear_and_nonzero(self):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = run_setup(self.ws)
        out = buf.getvalue()
        self.assertNotEqual(rc, 0)
        self.assertTrue(needs_setup(self.ws))
        self.assertIn("No Beyond All Reason data directory found", out)
        self.assertIn("SETUP.bat", out)

    def test_with_a_fake_bar_writes_state_and_config(self):
        bar = _fake_bar(self.tmp)
        os.environ["BAR_DATA_ROOT"] = str(bar)
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            # Point find/import at this tree's tools by running in-process
            # after PYTHONPATH is set for child steps; parent already has ROOT/tools.
            rc = run_setup(self.ws)
        out = buf.getvalue()
        self.assertEqual(rc, 0, out)
        self.assertFalse(needs_setup(self.ws), out)
        self.assertTrue((self.ws / "state" / "campaign_state.json").is_file(), out)
        cfg = json.loads((self.ws / "verdance_config.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(Path(cfg["barDataRoot"]), bar)
        self.assertTrue((bar / "games" / "VerdanceAshes.sdd").is_dir(), out)
        self.assertTrue((self.ws / "app" / "showoff" / "hub_state.json").is_file(), out)
        self.assertIn("SETUP finished", out)

    def test_bar_without_an_engine_says_to_launch_bar_once(self):
        bar = _fake_bar(self.tmp, engine=False)
        os.environ["BAR_DATA_ROOT"] = str(bar)
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = run_setup(self.ws)
        out = buf.getvalue()
        self.assertNotEqual(rc, 0)
        self.assertIn("Launch BAR once so it installs an engine", out)

    def test_launch_without_bar_writes_a_play_log_and_returns_nonzero(self):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = launch(self.ws, no_ui=True, enable_bridge=False, prefer_browser=True)
        out = buf.getvalue()
        self.assertNotEqual(rc, 0, out)
        logs = sorted((self.ws / "logs").glob("play_*.txt"))
        self.assertTrue(logs, f"no play log written; out={out!r}")
        body = logs[-1].read_text(encoding="utf-8")
        self.assertIn("No Beyond All Reason data directory found", body)
        self.assertTrue(body.startswith("Log: ") or "Log:" in body)


class PlayLogTee(unittest.TestCase):
    def test_tee_writes_console_and_file(self):
        with tempfile.TemporaryDirectory() as raw:
            ws = Path(raw)
            old_out, old_err = sys.stdout, sys.stderr
            log = start_play_log(ws)
            try:
                print("hello-from-play")
                print("err-line", file=sys.stderr)
            finally:
                log.close()
            sys.stdout, sys.stderr = old_out, old_err
            text = log.path.read_text(encoding="utf-8")
            self.assertIn("hello-from-play", text)
            self.assertIn("err-line", text)
            self.assertTrue(log.path.name.startswith("play_"))
            self.assertTrue(log.path.suffix == ".txt")


if __name__ == "__main__":
    unittest.main()
