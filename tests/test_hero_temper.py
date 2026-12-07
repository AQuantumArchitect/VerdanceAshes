#!/usr/bin/env python3
"""Hero temper (verdance.company.temper): the camp's bonds, wounds and griefs as each hero's nerve and
drive on a drop, which the field uses to scale the hero's doctrine (owner direction 2026-11-09: mood
moves with camp interactions, and behaviour in the game moves with it)."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from unittest import SkipTest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from verdance.belief.world import umwelt_available  # noqa: E402
from verdance.company import temper as T  # noqa: E402
from verdance.company.attachments import apply_pair_talk  # noqa: E402


def _state():
    return {"roster": {"heroes": [{"heroId": h, "status": "active", "level": 1} for h in ("vane", "ketha", "halbard", "pavise")]},
            "characters": {}, "attachments": {}}


def test_a_fresh_company_is_level():
    out = T.temper_for_drop(_state(), ["halbard", "pavise"], ROOT)
    assert out == {"halbard": {"nerve": 0.0, "drive": 0.0}, "pavise": {"nerve": 0.0, "drive": 0.0}}


def test_camp_talks_steady_the_pair_on_the_same_drop():
    st = _state()
    before = T.temper_for_drop(st, ["halbard", "pavise"], ROOT)["halbard"]
    for i in range(4):
        apply_pair_talk(st, "halbard", "pavise", talk_id=f"t{i}")     # four camp talks, 32 bond points
    after = T.temper_for_drop(st, ["halbard", "pavise"], ROOT)["halbard"]
    assert after["nerve"] > before["nerve"] + 0.2 and after["drive"] > before["drive"]
    alone = T.temper_for_drop(st, ["halbard"], ROOT)["halbard"]
    assert alone["nerve"] == 0.0                                        # the bond steadies only when both drop


def test_the_same_history_gives_the_same_mood():
    """Order-free: two heroes with the same bond and no other history come out the same."""
    st = _state()
    for i in range(4):
        apply_pair_talk(st, "halbard", "pavise", talk_id=f"t{i}")
    t = T.temper_for_drop(st, ["halbard", "pavise"], ROOT)
    assert t["halbard"] == t["pavise"]
    t2 = T.temper_for_drop(st, ["pavise", "halbard"], ROOT)
    assert t2 == t


def test_grief_reaches_the_living_through_the_bond():
    """A friend who died pulls a hero's nerve and drive down by the bond's strength (the dead node is held
    at despair and the Umwelt bridge carries it)."""
    st = _state()
    st["roster"]["heroes"][2]["status"] = "dead"                             # halbard
    calm = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
    apply_pair_talk(st, "vane", "halbard", delta=20)
    light = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
    apply_pair_talk(st, "vane", "halbard", delta=40)
    heavy = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
    assert calm["nerve"] > light["nerve"] > heavy["nerve"]
    assert calm["drive"] > light["drive"] > heavy["drive"]


def test_wounds_and_grief_shake_a_hero():
    st = _state()
    apply_pair_talk(st, "vane", "ketha", delta=40)
    st["roster"]["heroes"][0].update(status="wounded", timesWounded=3)      # vane
    st["roster"]["heroes"][2]["status"] = "dead"                             # halbard
    apply_pair_talk(st, "vane", "halbard", delta=30)
    t = T.temper_for_drop(st, ["vane", "ketha"], ROOT)["vane"]
    assert t["nerve"] < 0 and t["drive"] < T.temper_for_drop(_state(), ["vane"], ROOT)["vane"]["drive"] + 0.5
    assert -1 < t["nerve"] < 1 and -1 < t["drive"] < 1


def test_a_rival_on_the_drop_unsettles():
    rivals = [e for e in T._web_polarity(ROOT).items() if e[1] in T.ADVERSARY]
    assert rivals, "the support web has rivalries"
    a, b = sorted(rivals[0][0])
    st = {"roster": {"heroes": [{"heroId": a, "level": 1}, {"heroId": b, "level": 1}]}, "attachments": {}}
    apply_pair_talk(st, a, b, delta=50)
    assert T.temper_for_drop(st, [a, b], ROOT)[a]["nerve"] < 0


def test_closed_form_grief_is_continuous():
    st = _state()
    for hero in st["roster"]["heroes"][2:]:
        hero["status"] = "dead"
    with patch.object(T, "_umwelt_temper", return_value=None):
        calm = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
        apply_pair_talk(st, "vane", "halbard", delta=0.01)
        trace = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
        apply_pair_talk(st, "vane", "halbard", delta=19.99)
        light = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
        apply_pair_talk(st, "vane", "halbard", delta=40)
        heavy = T.temper_for_drop(st, ["vane"], ROOT)["vane"]
        apply_pair_talk(st, "vane", "halbard", delta=-40)
        apply_pair_talk(st, "vane", "pavise", delta=40)
        split = T.temper_for_drop(st, ["vane"], ROOT)["vane"]

    for role in ("nerve", "drive"):
        assert -1 < heavy[role] < light[role] < trace[role] < calm[role] < 1
        assert math.isclose(split[role], heavy[role])


def test_closed_form_matches_the_umwelt_orderings():
    st = _state()
    hero = {"heroId": "anvil", "status": "active", "level": 1}
    st["roster"]["heroes"].extend([hero, {"heroId": "auditor", "status": "active", "level": 1}])
    drop = ["anvil", "auditor"]
    with patch.object(T, "_umwelt_temper", return_value=None):
        fresh = T.temper_for_drop(st, drop, ROOT)["anvil"]
        hero["level"] = 3
        leveled = T.temper_for_drop(st, drop, ROOT)["anvil"]
        hero.update(status="wounded", timesWounded=3)
        wounded = T.temper_for_drop(st, drop, ROOT)["anvil"]
        apply_pair_talk(st, "anvil", "auditor", delta=50)
        with_rival = T.temper_for_drop(st, drop, ROOT)["anvil"]
        st["roster"]["heroes"][2]["status"] = "dead"  # halbard
        apply_pair_talk(st, "anvil", "halbard", delta=20)
        grieving = T.temper_for_drop(st, drop, ROOT)["anvil"]

    assert -1 < grieving["nerve"] < with_rival["nerve"] < wounded["nerve"] < fresh["nerve"] < leveled["nerve"] < 1
    assert -1 < grieving["drive"] < with_rival["drive"] < fresh["drive"] < leveled["drive"] < 1
    assert wounded["drive"] == leveled["drive"]


def test_umwelt_path_unchanged():
    if not umwelt_available():
        raise SkipTest("Umwelt is not importable")
    st = _state()
    st["roster"]["heroes"][0].update(level=3, timesWounded=2, status="wounded")  # vane
    st["roster"]["heroes"][2]["status"] = "dead"  # halbard
    apply_pair_talk(st, "vane", "ketha", delta=40)
    apply_pair_talk(st, "vane", "halbard", delta=20)
    apply_pair_talk(st, "ketha", "pavise", delta=50)

    out = T.temper_for_drop(st, ["vane", "ketha", "pavise"], ROOT)
    assert json.dumps(out) == (
        '{"vane": {"nerve": 0.086, "drive": 0.364}, "ketha": {"nerve": 0.391, "drive": 0.539}, '
        '"pavise": {"nerve": 0.425, "drive": 0.506}}'
    )


def test_the_field_reads_temper_and_scales_a_copy_of_the_doctrine():
    lua = (ROOT / "mod/VerdanceAshes.sdd/luarules/gadgets/game_verdance_unit_behavior.lua").read_text(encoding="utf-8")
    assert "m.heroTemper" in lua and "doctrine = withTemper(doctrine, hid)" in lua
    assert "for k, v in pairs(doctrine) do out[k] = v end" in lua         # never scale a shared profile
