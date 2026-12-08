"""Long barks wrap inside the voice frame (issue #82).

- tools/hud_harness/harness.py: the 102-character hero_down line plus two short lines go through
  WG.vaVoice.say; the long one draws as two rows inside its (taller) frame and no frame overlaps the next.
- The bark.* pools in ketha_voice.json: every line must wrap to two lines or fewer at the voice frame's
  smallest width. Skipped (harness only) where liblua5.4 is not installed."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lua_harness import liblua_paths  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# The frame is min(560, 55% of the screen) wide (gui_verdance_voice.lua); the 55% only bites below a
# 1018 px screen, so 480 px (an 873 px screen) is the narrowest we design for. The text sits inside the
# block's 28 px of padding (Ash.voiceMetrics). Ash.textW is 0.6 * size per character in the harness,
# and the real font is no wider, so 13 px text is 7.8 px a character.
MIN_FRAME_W = 480
INNER_W = MIN_FRAME_W - 28
CHAR_W = 13 * 0.6
PER_LINE = int(INNER_W // CHAR_W)          # 58 characters in a row
# The hard bound: two full rows, minus the two quote marks a spoken line wears. Word wrap loses part of a
# row to the word that does not fit, so wrap() below is the exact check; this is the number to author to.
MAX_BARK_CHARS = 2 * PER_LINE - 2          # 114


def wrap_rows(text):
    """The Hud.wrap rule: greedy word wrap on INNER_W, the line wearing quotes as voiceBlock draws it."""
    rows, cur = [], ""
    for word in ('"' + text + '"').split():
        try_ = word if not cur else cur + " " + word
        if len(try_) * CHAR_W <= INNER_W:
            cur = try_
        else:
            rows.append(cur)
            cur = word
    if cur:
        rows.append(cur)
    return rows


def _bark_lines():
    pools = json.loads((ROOT / "data" / "story" / "ketha_voice.json").read_text(encoding="utf-8"))["pools"]
    for name, pool in pools.items():
        if name.startswith("bark."):
            for line in pool:
                yield name, line


def test_every_bark_fits_two_lines_at_the_narrowest_frame():
    lines = list(_bark_lines())
    assert lines, "no bark.* pools found"
    for name, line in lines:
        assert len(line) <= MAX_BARK_CHARS, f"{name}: {len(line)} chars, over the {MAX_BARK_CHARS} limit: {line}"
        rows = wrap_rows(line)
        assert len(rows) <= 2, f"{name}: needs {len(rows)} rows at a {MIN_FRAME_W}px frame: {line}"


def test_the_long_bark_wraps_inside_the_voice_frame():
    harness = ROOT / "tools" / "hud_harness" / "harness.py"
    if not liblua_paths():
        raise unittest.SkipTest("liblua5.4 is not installed")
    if not harness.is_file():
        return  # a SHIP -Dev tree: the HUD harness stays in the workspace
    r = subprocess.run([sys.executable, str(harness)], capture_output=True, text=True,
                       env=dict(os.environ, VA_WS=str(ROOT)), timeout=120, cwd=str(harness.parent))
    out = r.stdout + r.stderr
    assert r.returncode == 0 and "HARNESS PASSED" in out, out[-3000:]
    assert "ok   long barks wrap inside the voice frame" in out, out[-3000:]
