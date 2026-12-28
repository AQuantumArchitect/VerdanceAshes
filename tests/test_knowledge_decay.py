"""Knowledge decay and rumor (#51): a zone's read goes vague with Drops since it was measured,
a measured neighbour narrows it again, and offscreen clashes heard from a measured zone come
home as rumors with a source, voiced as rumors in the briefing."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

from verdance import campaign as engine
from verdance.campaign import knowledge
from verdance.world import offscreen_clash

MAP = "koom_valley"
# A - B - C - D, a line of zones; E hangs off D.
ADJ = {MAP: {"A": ["B"], "B": ["A", "C"], "C": ["B", "D"], "D": ["C", "E"], "E": ["D"]}}


def _zone(zid, control, pressure=0.5):
    mem = engine.blank_zone_memory(MAP, zid, "Zone " + zid, control)
    mem["abstract"].update({"baseStrength": pressure, "militaryPressure": pressure, "fortification": 0.3})
    return mem


def _state(drop=2):
    return {
        "campaignId": "verdance_ashes",
        "missionNumber": drop,
        "zoneMemory": {MAP: {
            "A": _zone("A", "ashwalkers"),
            "B": _zone("B", "nullmercs"),
            "C": _zone("C", "armada"),
            "D": _zone("D", "armada"),
            "E": _zone("E", "cortex"),
        }},
    }


def _params():
    params = knowledge.load_knowledge_params(ROOT)
    assert params, "data/story/knowledge_decay.json is missing"
    return params


def _band(state, zid):
    return engine.expected_presence_band(MAP, state["zoneMemory"][MAP][zid])


def test_the_rule_is_smooth_and_named_in_data():
    params = _params()
    widths = [knowledge.confidence_width(a, None, params)["width"] for a in range(0, 9)]
    assert widths[0] == 0.0
    assert all(b > a for a, b in zip(widths, widths[1:]))  # strictly widening
    assert widths[-1] < float(params["width"]["ceiling"])  # approaches, never jumps past
    # half the ceiling exactly at halfWidthDrops: the parameter means what it says
    half = knowledge.confidence_width(params["width"]["halfWidthDrops"], None, params)["width"]
    assert abs(half - 0.5 * params["width"]["ceiling"]) < 1e-9


def test_band_widens_over_drops_without_measurement():
    state = _state(drop=1)
    knowledge.stamp_measured(state, MAP, ["C"])  # measured on Drop 1
    bands = []
    for drop in range(2, 7):
        state["missionNumber"] = drop
        knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
        bands.append(_band(state, "C"))
    assert bands[0]["low"] < bands[0]["center"] < bands[0]["high"]
    assert len({b["center"] for b in bands}) == 1  # the centre never moves; only the honesty does
    assert all(b["high"] > a["high"] for a, b in zip(bands, bands[1:]))
    assert all(b["low"] <= a["low"] for a, b in zip(bands, bands[1:]))
    assert bands[-1]["low"] < bands[0]["low"]
    # the Drop right after measuring is exact: the unwidened band
    fresh = copy.deepcopy(state["zoneMemory"][MAP]["C"])
    fresh.pop("knowledge")
    state["missionNumber"] = 2
    knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
    assert _band(state, "C") == engine.expected_presence_band(MAP, fresh)


def test_band_narrows_after_an_adjacent_measurement():
    state = _state(drop=1)
    knowledge.stamp_measured(state, MAP, ["C"])
    state["missionNumber"] = 5
    knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
    before = dict(state["zoneMemory"][MAP]["C"]["knowledge"])
    band_before = _band(state, "C")

    unseen = copy.deepcopy(state)
    knowledge.stamp_measured(state, MAP, ["D"])  # Drop 5 lands next door
    for s in (state, unseen):
        s["missionNumber"] = 6
        knowledge.refresh_zone_knowledge(s, ROOT, adjacency=ADJ)
    after = state["zoneMemory"][MAP]["C"]["knowledge"]
    assert after["freshestNeighbour"] == "D"
    assert after["width"] < before["width"]  # narrower than a Drop ago, though C is a Drop older
    assert _band(state, "C")["high"] < band_before["high"]
    # and narrower than the same campaign where nobody went next door
    assert after["width"] < unseen["zoneMemory"][MAP]["C"]["knowledge"]["width"]
    # a zone two steps away gets nothing from D
    assert state["zoneMemory"][MAP]["A"]["knowledge"] == unseen["zoneMemory"][MAP]["A"]["knowledge"]


def test_a_rumor_comes_only_from_an_adjacent_measured_zone_and_carries_its_source():
    state = _state(drop=3)
    knowledge.stamp_measured(state, MAP, ["A"])  # we stood in A this Drop
    events = [
        {"type": "offscreen_clash", "mapId": MAP, "zoneA": "B", "zoneB": "C",
         "winnerFaction": "armada", "loserFaction": "nullmercs", "flipped": False},
        {"type": "offscreen_clash", "mapId": MAP, "zoneA": "D", "zoneB": "E",
         "winnerFaction": "cortex", "loserFaction": "armada", "flipped": False},
    ]
    rumors = knowledge.record_clash_rumors(state, events, ROOT, adjacency=ADJ)
    assert [(r["zoneId"], r["sourceZoneId"]) for r in rumors] == [("B", "A")]
    rumor = rumors[0]
    assert rumor["kind"] == "rumor" and rumor["about"] == "clash"
    assert rumor["heardAtDrop"] == 3 and rumor["sourceLabel"] == "Zone A"
    assert state["zoneRumors"] == rumors
    # nobody measured anywhere: nothing is heard
    quiet = _state(drop=3)
    assert knowledge.record_clash_rumors(quiet, events, ROOT, adjacency=ADJ) == []
    # a stale look is not eyes on the ground: A measured two Drops ago hears nothing now
    stale = _state(drop=1)
    knowledge.stamp_measured(stale, MAP, ["A"])
    stale["missionNumber"] = 3
    assert knowledge.record_clash_rumors(stale, events, ROOT, adjacency=ADJ) == []


def test_a_flip_heard_next_door_is_a_flip_rumor_and_we_never_rumor_our_own_ground():
    state = _state(drop=4)
    knowledge.stamp_measured(state, MAP, ["B"])
    events = [{"type": "offscreen_zone_flip", "mapId": MAP, "zoneA": "B", "zoneB": "C",
               "winnerFaction": "armada", "loserFaction": "nullmercs", "flipped": True,
               "zoneId": "C", "toFaction": "armada", "fromFaction": "nullmercs"}]
    rumors = knowledge.record_clash_rumors(state, events, ROOT, adjacency=ADJ)
    assert [(r["zoneId"], r["about"], r["sourceZoneId"], r["toFaction"]) for r in rumors] == [("C", "flip", "B", "armada")]


def _rumors_from_both_ends():
    state = _state(drop=3)
    knowledge.stamp_measured(state, MAP, ["A", "E"])
    events = [{"mapId": MAP, "zoneA": "B", "zoneB": "C"},
              {"mapId": MAP, "zoneA": "C", "zoneB": "D"}]
    knowledge.record_clash_rumors(state, events, ROOT, adjacency=ADJ)
    state["missionNumber"] = 4
    return state


def test_a_rumor_is_dropped_once_we_stand_in_its_zone():
    state = _rumors_from_both_ends()
    book = copy.deepcopy(state["zoneRumors"])
    fresh = knowledge.fresh_rumors(state, _params())
    assert [(r["zoneId"], r["sourceZoneId"]) for r in fresh] == [("B", "A"), ("D", "E")]

    knowledge.stamp_measured(state, MAP, ["B"])
    state["missionNumber"] = 5
    assert [r["zoneId"] for r in knowledge.fresh_rumors(state, _params())] == ["D"]
    assert state["zoneRumors"] == book


def test_the_briefing_does_not_call_measured_ground_a_rumor():
    state = _rumors_from_both_ends()
    knowledge.stamp_measured(state, MAP, ["B"])
    state["missionNumber"] = 5
    knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
    objective = {"kind": "seize_lane", "targetZoneId": "B"}
    briefing = engine.generate_briefing(state, engine.load_ketha_voice(ROOT), MAP, "tempo", objective, {})
    rumors = [line["text"] for line in briefing["lines"] if line["tag"] == "rumor"]
    assert not any("Zone B" in text for text in rumors)
    assert any("Zone D" in text for text in rumors)


def test_rumors_are_deterministic_for_a_fixed_seed():
    def run():
        state = _state(drop=3)
        knowledge.stamp_measured(state, MAP, ["A", "B"])
        report = offscreen_clash.run_offscreen_clashes(state, None, active_map_id=MAP, dt_minutes=30.0,
                                                       seed_key="fixed-seed")
        # with no zone graph on disk the clash sim pairs zones in sorted order; hear it the same way
        adj = {MAP: offscreen_clash._synthetic_adj(state["zoneMemory"][MAP])}
        return report, knowledge.record_clash_rumors(state, report["events"], None, adjacency=adj)

    (r1, rum1), (r2, rum2) = run(), run()
    assert r1["clashes"] > 0, "the fixture should clash"
    assert rum1, "a clash next to a measured zone should be heard"
    assert rum1 == rum2 and r1["events"] == r2["events"]
    assert all(r["sourceZoneId"] in ("A", "B") for r in rum1)


def test_the_briefing_voices_a_stale_band_and_a_rumor_as_a_rumor():
    voice = engine.load_ketha_voice(ROOT)
    state = _state(drop=1)
    knowledge.stamp_measured(state, MAP, ["C"])
    state["missionNumber"] = 2
    knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
    objective = {"kind": "seize_lane", "targetZoneId": "C"}
    fresh = engine.generate_briefing(copy.deepcopy(state), voice, MAP, "tempo", objective, {})
    assert not [l for l in fresh["lines"] if l["tag"] in ("intel", "rumor")]

    # four Drops later C is a stale read, and Drop 5 heard a clash in D from E
    state["missionNumber"] = 5
    knowledge.stamp_measured(state, MAP, ["E"])
    knowledge.record_clash_rumors(state, [{"mapId": MAP, "zoneA": "C", "zoneB": "D",
                                           "winnerFaction": "armada", "loserFaction": "nullmercs"}],
                                  ROOT, adjacency=ADJ)
    state["missionNumber"] = 6
    knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
    stale = engine.generate_briefing(state, voice, MAP, "tempo", objective, {})
    intel = [l["text"] for l in stale["lines"] if l["tag"] == "intel"]
    rumor = [l["text"] for l in stale["lines"] if l["tag"] == "rumor"]
    band = _band(state, "C")
    assert len(intel) == 1 and "Zone C" in intel[0]
    assert knowledge.rough(band["low"], up=False) in intel[0] and knowledge.rough(band["high"], up=True) in intel[0]
    assert len(rumor) == 1 and "Zone D" in rumor[0] and "Zone E" in rumor[0]
    assert "Rumor" in rumor[0] or "Hearsay" in rumor[0] or "rumor" in rumor[0]
    assert "{" not in intel[0] + rumor[0]
    # rumors age out of the briefing
    state["missionNumber"] = 6 + int(_params()["rumors"]["maxBriefingAgeDrops"]) + 1
    knowledge.refresh_zone_knowledge(state, ROOT, adjacency=ADJ)
    late = engine.generate_briefing(state, voice, MAP, "tempo", objective, {})
    assert not [l for l in late["lines"] if l["tag"] == "rumor"]


def test_a_homecoming_stamps_what_it_measured_and_ages_the_rest():
    from test_verdance_story_engine_v1 import make_workspace, sample_result, sample_state, sample_telemetry

    with make_workspace() as tmp:
        root = Path(tmp)
        before = sample_state()
        drop = int(before.get("missionNumber", 1))
        state, _report, _intent, _events = engine.process_result(before, sample_result(), sample_telemetry(), root)
        bastion = state["zoneMemory"]["ancient_bastion"]
        for zid in ("AB_EASTERN_BASTION_WALL", "AB_WESTERN_MUSTER_GROUNDS"):
            assert bastion[zid]["measuredAtDrop"] == drop
            assert bastion[zid]["knowledge"]["dropsSinceMeasured"] == 0
            assert bastion[zid]["knowledge"]["width"] == 0.0
        for zones in state["zoneMemory"].values():
            for mem in zones.values():
                assert "knowledge" in mem
