"""Luke's Rock Jungle playtest, 2026-11-13: the smaller fixes.

- #17 "The raptor bar should get moved slightly over to the side": the rail drags BAR's Raptor Stats
  Panel left, clear of itself (tools/hud_harness/harness.py, with a stand-in that uses BAR's own
  placement and drag code). #35: at several view sizes the two never overlap; where the panel can't
  be moved the rail stands left of it, and with no panel the rail keeps its corner.
- #18 "the raptor turrets should not drop tenebrium ... I don't even think they should drop
  anything": raptors leave no Tenebrium shard and lay no eggs (tools/hud_harness/raptor_loot_test.lua).
- #19 "we need some sort of like voice line telling us to extract": once the required work is done,
  the rail plays the extract cue once (a recorded Ketha line when it ships, BAR's beep6 until then)
  with a boxed Ketha prompt. The rail, the voice stack and the recorder now ask for the real
  widgetHandler (handler = true). Through BAR's proxy, RegisterGlobal(widget, name, fn) registered
  nothing, so the gadget's mission events (Script.LuaUI.VerdanceMissionEvent) never reached the rail.
Skipped where liblua5.4 is not installed."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lua_harness import liblua_paths, run as run_lua  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _harness():
    harness = ROOT / "tools" / "hud_harness" / "harness.py"
    if not liblua_paths():
        raise unittest.SkipTest("liblua5.4 is not installed")
    r = subprocess.run([sys.executable, str(harness)], capture_output=True, text=True,
                       env=dict(os.environ, VA_WS=str(ROOT)), timeout=120, cwd=str(harness.parent))
    return r.stdout + r.stderr


def test_raptor_panel_moves_and_extract_cue_plays():
    out = _harness()
    assert "HARNESS PASSED" in out, out[-3000:]
    for line in ("ok   raptor panel is moved clear of the rail (#17)",
                 "ok   no raptor panel: the rail stays at the top (#35)",
                 "ok   the raptor panel arrives late, is made anew, or the view changes (#35)",
                 "ok   a raptor panel that will not move: the rail stands aside (#35)",
                 "ok   a raptor panel that keeps coming back is not fought for ever (#35)",
                 "ok   the raptor panel is found by its file, and left alone under a held mouse button (#35)",
                 "ok   extraction cue: a sound and a Ketha prompt, once (#19)",
                 "ok   extraction cue: each slot state plays one sound (#27)",
                 "ok   every Verdance widget that registers globals asks for the real handler"):
        assert line in out, out[-3000:]


def test_the_extract_line_slot_ships():
    """#27: sounds/va/ is in the mutator, and the ship copies the mutator whole. Neither check
    cares whether the recording is there yet."""
    assert (ROOT / "mod" / "VerdanceAshes.sdd" / "sounds" / "va" / "README.md").is_file()
    ship = (ROOT / "scripts" / "ship.ps1").read_text(encoding="utf-8-sig")
    assert ('Copy-Into (Join-Path $Workspace "mod\\VerdanceAshes.sdd") '
            '(Join-Path $staging "mod\\VerdanceAshes.sdd")') in ship


def test_raptors_drop_nothing():
    err = run_lua("tools/hud_harness/raptor_loot_test.lua")
    assert err is None, err
