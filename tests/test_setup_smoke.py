#!/usr/bin/env python3
"""SETUP.bat's script, run for real on a fresh stock BAR layout (issue #30): engine\\, packages\\,
rapid\\ and pool\\, with no games\\ and no maps\\ (2026-11-01: a friend's stock install was refused for
"no games\\ folder", and BAR then fetched Greenest Fields 1.3.1, which the campaign cannot use).

scripts\\player\\setup_play.ps1 runs on a copy of the workspace. The copy's tools\\sitecustomize.py
replaces urlopen in every Python that SETUP starts, so the content service and its mirrors are fake and
no map is downloaded; a dead proxy backs that up. -BarDataRoot is always passed, so a real BAR on this
machine is never touched. Windows only (Windows PowerShell, as SETUP.bat runs it)."""
from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell") if sys.platform == "win32" else None
GAME = "Beyond All Reason test-31774-68ba3b1"

# VA_FAKE_MAPS: "serve" = one object per map, the listed mirror refuses (403) and the md5 URL serves;
# "refuse" = everything is a 403.
FAKE_NETWORK = r'''
import hashlib, io, json, os, urllib.error, urllib.parse, urllib.request
from pathlib import Path

POOL = json.loads((Path(__file__).resolve().parents[1] / "data" / "map_pool" / "seven_maps.json").read_text(encoding="utf-8-sig"))
FILES = {m["mapName"]: m["archivePattern"] for m in POOL["maps"]}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake(req, timeout=None, *a, **kw):
    url = getattr(req, "full_url", str(req))
    with open(os.environ["VA_FAKE_LOG"], "a", encoding="utf-8") as fh:
        fh.write(url + "\n")
    if os.environ.get("VA_FAKE_MAPS") == "serve":
        if "/find?" in url:
            name = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["springname"][0]
            body = FILES[name].encode()
            return _Resp(json.dumps({"filename": FILES[name], "md5": hashlib.md5(body).hexdigest(), "size": len(body),
                                     "mirrors": ["https://mirror.invalid/" + FILES[name]]}).encode())
        if "/file/" in url:
            return _Resp(url.rsplit("/", 1)[1].encode())
    raise urllib.error.HTTPError(url, 403, "Forbidden", None, None)


urllib.request.urlopen = _fake
'''


def _workspace(tmp: Path) -> Path:
    ws = tmp / "ws"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("scripts", "tools", "data", "mod"):
        shutil.copytree(ROOT / name, ws / name, ignore=skip)
    shutil.copy2(ROOT / "VERSION", ws / "VERSION")
    (ws / "tools" / "sitecustomize.py").write_text(FAKE_NETWORK, encoding="utf-8")
    return ws


def _stock_bar(tmp: Path, engine: bool = True) -> Path:
    bar = tmp / "Beyond-All-Reason" / "data"
    for name in ("packages", "pool", "rapid/repos-cdn.beyondallreason.dev/byar"):
        (bar / name).mkdir(parents=True)
    md5 = "0" * 32
    (bar / "packages" / (md5 + ".sdp")).write_bytes(b"")
    with gzip.open(bar / "rapid" / "repos-cdn.beyondallreason.dev" / "byar" / "versions.gz", "wt", encoding="utf-8") as fh:
        fh.write(f"byar:test,{md5},,{GAME}\n")
    if engine:
        (bar / "engine" / "2025.06.1").mkdir(parents=True)
        (bar / "engine" / "2025.06.1" / "spring.exe").write_bytes(b"")
    return bar


def _setup(tmp: Path, ws: Path, bar: Path, maps: str) -> tuple[int, str, list]:
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("BAR_DATA_ROOT", "VERDANCE_WORKSPACE", "VERDANCE_PYTHON")}
    log = tmp / "urls.log"
    env.update(PYTHONPATH=str(ws / "tools"), VERDANCE_PY=sys.executable, VA_PERSPECTIVES_NOSPAWN="1",
               VA_FAKE_MAPS=maps, VA_FAKE_LOG=str(log), HTTP_PROXY="http://127.0.0.1:9",
               HTTPS_PROXY="http://127.0.0.1:9", NO_PROXY="")
    r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ws / "scripts" / "player" / "setup_play.ps1"), "-Workspace", str(ws),
                        "-BarDataRoot", str(bar), "-NonInteractive"],
                       cwd=str(ws), env=env, capture_output=True, text=True, errors="replace", timeout=600)
    urls = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
    return r.returncode, (r.stdout or "") + (r.stderr or ""), urls


def _flat(text: str) -> str:
    """Windows PowerShell wraps long lines at the console width, mid-word; compare without whitespace."""
    return "".join(text.split())


def _pool() -> list:
    return json.loads((ROOT / "data" / "map_pool" / "seven_maps.json").read_text(encoding="utf-8-sig"))["maps"]


@unittest.skipUnless(POWERSHELL, "SETUP.bat runs Windows PowerShell")
class SetupOnAStockBar(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name).resolve()
        self.ws = _workspace(self.tmp)

    def test_no_games_or_maps_folder_is_provisioned(self):
        bar = _stock_bar(self.tmp)
        rc, out, urls = _setup(self.tmp, self.ws, bar, "serve")
        self.assertEqual(rc, 0, out)
        self.assertIn("===SETUPcomplete", _flat(out))
        modinfo = (bar / "games" / "VerdanceAshes.sdd" / "modinfo.lua").read_text(encoding="utf-8")
        self.assertIn(f"'{GAME}'", modinfo)
        self.assertEqual(sorted(p.name for p in (bar / "maps").iterdir()),
                         sorted(m["archivePattern"] for m in _pool()))
        self.assertEqual(len([u for u in urls if "/find?" in u]), len(_pool()), urls)
        cfg = json.loads((self.ws / "verdance_config.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(Path(cfg["barDataRoot"]), bar)
        self.assertTrue((self.ws / "state" / "campaign_state.json").is_file())

    def test_only_the_wrong_map_version_and_no_downloads_says_what_is_needed(self):
        bar = _stock_bar(self.tmp)
        (bar / "maps").mkdir()
        (bar / "maps" / "greenest_fields_1.3.1.sd7").write_bytes(b"x")
        rc, out, urls = _setup(self.tmp, self.ws, bar, "refuse")
        self.assertEqual(rc, 0, out)   # maps are not fatal to SETUP: PLAY and every Drop try again
        self.assertTrue(urls, out)
        flat = _flat(out)
        for m in _pool():
            self.assertIn(_flat(f"FAILED {m['mapName']}:"), flat)
            self.assertIn(m["archivePattern"], flat)
        self.assertIn("403:Forbidden", flat)
        self.assertIn(_flat("BAR has greenest_fields_1.3.1.sd7, but the campaign needs exactly greenest_fields_1.3.sd7"), flat)
        self.assertIn(_flat("Not every campaign map could be downloaded"), flat)
        self.assertEqual([p.name for p in (bar / "maps").iterdir()], ["greenest_fields_1.3.1.sd7"])

    def test_bar_never_launched_is_refused_with_what_to_do(self):
        bar = _stock_bar(self.tmp, engine=False)
        rc, out, urls = _setup(self.tmp, self.ws, bar, "refuse")
        self.assertNotEqual(rc, 0, out)
        self.assertIn(_flat("Launch BAR once so it installs an engine, then run SETUP.bat again."), _flat(out))
        self.assertEqual(urls, [])
        self.assertFalse((bar / "games").exists())


if __name__ == "__main__":
    unittest.main()
