"""The one-page rulebook (docs/THE_GAME.md) must not describe mechanics the game no longer has."""
from __future__ import annotations

import re
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "docs" / "THE_GAME.md").read_text(encoding="utf-8")
LOW = PAGE.lower()


def test_no_removed_camp_actions():
    for verb in ("rest", "scout", "post", "recall"):
        pat = rf"\b{verb}(s|ed|ing)?\b[^.\n]*\b(at camp|from camp|to zones?)\b|\b(at camp|from camp)\b[^.\n]*\b{verb}(s|ed|ing)?\b"
        assert not re.search(pat, LOW), f"removed camp action '{verb}' is back in THE_GAME.md"
    assert "heroes rest" not in LOW and "scouts posted" not in LOW


def test_tenebrium_does_not_buy_hires():
    assert not re.search(r"tenebrium[^.\n]*spent on hires", LOW)
    assert "hires are paid in metal" in LOW
    assert "builders and the suit" in LOW


def test_names_drop_limit_and_outlined_ground():
    assert "drop limit" in LOW
    assert "outlined" in LOW
    for step in ("Choose this job", "Camp talks", "Who goes", "What comes", "Drop"):
        assert step in PAGE, step
