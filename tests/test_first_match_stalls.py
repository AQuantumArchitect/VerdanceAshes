#!/usr/bin/env python3
"""The first match on a stock BAR, from the hub to the first objective (issue #4, 2026-11-02).

Three places a new player stalled, from the stock-BAR rehearsal and a walk through a fresh hub:
  * the hold never started: the company's allies counted against its claim (test_claim_and_headcount)
  * the job card sent the player to the wrong zone, and "To win" named a job the game does not run
  * a stopped hold clock and a failed Drop gave no reason (the HUD harness has the clock's words)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from verdance import campaign as engine  # noqa: E402
from verdance.campaign import sorties  # noqa: E402
from verdance.readings.narrative import TAKE_ZONE, operation_summary  # noqa: E402


def test_the_opening_card_names_the_zone_the_game_marks():
    """The opening's target is the Northwest Bastion (Luke, 2026-10-25); the card still said the
    southeast plateau and promised the Koom Valley road."""
    choice = sorties.opening_hub_choice(engine.default_v1_state(), ROOT)
    assert choice["effect"]["preferredCaptureZoneId"] == sorties.OPENING_TARGET == "GF_NW_BASTION"
    assert "Northwest Bastion" in choice["blurb"]
    assert "southeast plateau" not in choice["blurb"].lower() and "Koom" not in choice["blurb"]
    assert "decoy's" not in choice["blurb"]


def test_to_win_says_what_the_game_checks():
    """Every contract with a target zone runs as a capture of that zone (as_territory_capture). The
    opening raid's card said "Destroy the required raid targets" while the HUD asked to clear and hold."""
    opening = operation_summary(sorties.opening_hub_choice(engine.default_v1_state(), ROOT))
    assert opening["kind"] == "eco_raid" and opening["required"] == TAKE_ZONE
    assert "1,500" in TAKE_ZONE and "three times" in TAKE_ZONE
    kept = operation_summary({"effect": {"objectiveArchetype": "kings_showdown", "targetZoneId": "ATS_THRONE"}})
    assert kept["required"].startswith("Be the last commander standing")
    no_zone = operation_summary({"effect": {"objectiveArchetype": "eco_raid"}})
    assert no_zone["required"].startswith("Destroy the required raid targets")


def _words(text):
    """Plain words on one line: tags and bold marks dropped, wrapping undone."""
    return " ".join(re.sub(r"<[^>]+>|\*\*", "", text).split())


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _coach():
    html = _read("app/showoff/index.html")
    return _words(html[html.index('<div class="sheet-card coach-card">'):html.index('id="coach-skip"')])


def _shipped(name):
    """A doc where it sits in the workspace (docs/release/) or in a built zip (docs/)."""
    path = ROOT / "docs" / "release" / name
    return _words((path if path.is_file() else ROOT / "docs" / name).read_text(encoding="utf-8"))


def test_new_player_text_follows_the_current_first_match():
    """Issue #36: the coach kept the old target wording, and the shipped docs kept older buttons."""
    texts = {"coach": _coach()}
    for name in ("START_HERE.txt", "INSTALL.md", "PLAYTESTING.md", "README.md"):
        texts[name] = _shipped(name)
    for where, text in texts.items():
        for stale in ("decoy's", "decoy farms", "southeast plateau", "koom", "destroy the required raid targets",
                      "mark the target", "choose a green", "ready the drop", "lock drop", "briefing table"):
            assert stale not in text.lower(), (where, stale)
        for button in ("Choose this job", "Camp talks", "Who goes", "What comes", "Drop when ready"):
            assert button in text, (where, button)


def test_the_named_buttons_are_the_hubs():
    html = _read("app/showoff/index.html")
    ops = _read("app/showoff/console/operations.js")
    assert 'id="btn-deploy">Choose this job<' in html and 'id="btn-seal-company-intro">Confirm company<' in html
    for tab in ("Camp talks", "Who goes", "What comes"):
        assert f"<b>{tab}</b><span>" in html
    assert 'phase === "ready" ? "Drop"' in ops and ': "Drop when ready";' in ops


def test_new_player_text_covers_extract_and_the_drop_screen():
    for text in (_coach(), _shipped("START_HERE.txt")):
        assert "Northwest Bastion" in text and "press EXTRACT" in text and "the cue says" in text
        assert "outlined ground is safe to extract" in text.lower()
        assert "no builder is boarding" in text
        assert "capped at 1,000 metal" in text or "capped at 1000 metal" in text


def test_a_failed_mod_sync_says_why():
    """The Drop's "mod sync failed" carried no reason; on a stock BAR the installer's first error
    line is the one thing the player can act on."""
    from verdance_kernel.api import _mod_sync_reason
    rep = {"ok": False, "stderr_tail": "\n  BAR data folder 'C:\\x' has no engine\\ folder.\nCategoryInfo : ..."}
    assert _mod_sync_reason(rep) == "mod sync failed: BAR data folder 'C:\\x' has no engine\\ folder."
    assert _mod_sync_reason({"ok": False}).startswith("mod sync failed: the installer gave no reason")


def test_the_stopped_hold_clock_says_why():
    sidebar = (ROOT / "mod/VerdanceAshes.sdd/luaui/Widgets/gui_verdance_sidebar.lua").read_text(encoding="utf-8")
    assert '" · waiting for presence"' in sidebar and '" · contested"' in sidebar
    harness = (ROOT / "tools/hud_harness/harness.py").read_text(encoding="utf-8")
    assert "hold 0s / 30s · waiting for presence" in harness
