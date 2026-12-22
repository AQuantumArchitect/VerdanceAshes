#!/usr/bin/env python3
"""Build hub_state.v1 for the HTML war-map CYOA (G1).

Reads campaign_state + war_map + commerce catalog, writes app/showoff/hub_state.json
and a JS embed snippet app/showoff/hub_state.embed.js for file:// open.

Shop surface is a read-only projection of the commerce catalog + campaign bag
(no story-engine mutation). The drop goes through the kernel server (POST /api/preload, /api/drop).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from verdance.common import ARCHETYPE_VERB, WORKSPACE_ROOT, load_json
from verdance.belief import hub_belief
from verdance.readings.narrative import project as narrative_project
from verdance.campaign import (
    camp_footprint,
    home_pull,
    evaluate_home_clear,
    commander_is_unlocked,
    ensure_roster,
)
from verdance.world import roads as _roads, landing_zones as _lz, theaters as _theaters
from verdance.company.company import ensure_company, hub_company_surface
from verdance.company import capture_node_claims as cnc
from verdance.company.commerce_delivery import delivery_eta
# Mission selection is owned by the story engine. This module only projects
# the canonical order into the C&C board; it must not invent a second route.
from verdance.campaign import opening_hub_choice

ROOT = WORKSPACE_ROOT
STATE_PATH = ROOT / "state" / "campaign_state.json"
WAR_MAP_PATH = ROOT / "outbox" / "war_map.json"
CATALOG_PATH = ROOT / "data" / "commerce" / "commerce_catalog.json"
OUT_JSON = ROOT / "app" / "showoff" / "hub_state.json"
OUT_EMBED = ROOT / "app" / "showoff" / "hub_state.embed.js"

BAY_THRESHOLD = 40


def arc_from_mission(mission_n: int) -> dict:
    """Campaign arcs: 1-5 First Scar, 6-10 Second, 11+ Third.
    C&C board: arc1 = 1 capture mark; arc2 = 2; arc3 = 3.
    """
    n = max(1, int(mission_n or 1))
    if n <= 5:
        return {"id": 1, "title": "First Scar", "maxCaptureMarks": 1, "maxMissionsInArc": 5}
    if n <= 10:
        return {"id": 2, "title": "Second Scar", "maxCaptureMarks": 2, "maxMissionsInArc": 5}
    return {"id": 3, "title": "Third Scar", "maxCaptureMarks": 3, "maxMissionsInArc": 5}


def rank_from_level(level: int) -> str:
    return {1: "Runner", 2: "Scarred", 3: "Captain", 4: "Legend"}.get(level, f"Lv{level}")


from verdance.campaign.progression import HERO_CAMPAIGN_XP_PER_LEVEL as _HERO_XP_PER_LEVEL, HERO_MAX_LEVEL as _HERO_MAX_LEVEL  # noqa: E402


def build_aces(state: dict) -> list[dict]:
    _away = hub_belief.away_from_camp(state)
    characters = state.get("characters") or {}
    roster = (state.get("roster") or {}).get("heroes") or []
    by_id = {h.get("heroId"): h for h in roster if h.get("heroId")}

    aces = []
    # Prefer player roster order; fall back to player-flagged characters
    order = [h.get("heroId") for h in roster if h.get("heroId")]
    if not order:
        order = [cid for cid, c in characters.items() if c.get("player")]

    for hid in order:
        ch = characters.get(hid) or {}
        rh = by_id.get(hid) or {}
        level = int(rh.get("level") or 1)
        ace = {
            "id": hid,
            "name": rh.get("name") or ch.get("name") or hid,
            "faction": ch.get("faction") or "ashwalkers",
            "unitDef": rh.get("unitDef") or ch.get("unitDef") or "legcen",
            "level": level,
            "rank": rh.get("rank") or rank_from_level(level),
            "campaignXp": float(rh.get("campaignXp") or ch.get("xp") or 0),
            # the ladder (verdance.campaign.progression), so a card can show xp as progress to the next level
            "xpPerLevel": _HERO_XP_PER_LEVEL, "maxLevel": _HERO_MAX_LEVEL,
            "wounds": int(ch.get("wounds") or rh.get("timesWounded") or 0),
            "status": rh.get("status") or ch.get("status") or "active",
            "scars": list(ch.get("scars") or rh.get("scars") or []),
            "deployable": ((rh.get("status") or ch.get("status") or "active") == "active") and (hid not in _away),
            "where": ((state.get("camp") or {}).get("people") or {}).get(hid, {}).get("where") or "camp",
            "bonds": dict(ch.get("bonds") or {}),
            "loadout": ch.get("loadout") or {"modules": [], "bayTier": 0},
        }
        # Seed vane↔ketha bond if missing
        if hid == "vane" and "ketha" not in ace["bonds"]:
            ace["bonds"]["ketha"] = 10
        if hid == "ketha" and "vane" not in ace["bonds"]:
            ace["bonds"]["vane"] = 10
        aces.append(ace)

    # Temper (verdance.company.temper) against the company as it would drop (core + band): the mood a
    # hero brings, so the hub can show who is steady or shaken before the drop, not only in the field.
    try:
        from verdance.company.temper import temper_for_drop
        comp = state.get("company") or {}
        circle = []
        for h in list(comp.get("core") or []) + list(comp.get("band") or []) + list(comp.get("joinedLater") or []):
            hid = h if isinstance(h, str) else ((h or {}).get("heroId") or (h or {}).get("id") if isinstance(h, dict) else None)
            if hid:
                circle.append(str(hid))
        living = {a["id"] for a in aces if a.get("status") in ("active", "wounded")}
        tempers = temper_for_drop(state, [h for h in dict.fromkeys(circle) if h in living])
        for a in aces:
            if a["id"] in tempers:
                a["temper"] = tempers[a["id"]]
    except Exception:  # noqa: BLE001
        pass
    return aces


def _support_web_surface(
    aces: list, company_surface: dict, state: dict | None = None
) -> dict:
    """FE support-web projection for hub (hearth + highlights)."""
    web_path = ROOT / "data" / "story" / "support_web.json"
    talks_path = ROOT / "data" / "story" / "camp_talks.json"
    out: dict = {
        "schemaVersion": "verdance-support-web-surface/1.0",
        "available": False,
        "edgeCount": 0,
        "talkCount": 0,
        "topPairs": [],
        "eligibleTalks": [],
        "note": "Parametric relationship web — hearth talks wire next.",
    }
    if not web_path.is_file():
        return out
    try:
        web = json.loads(web_path.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return out

    ace_ids = {str(a.get("id")) for a in (aces or []) if a.get("id")}

    def _as_hid(raw) -> str | None:
        if isinstance(raw, dict):
            hid = raw.get("id") or raw.get("heroId")
            return str(hid) if hid else None
        if raw is None:
            return None
        s = str(raw).strip()
        return s or None

    # Company band + core are the camp circle; fall back to all aces.
    circle = set()
    if isinstance(company_surface, dict):
        for key in ("core", "band", "joinedLater"):
            for raw in company_surface.get(key) or []:
                hid = _as_hid(raw)
                if hid:
                    circle.add(hid)
    if not circle:
        circle = set(ace_ids)

    def _pair_row(e: dict) -> dict:
        return {
            "id": e.get("id"),
            "a": e.get("a"),
            "b": e.get("b"),
            "aName": e.get("aName"),
            "bName": e.get("bName"),
            "score": e.get("score"),
            "polarity": e.get("polarity"),
            "motif": (e.get("motifs") or [None])[0],
            "authored": bool(e.get("authored")),
        }

    all_edges = [e for e in (web.get("edges") or []) if isinstance(e, dict)]
    all_edges.sort(key=lambda e: -float(e.get("score") or 0))
    circle_edges = [
        e
        for e in all_edges
        if str(e.get("a")) in circle and str(e.get("b")) in circle
    ]
    authored = [e for e in all_edges if e.get("authored")]
    out["available"] = True
    out["edgeCount"] = len(all_edges)
    out["circleEdgeCount"] = len(circle_edges)
    out["circle"] = sorted(circle)
    # Camp-circle pairs first (hearth-eligible); fall back to authored highlights.
    out["topPairs"] = [_pair_row(e) for e in (circle_edges or authored)[:12]]
    out["highlights"] = [_pair_row(e) for e in authored[:12]]

    pair_points: dict = {}
    if isinstance(state, dict):
        att = state.get("attachments") or {}
        for pk, row in (att.get("pairBonds") or {}).items():
            if isinstance(row, dict):
                pair_points[str(pk)] = {
                    "points": float(row.get("points") or 0),
                    "rank": row.get("rank"),
                    "talksDone": list(row.get("talksDone") or []),
                }
    out["pairBonds"] = pair_points

    if talks_path.is_file():
        try:
            talks_doc = json.loads(talks_path.read_text(encoding="utf-8-sig"))
            talks = talks_doc.get("talks") or []
            out["talkCount"] = len(talks)
            out["authoredTalkCount"] = sum(
                1 for t in talks if isinstance(t, dict) and t.get("generated") is False
            )

            def _eligible_rank(t: dict) -> bool:
                """Next unread rank for this pair given bond points."""
                if not isinstance(t, dict):
                    return False
                pid = str(t.get("pairId") or "")
                rank = str(t.get("rank") or "C")
                pb = pair_points.get(pid) or {}
                done = set(pb.get("talksDone") or [])
                tid = str(t.get("id") or "")
                if tid in done:
                    return False
                pts = float(pb.get("points") or 0)
                bond_min = float((t.get("unlock") or {}).get("bondMin") or 0)
                if pts < bond_min:
                    return False
                # Prefer lowest unread rank
                return True

            eligible = []
            for t in talks:
                if not isinstance(t, dict) or t.get("generated") is not False:
                    continue        # only written talks reach the hearth (issue #52)
                if str(t.get("a")) not in circle or str(t.get("b")) not in circle:
                    continue
                if not _eligible_rank(t):
                    continue
                eligible.append(
                    {
                        "id": t.get("id"),
                        "pairId": t.get("pairId"),
                        "title": t.get("title"),
                        "polarity": t.get("polarity"),
                        "motif": t.get("motif"),
                        "rank": t.get("rank"),
                        "a": t.get("a"),
                        "b": t.get("b"),
                        "authored": t.get("generated") is False,
                        "beats": list(t.get("beats") or [])[:10],
                        "unlock": t.get("unlock") or {},
                    }
                )
            # Prefer authored, then C, then score-ish by rank letter
            rank_ord = {"C": 0, "B": 1, "A": 2}

            def _sort_key(x: dict):
                return (
                    0 if x.get("authored") else 1,
                    rank_ord.get(str(x.get("rank")), 9),
                    str(x.get("id") or ""),
                )

            eligible.sort(key=_sort_key)
            # One talk per pair (lowest rank first)
            seen_pairs = set()
            deduped = []
            for t in eligible:
                pid = t.get("pairId")
                if pid in seen_pairs:
                    continue
                seen_pairs.add(pid)
                deduped.append(t)
            out["eligibleTalks"] = deduped[:12]
        except Exception:  # noqa: BLE001
            pass
    return out


def build_regions(war: dict) -> list[dict]:
    """Theater chips: name and family only. war_map's control / dominantEnemy / threatBand /
    controlCounts are the engine's truth (summarize_front) and never reach the hub; the chip's
    known/stale/dark counts come from hub.belief at render time."""
    regions = []
    for r in war.get("regions") or []:
        regions.append(
            {
                "mapId": r.get("mapId"),
                "displayName": r.get("displayName") or r.get("mapId"),
                "descriptor": r.get("descriptor") or "",
                "family": r.get("family") or "tempo",
                "selectable": True,
            }
        )
    return regions


HOME_MAP_ID = "the_rock_jungle"
# Raid theaters must never steal sessionHomeMap from the Ashwalker camp.
RAID_THEATER_MAPS = {
    "greenest_fields",
    "eye_of_horus",
    "koom_valley",
    "tabula",
    "ancient_bastion",
    "all_that_simmers",
}


def repair_session_home(state: dict) -> str:
    """Keep sessionHomeMap on homeCamp; raid sorties used to overwrite it to Greenest."""
    camp = (state.get("homeCamp") or {}).get("mapId") or state.get("homeMapId") or HOME_MAP_ID
    camp = str(camp)
    home = str(state.get("sessionHomeMap") or camp)
    if home in RAID_THEATER_MAPS and camp == HOME_MAP_ID:
        state["sessionHomeMap"] = camp
        return camp
    state.setdefault("sessionHomeMap", camp)
    return str(state.get("sessionHomeMap") or camp)


def pick_focus_region(regions: list[dict], state: dict | None = None) -> str:
    """Mode A: stay on session home map when set; default Ashwalker home = Rock Jungle."""
    st = state or {}
    session_mode = st.get("sessionMode") or "same_map"
    home = repair_session_home(st)
    region_ids = {r.get("mapId") for r in regions}
    if session_mode == "same_map" and home and home in region_ids:
        return home
    # Last history bead map (post-advance Mode A footprint)
    hist = st.get("history") or []
    if hist and isinstance(hist[-1], dict):
        last_map = hist[-1].get("mapId")
        if last_map and last_map in region_ids:
            return last_map
    if HOME_MAP_ID in region_ids:
        return HOME_MAP_ID
    for r in regions:
        if r.get("family") in ("wild", "economy"):
            return r["mapId"]
    return regions[0]["mapId"] if regions else HOME_MAP_ID


def _quest_continue_choices(
    state: dict, focus: str, deploy_aces: list, limit: int = 3
) -> list[dict]:
    """Surface Mode A / quest_batch candidates as hub deploy choices (same-map chain)."""
    out: list[dict] = []
    batch_path = ROOT / "outbox" / "quest_batch.latest.json"
    if not batch_path.is_file():
        return out
    try:
        batch = load_json(batch_path)
    except Exception:  # noqa: BLE001
        return out
    cands = batch.get("candidates") or batch.get("quests") or batch
    if isinstance(cands, dict):
        cands = cands.get("candidates") or []
    if not isinstance(cands, list):
        return out
    arch_verb = ARCHETYPE_VERB
    arch_blurb = {
        "eco_raid": "Hit the works. Leave before their guns arrive.",
        "seize_lane": "Stand on the scar and stay standing.",
        "strike_relay": "Drop the relay. Their dealers go quiet.",
        "destroy_key_structure": "Break one bone. Let gravity finish it.",
        "hive_clear_or_bypass": "Burn the nest or slip past it.",
        "gate_control": "Hold the gate until the map answers to us.",
        "economy_disrupt": "Make their economy a lie.",
    }
    spent = state.get("spentTheaters") if isinstance(state.get("spentTheaters"), dict) else {}
    for i, q in enumerate(cands[:limit]):
        if not isinstance(q, dict):
            continue
        map_id = q.get("mapId") or focus
        # Mode A: only same-map continues when session is locked
        if (state.get("sessionMode") or "same_map") == "same_map" and map_id != focus:
            continue
        # Blank / spent raid theaters must not reappear as Mode A continues.
        if map_id in spent and map_id in RAID_THEATER_MAPS:
            continue
        zone = q.get("targetZoneId") or q.get("zoneId")
        if not zone:
            continue
        zone_label = (
            q.get("label")
            or q.get("zoneLabel")
            or q.get("displayName")
            or str(zone).replace("_", " ").title()
        )
        # Strip internal "Continue —" prefixes; rebuild as mission cards.
        zl = str(zone_label)
        if zl.lower().startswith("continue"):
            zl = zl.split("—", 1)[-1].split("-", 1)[-1].strip() or zl
        arch = q.get("objectiveArchetype") or q.get("kind") or "seize_lane"
        verb = arch_verb.get(str(arch), "Strike")
        label = f"{verb} {zl}" if len(zl) < 40 else f"{verb} this pocket"
        blurb = arch_blurb.get(str(arch), "Drop in, cut the objective, come home.")
        from_ids = q.get("fromZoneIds") if isinstance(q.get("fromZoneIds"), list) else []
        from_pad = from_ids[0] if from_ids else q.get("deploymentZoneId")
        # The pad is a door we hold or ground we hold on this map; never open ground near the target.
        deploy_pad = from_pad if from_pad and _lz.is_legal_landing(state, str(map_id), str(from_pad), {}) else None
        deploy_pad = deploy_pad or next((z for z, d in sorted(_roads.load_doors(ROOT).items())
                                         if d.get("mapId") == map_id and _roads.held(state, z)), None)
        if not deploy_pad:
            continue
        out.append(
            {
                "id": f"c_mode_a_{i}_{zone}",
                "label": label,
                "blurb": blurb,
                "kind": "deploy",
                "effect": {
                    "mapId": map_id,
                    "contractKind": arch,
                    "deployAces": deploy_aces,
                    "preferredCaptureZoneId": zone,
                    "preferredDeployZoneId": deploy_pad,
                    "preferredExtractionZoneId": deploy_pad,
                    "sessionMode": "same_map",
                    "source": "quest_batch",
                },
            }
        )
    return out


def build_theater(state: dict, map_id: str, capture_contracts: list | None = None) -> dict:
    """Per-zone intel for the main-view theater board (geometry stays in ZONE_BOARDS)."""
    zm = (state.get("zoneMemory") or {}).get(map_id) or {}
    claims = state.get("nodeClaims") or state.get("claimedNodes") or {}
    open_ids: set[str] = set()
    open_targets: list[dict] = []
    for c in capture_contracts or []:
        if not isinstance(c, dict):
            continue
        if c.get("mapId") and c.get("mapId") != map_id:
            continue
        zid = c.get("targetZoneId") or c.get("zoneId")
        if not zid:
            continue
        open_ids.add(str(zid))
        open_targets.append(
            {
                "zoneId": zid,
                "label": c.get("label") or zid,
                "archetype": c.get("objectiveArchetype") or c.get("contractKind") or "seize_lane",
            }
        )
    zones_out: list[dict] = []
    # Pass six law: the board shows what the COMPANY believes. zoneMemory (truth) only names the
    # zones; colour, confidence, state and threat come from the belief frame.
    belief = {}
    if hub_belief is not None:
        try:
            belief = hub_belief.belief_surface(ROOT, state, map_id).get("zones") or {}
        except Exception:  # noqa: BLE001
            belief = {}
    # Doors: where each leads and whether the company's ledger says it holds it.
    try:
        doors = _roads.door_markers(state, ROOT, map_id)
    except Exception:  # noqa: BLE001
        doors = {}
    for zid, z in zm.items():
        if not isinstance(z, dict):
            continue
        abstract = z.get("abstract") or {}
        b = belief.get(str(zid)) or {"believed": "dark", "confidence": 0.0, "state": "dark", "faction": None}
        believed = b.get("believed") or "dark"
        # `control` keeps its old name for the renderer: a faction we believe holds it, "ashwalkers"
        # for ours, "empty"/"unknown" otherwise. Never the truth.
        if believed == "ours":
            control = "ashwalkers"
        elif believed == "held":
            control = str(b.get("faction") or "held").lower()
        elif believed == "empty":
            control = "empty"
        else:
            control = "unknown"
        claim_key = f"capture:{map_id}:{zid}"
        claimed = bool(
            claims.get(claim_key)
            or claims.get(zid)
            or (isinstance(claims.get(map_id), dict) and claims[map_id].get(zid))
        )
        zones_out.append(
            {
                "zoneId": zid,
                "label": z.get("label") or zid,
                "control": control,
                "believed": believed,
                "confidence": float(b.get("confidence") or 0.0),
                "state": b.get("state") or "dark",
                "ageMin": b.get("age_min"),
                "source": b.get("source"),
                "threat": b.get("threat"),
                "surprise": b.get("surprise"),
                "people": b.get("people") or [],
                "holding": int(b.get("holding") or 0),
                "openTarget": zid in open_ids,
                "claimed": claimed,
                "preferred": zid in open_ids or bool(abstract.get("preferredObjective")),
                "hazard": 0.0,
                "door": doors.get(str(zid)),
            }
        )
    # Prefer open targets even if zoneMemory empty for that id
    known = {z["zoneId"] for z in zones_out}
    for ot in open_targets:
        if ot["zoneId"] not in known:
            zones_out.append(
                {
                    "zoneId": ot["zoneId"],
                    "label": ot.get("label") or ot["zoneId"],
                    "control": "unknown",
                    "confidence": "contract",
                    "openTarget": True,
                    "claimed": False,
                    "preferred": True,
                    "hazard": 0.0,
                }
            )
    return {
        "mapId": map_id,
        "zones": zones_out,
        "openTargets": open_targets,
        "intelByZone": {z["zoneId"]: z for z in zones_out},
    }


def _theater_surface(state: dict) -> dict:
    """Each field's set piece for the board; the duel notes whether Cortex sits it out
    (in Cortex's own commander suit, verdance.campaign.suits)."""
    out = {k: dict(v) for k, v in _theaters.SET_PIECES.items()}
    try:
        from verdance.campaign.suits import cortex_sits_out
        if cortex_sits_out(state):
            out["all_that_simmers"]["cortexSitsOut"] = True
    except Exception:  # noqa: BLE001
        pass
    return out


def _road_choices(state: dict, deploy_aces: list) -> tuple[list[dict], str | None]:
    """The road sorties: a crossing from a held door, or a door to take. At most three."""
    try:
        sorties = _roads.road_sorties(state, ROOT)
    except Exception as exc:  # noqa: BLE001
        print(f"VA_ROADS_HUB_FAIL {exc}")
        return [], None
    choices: list[dict] = []
    for card in sorties.get("cards") or []:
        effect = dict(card.get("effect") or {})
        effect["deployAces"] = list(deploy_aces)
        choices.append({
            "id": card.get("id"),
            "label": card.get("label"),
            "blurb": card.get("blurb"),
            "kind": "deploy",
            "recommended": bool(card.get("recommended")),
            "lean": bool(card.get("lean")),
            "effect": effect,
            **({"muster": card["muster"]} if card.get("muster") else {}),
        })
    return choices, (str(sorties.get("voice") or "") or None)


# The end of a campaign (state.campaignComplete, set by the engine when the finale is won).
FINALE_TITLES = {
    "overthrow": "The Overthrow",
    "sovereignty": "The Kings' Showdown",
    "spire_jump": "The Spire Jump",
}
_LIVING = ("active", "wounded")
_FALLEN = ("dead", "lost")


def epilogue_line(state: dict) -> str:
    """Ketha's last word in the hub: the finale's own line, else the campaign-complete pool,
    seeded like the debrief so the hub repeats what she said on the way home."""
    from verdance.campaign.voice import load_ketha_voice, pick_line
    done = state.get("campaignComplete") or {}
    voice = load_ketha_voice(ROOT)
    seed = (state.get("campaignId") or "verdance_ashes", done.get("missionNumber"))
    kind = str(done.get("finaleKind") or "")
    return (
        (pick_line(voice, f"debrief.campaign_complete.{kind}", *seed) if kind else None)
        or pick_line(voice, "debrief.campaign_complete", *seed)
        or "It's done. The empires broke first. Whatever grows in these ashes grows ours."
    )


def build_epilogue(state: dict, aces: list[dict]) -> dict | None:
    """hub.epilogue: the finale won, the sorties it took, the roll call and the heroes unlocked
    for the next campaign. None until the campaign is complete."""
    done = state.get("campaignComplete")
    if not isinstance(done, dict) or not done:
        return None
    from verdance.company.company import load_crew_packs
    packs = (load_crew_packs(ROOT) or {}).get("heroes") or {}
    by_id = {a["id"]: a for a in aces if a.get("id")}

    def name(hid: str) -> str:
        return str((by_id.get(hid) or {}).get("name") or (packs.get(hid) or {}).get("name") or hid)

    comp = state.get("company") or {}
    members = []
    for h in list(comp.get("core") or []) + list(comp.get("band") or []) + list(comp.get("joinedLater") or []):
        hid = h if isinstance(h, str) else ((h.get("heroId") or h.get("id")) if isinstance(h, dict) else None)
        if hid:
            members.append(str(hid))
    members = list(dict.fromkeys(members)) or list(by_id)
    survivors, fallen = [], []
    for hid in members:
        status = str((by_id.get(hid) or {}).get("status") or "").lower()
        row = {"id": hid, "name": name(hid), "status": status}
        if status in _LIVING:
            survivors.append(row)
        elif status in _FALLEN:
            fallen.append(row)
    kind = str(done.get("finaleKind") or "")
    mission = int(done.get("missionNumber") or state.get("missionNumber") or 0)
    history = state.get("history") or []
    return {
        "finaleKind": kind or None,
        "finaleTitle": FINALE_TITLES.get(kind, "The Finale"),
        "missionNumber": mission,
        "sorties": len(history) if history else mission,
        "survivors": survivors,
        "fallen": fallen,
        "unlocked": [{"id": str(h), "name": name(str(h))} for h in (done.get("unlocked") or [])],
        "ketha": epilogue_line(state),
    }


def build_open_node(state: dict, regions: list[dict], aces: list[dict], rep: dict) -> dict:
    mission_n = int(state.get("missionNumber") or 1)
    focus = pick_focus_region(regions, state)
    focus_name = next((r["displayName"] for r in regions if r["mapId"] == focus), focus)
    null_rep = float(rep.get("nullmercs") or 0)
    session_mode = state.get("sessionMode") or "same_map"
    home = state.get("sessionHomeMap") or HOME_MAP_ID
    flags = state.get("flags") or {}
    camp = state.get("homeCamp") or {}
    # The camp is what the company has built in the Rock Jungle; Tenebrium to spend sends it home.
    camp_built = camp_footprint(state) > 0
    # How hard the bag pulls home: a smooth curve whose midpoint rises with the camp's worth
    # (verdance.campaign.home.home_pull). The clear job comes from its midpoint, not a fixed count.
    pull = home_pull(state)
    tnb = pull["tenebrium"]
    home_ready = bool(flags.get("homeClearReady")) or bool(pull["ready"])
    home_cleared = bool(flags.get("homeCleared"))
    fresh_opening = mission_n == 1 and not state.get("history") and not state.get("lastResult")

    deploy_aces = [a["id"] for a in aces if a.get("deployable")][:2]

    # The authored opening is a Greenest Fields raid. Rock Jungle is the locked
    # future home/camp objective, not the first recommended sortie. The story
    # engine owns the route and force; this builder only projects that choice.
    if fresh_opening:
        opening_choice = opening_hub_choice(state, ROOT)
        if not opening_choice:
            raise RuntimeError("fresh campaign has no canonical opening contract")
        choices = [opening_choice]
    else:
        spent_early = (
            state.get("spentTheaters")
            if isinstance(state.get("spentTheaters"), dict)
            else {}
        )
        focus_spent = focus in spent_early and focus in RAID_THEATER_MAPS
        # Prefer same-map continues (quest candidates) as the primary battle picks.
        # Skip when focus is a spent raid theater — outflow doors own that beat.
        mode_a = (
            []
            if focus_spent
            else _quest_continue_choices(state, focus, deploy_aces, limit=3)
        )
        if mode_a:
            choices = []
            for ch in mode_a:
                effect = dict(ch.get("effect") or {})
                choices.append({**ch, "effect": effect})
        elif focus_spent:
            # Empty primary; Journey A (home) fills in.
            choices = []
        elif focus == HOME_MAP_ID:
            clear_blurb = (
                "The lagoon maze still breeds. You need Tenebrium scale — or a camp — to finish this."
                if not home_ready
                else "Enough metal in the blood. Take the wilds. This is the Ashwalker win."
            )
            choices = [
                {
                    "id": "c_home_clear",
                    "label": "Clear the Rock Jungle" if home_ready else "Probe the jungle wilds",
                    "blurb": clear_blurb if not home_cleared else "Home holds. Walk the shelves. Keep the wilds honest.",
                    "kind": "deploy",
                    "effect": {
                        "mapId": HOME_MAP_ID,
                        "contractKind": "hive_clear_or_bypass",
                        "preferredCaptureZoneId": "TRJ_C_SPILLWAY",
                        "deployAces": deploy_aces,
                        "sessionMode": "same_map",
                        "against": "wild",
                        "homeClearAttempt": home_ready and not home_cleared,
                    },
                },
            ]
        else:
            primary_label = (
                f"Press the line on {focus_name}"
                if session_mode == "same_map" and home
                else f"Raid {focus_name}"
            )
            choices = [
                {
                    "id": f"c_raid_{focus}",
                    "label": primary_label,
                    "blurb": "Your aces. Their ground. One pocket to claim.",
                    "kind": "deploy",
                    "effect": {
                        "mapId": focus,
                        "contractKind": "eco_raid" if focus == "greenest_fields" else "seize_lane",
                        "edgeId": None,
                        "deployAces": deploy_aces,
                        "sessionMode": session_mode,
                        "against": "cortex" if focus == "eye_of_horus" else "armada",
                    },
                },
            ]

    # Journey A — found / hold the Rock Jungle base (viable first pick, not "later").
    # Eco, raptor defence, constructors if Tnb wasn't spent on heroes.
    already_home_deploy = any(
        c.get("kind") == "deploy"
        and str((c.get("effect") or {}).get("mapId") or "") == HOME_MAP_ID
        for c in choices
    )
    if not home_cleared and not already_home_deploy:
        choices.append(
            {
                "id": "c_home_probe" if fresh_opening or not home_ready else "c_home_clear",
                "label": (
                    "Found the Rock Jungle camp"
                    if fresh_opening or not camp_built
                    else ("Clear the Rock Jungle" if home_ready else "Hold the jungle shelf")
                ),
                "blurb": (
                    "Start the new Ashwalker base: plant eco, dig in against raptor pests, "
                    "and maybe mint a small exfil force. Spend leftover Tnb on constructors "
                    "at the broker if you did not seat expensive heroes."
                    if fresh_opening or not camp_built
                    else (
                        "The lagoon maze still breeds. Bring Tenebrium home to build, then finish it."
                        if not home_ready
                        else f"{tnb} Tenebrium to spend. Go home, build, and take the wilds. This is the Ashwalker win."
                    )
                ),
                "kind": "deploy",
                "effect": {
                    "mapId": HOME_MAP_ID,
                    # Founding / dig-in uses fortify (DV-only = secured).
                    # Full hive clear only when the camp exists and the player is ready.
                    "contractKind": (
                        "hive_clear_or_bypass"
                        if (camp_built and home_ready and not home_cleared and not fresh_opening)
                        else "fortify_zone"
                    ),
                    "preferredCaptureZoneId": (
                        "TRJ_C_SPILLWAY"
                        if (camp_built and home_ready and not home_cleared and not fresh_opening)
                        else "TRJ_NW_GATE"
                    ),
                    "preferredDeployZoneId": "TRJ_NW_OUTER_MUSTER",
                    "preferredExtractionZoneId": "TRJ_NW_OUTER_MUSTER",
                    "padLocked": True,   # home's door
                    "deployAces": deploy_aces,
                    "sessionMode": "same_map",
                    "against": "wild",
                    "homeClearAttempt": bool(
                        camp_built and home_ready and not home_cleared and not fresh_opening
                    ),
                    "journey": "home_founding",
                },
            }
        )
    elif already_home_deploy:
        # Retitle the existing home deploy so founding fiction sticks.
        for c in choices:
            if c.get("kind") == "deploy" and str((c.get("effect") or {}).get("mapId") or "") == HOME_MAP_ID:
                if fresh_opening or not camp_built:
                    c["label"] = "Found the Rock Jungle camp"
                    c["blurb"] = (
                        "Start the new Ashwalker base: plant eco, dig in against raptor pests, "
                        "and maybe mint a small exfil force. Spend leftover Tnb on constructors "
                        "at the broker if you did not seat expensive heroes."
                    )
                effect = dict(c.get("effect") or {})
                effect["journey"] = "home_founding"
                # Upgrade stale hive-march home probes into fortify dig-ins.
                if not camp_built or fresh_opening:
                    effect["contractKind"] = "fortify_zone"
                    effect.setdefault("preferredCaptureZoneId", "TRJ_NW_GATE")
                    effect.setdefault("preferredDeployZoneId", "TRJ_NW_OUTER_MUSTER")
                    effect.setdefault("preferredExtractionZoneId", "TRJ_NW_OUTER_MUSTER")
                    effect["homeClearAttempt"] = False
                c["effect"] = effect
                break

    # After the opener, the roads are the campaign: cross from a door you hold, or take one.
    road_voice = None
    if not fresh_opening:
        road_choices, road_voice = _road_choices(state, deploy_aces)
        if road_choices:
            choices = road_choices

    # Act III is the finale and nothing else: the hub offers exactly the battle the kernel will
    # stage (its map, pad and target), so the board, the plan and the drop agree.
    from verdance.campaign.acts import finale_plan_for_state
    finale = finale_plan_for_state(state)
    if finale:
        obj = finale.get("objective") or {}
        choices = [{
            "id": "c_finale_" + str(finale.get("kind")),
            "label": finale.get("title"),
            "blurb": obj.get("label"),
            "kind": "deploy",
            "recommended": True,
            "finale": True,
            "effect": {
                "mapId": finale.get("mapId"),
                "preferredDeployZoneId": finale.get("deploymentZoneId"),
                "preferredCaptureZoneId": obj.get("targetZoneId"),
                "contractKind": obj.get("kind"),
                "against": obj.get("enemyFaction"),
            },
        }]

    # Camp / broker / hearth / bay are left-bar or right-tab surfaces —
    # main journeys stay deploy-only (mission pick).

    home_name = next(
        (r["displayName"] for r in regions if r["mapId"] == home), "Rock Jungle"
    )
    true_home = (camp.get("mapId") or HOME_MAP_ID)
    true_home_name = next(
        (r["displayName"] for r in regions if r["mapId"] == true_home), "Rock Jungle"
    )
    chars = state.get("characters") or {}
    dead_names = [
        str((chars[k] or {}).get("name") or k)
        for k in chars
        if isinstance(chars.get(k), dict) and str(chars[k].get("status") or "") == "dead"
    ]
    dead_hint = ""
    if dead_names:
        shown = ", ".join(dead_names[:2])
        more = f" +{len(dead_names) - 2}" if len(dead_names) > 2 else ""
        dead_hint = f" We already lost {shown}{more}."

    if fresh_opening:
        ketha_line = (
            "Two roads from the ash: found our new base in the Rock Jungle "
            "(eco, raptor defence, leftover Tnb on constructors), "
            "or jump Greenest Fields first — raid decoy farms for Tenebrium, "
            "optionally plant a presence, then haul it home to build."
        )
    elif home_cleared:
        ketha_line = (
            f"The Rock Jungle is ours. The shelves hold. "
            f"Raid if you must — but home no longer begs."
        )
    elif mission_n <= 1:
        ketha_line = (
            f"We are founding {home_name}. "
            f"Raid Greenest Fields for Tenebrium when the camp needs metal in the blood, "
            f"or dig in at home against the wilds."
        )
    elif focus == true_home or focus == HOME_MAP_ID:
        ketha_line = (
            f"Still under the spires. {tnb} Tenebrium. "
            f"{'Enough to build on. Take the maze.' if home_ready else 'Raid. Bring it home. Build. Then we clear.'}"
        )
    elif home_ready:
        # Tenebrium to spend: the camp is built in the Rock Jungle, so that is where it goes.
        ketha_line = (
            f"{tnb} Tenebrium in the bag.{dead_hint} "
            f"That is a camp's worth. Take it home to {true_home_name} and build."
        )
    elif not camp_built and tnb < 6:
        # Hot raid fantasy: grab Tnb, extract, haul loot home, build there.
        ketha_line = (
            f"Mission {mission_n} on {focus_name} is hot — do not settle here."
            f"{dead_hint} "
            f"Crack decoy farms for Tenebrium, hit extract, haul the loot to "
            f"{true_home_name}. We build with what we bring back."
        )
    else:
        ketha_line = (
            f"Mission {mission_n} off home ground. {focus_name} bleeds metal."
            f"{dead_hint} "
            f"Pocket the Tnb, extract clean, bring it back to {true_home_name}."
        )
    if null_rep >= BAY_THRESHOLD and mission_n > 1:
        ketha_line += " They still say your name in the bay."

    if road_voice:
        ketha_line = road_voice
        if not home_cleared and pull["pull"] >= 0.5:
            # the strength of the pull picks the words; the numbers are the curve's own
            urge = "That is worth the trip home" if pull["pull"] < 0.8 else "Take it home and build"
            worth = (f"the camp stands at {pull['stake']:.1f}k metal, so a visit wants about {pull['threshold']:.0f}"
                     if pull["stake"] >= 0.05 else
                     f"nothing stands in the camp yet, so about {pull['threshold']:.0f} is enough to start one")
            ketha_line += f" {tnb} Tenebrium in the bag. {urge}: {worth}."
    if finale:
        ketha_line = f"This is the last fight. {(finale.get('objective') or {}).get('label') or finale.get('title')}."
    done = state.get("campaignComplete")
    if done:
        # The war is over: no more drops. The chronicle and the company stay to be read.
        choices = []
        ketha_line = epilogue_line(state)

    # Theater should show the recommended sortie map, not only home ground.
    # Home stays on sessionHomeMap / badges; regionHint drives the briefing table.
    recommended_map = None
    for c in choices:
        if c.get("recommended") and c.get("kind") == "deploy":
            recommended_map = str((c.get("effect") or {}).get("mapId") or "") or None
            break
    if not recommended_map and fresh_opening:
        recommended_map = "greenest_fields"
    theater_hint = recommended_map or focus

    return {
        "id": f"hub_open_m{mission_n}",
        "kind": "epilogue" if done else "choice",
        "speaker": "ketha",
        "text": ketha_line,
        "regionHint": theater_hint,
        "sortieMapId": recommended_map or theater_hint,
        "sessionHomeMap": home or focus,
        "choices": choices,
    }


from verdance.campaign.commerce import listing_available as _listing_available  # noqa: E402


def load_catalog() -> dict:
    if not CATALOG_PATH.is_file():
        return {}
    return load_json(CATALOG_PATH)


def build_commerce_surface(state: dict, mission_n: int) -> dict:
    """Project catalog + campaign bag into hub_state.commerce for the shop UI."""
    catalog = load_catalog()
    bag = dict(state.get("commerce") or {})
    metal_meta = catalog.get("metal") or catalog.get("credits") or {}
    resource = catalog.get("resource") or {}
    starting = resource.get("startingBalance") or {}
    tenebrium = int(bag.get("tenebrium") if "tenebrium" in bag else 0)
    if "metalK" in bag:
        metal_k = int(bag.get("metalK") or 0)
    elif "credits" in bag:
        metal_k = int(bag.get("credits") or 0) // 10
    else:
        metal_k = int(metal_meta.get("startingBalanceK") or 0)
    owned = dict(bag.get("owned") or {})
    upgrades = dict(bag.get("upgrades") or {})
    # Seed starter-owned listings into the surface if bag is empty of them
    for lid, listing in (catalog.get("listings") or {}).items():
        if not isinstance(listing, dict):
            continue
        if listing.get("starterOwned") and lid not in owned:
            owned[lid] = {
                "qty": 1,
                "loan": bool(listing.get("loan")),
                "unitDef": listing.get("unitDef"),
                "loanCount": int(listing.get("count") or 0) if listing.get("loan") else None,
                "kind": listing.get("kind") or "purchase_package",
                "source": "starter",
            }

    dest_map = str(
        state.get("plannedMapId")
        or state.get("sessionHomeMap")
        or "greenest_fields"
    )
    stamp = ROOT / "outbox" / "hub_deploy_stamp.latest.json"
    if stamp.exists():
        try:
            st = json.loads(stamp.read_text(encoding="utf-8-sig"))
            if isinstance(st, dict):
                dest_map = str(
                    st.get("mapId")
                    or st.get("deploymentMapId")
                    or (st.get("plan") or {}).get("mapId")
                    or dest_map
                )
        except Exception:
            pass

    commerce_view = {
        "tenebrium": tenebrium,
        "metalK": metal_k,
        "owned": owned,
        "upgrades": upgrades,
        "ledger": list(bag.get("ledger") or [])[-12:],
        "pendingDeliveries": list(bag.get("pendingDeliveries") or []),
    }

    shop: list[dict] = []
    for lid, listing in (catalog.get("listings") or {}).items():
        if not isinstance(listing, dict):
            continue
        # One rule book: the store's own (verdance.campaign.commerce.listing_available); the page shows it.
        ok, reason = _listing_available(lid, listing, state, commerce_view)
        tcost = int(listing.get("tenebriumCost") or 0)
        if listing.get("builds") and tcost < 1:
            tcost = 1
        eta = delivery_eta(
            listing=listing,
            listing_id=lid,
            dest_map_id=dest_map,
            workspace=ROOT,
        )
        shop.append(
            {
                "id": lid,
                "label": listing.get("label") or lid,
                "blurb": listing.get("blurb") or "",
                "kind": listing.get("kind"),
                "unitDef": listing.get("unitDef") or listing.get("factoryDef") or listing.get("product"),
                "count": listing.get("count") or listing.get("seedCount"),
                "tenebriumCost": tcost,
                "metalCostK": int(
                    listing.get("metalCostK")
                    if listing.get("metalCostK") is not None
                    else listing.get("creditCost")
                    or 0
                ),
                "builds": bool(listing.get("builds")),
                "loan": bool(listing.get("loan")),
                "starterOwned": bool(listing.get("starterOwned")),
                "shelf": listing.get("shelf") or (
                    "armada" if "armada" in list(listing.get("tags") or []) else
                    "nullmercs" if ("nullmercs" in list(listing.get("tags") or []) or listing.get("kind") == "hero_contract") else
                    "cortex"
                ),
                "available": ok,
                "blockedReason": None if ok else reason,
                "owned": lid in owned or lid in upgrades,
                "ownedQty": int((owned.get(lid) or {}).get("qty") or (1 if lid in owned else 0)),
                "repMin": listing.get("repMin") or {},
                "arcMin": int(listing.get("arcMin") or 1),
                "tags": list(listing.get("tags") or []),
                "requires": listing.get("requires"),
                "heroId": listing.get("heroId"),
                "recommend": listing.get("recommend"),
                "delivery": {
                    "mode": eta.get("mode"),
                    "deferred": bool(eta.get("deferred")),
                    "sourceLabel": eta.get("sourceLabel"),
                    "etaSeconds": eta.get("etaSeconds"),
                    "etaText": eta.get("etaText"),
                    "summary": eta.get("summary"),
                    "routeLabels": eta.get("routeLabels"),
                },
            }
        )

    deploy_kit: list[dict] = []
    inbound: list[dict] = []
    listings = catalog.get("listings") or {}
    for lid, rec in owned.items():
        if not isinstance(rec, dict):
            continue
        listing = listings.get(lid) or {}
        kind = str(rec.get("kind") or listing.get("kind") or "purchase_package")
        unit_def = rec.get("unitDef") or listing.get("unitDef")
        qty = int(rec.get("qty") or 1)
        count = int(rec.get("loanCount") or rec.get("count") or listing.get("count") or 0)
        if kind == "purchase_package":
            count = int(listing.get("count") or count or 0) * max(1, qty)
        eta = delivery_eta(
            listing=listing,
            listing_id=lid,
            dest_map_id=dest_map,
            workspace=ROOT,
        )
        if unit_def and count > 0:
            row = {
                "listingId": lid,
                "kind": kind,
                "unitDef": unit_def,
                "count": count,
                "loan": bool(rec.get("loan") or listing.get("loan")),
                "label": listing.get("label") or lid,
                "delivery": {
                    "mode": eta.get("mode"),
                    "deferred": bool(eta.get("deferred")),
                    "etaText": eta.get("etaText"),
                    "summary": eta.get("summary"),
                    "sourceLabel": eta.get("sourceLabel"),
                },
            }
            if eta.get("deferred") and kind == "purchase_package":
                inbound.append(row)
            else:
                deploy_kit.append(row)
        if kind == "unit_printer" or listing.get("factoryDef"):
            deploy_kit.append(
                {
                    "listingId": lid,
                    "kind": "unit_printer",
                    "factoryDef": listing.get("factoryDef") or rec.get("factoryDef"),
                    "product": listing.get("product") or rec.get("product"),
                    "seedCount": int(listing.get("seedCount") or rec.get("seedCount") or 0),
                    "label": listing.get("label") or lid,
                }
            )
    for uid, urec in upgrades.items():
        listing = listings.get(uid) or {}
        deploy_kit.append(
            {
                "listingId": uid,
                "kind": "printer_upgrade",
                "nanoDef": (urec or {}).get("nanoDef") or listing.get("nanoDef"),
                "nanoCount": (urec or {}).get("nanoCount") or listing.get("nanoCount"),
                "label": listing.get("label") or uid,
            }
        )

    return {
        "schemaVersion": "verdance-hub-commerce/1.0",
        "resource": {
            "id": resource.get("id") or "tenebrium",
            "label": resource.get("label") or "Tenebrium",
            "shortLabel": resource.get("shortLabel") or "Tnb",
            "lore": resource.get("lore") or "",
            "storage": "infinite",
        },
        "metal": {
            "id": metal_meta.get("id") or "campaign_metal",
            "label": metal_meta.get("label") or "Metal",
            "shortLabel": metal_meta.get("shortLabel") or "1km$",
            "unitMetal": int(metal_meta.get("unitMetal") or 1000),
        },
        "tenebrium": tenebrium,
        "metalK": metal_k,
        "owned": owned,
        "upgrades": upgrades,
        "shop": shop,
        "deployKit": deploy_kit,
        "inbound": inbound,
        "pendingDeliveries": commerce_view["pendingDeliveries"],
        "destMapId": dest_map,
        "ledger": commerce_view["ledger"],
        "notes": (
            "Tenebrium is black-hole metal (scarce since the Generic Disaster). "
            "Campaign metal banks as floor(endMetal/1000) 1km$ units. "
            "Combat packs ship via Eye of Horus / All That Simmers / pawn launcher with field ETAs."
        ),
        "catalogSchema": catalog.get("schemaVersion"),
        "armadaCrisis": (resource.get("armadaCrisis") or {}).get("active", True),
        # authored lore, our side only — another faction's purse is its own business
        "startingBalanceHint": {k: v for k, v in dict(starting).items() if k in ("ashwalkers", "nullmercs")},
    }


def build_faction_banks(state: dict, commerce: dict) -> dict:
    """The company's own purse only. Another faction's Tenebrium bank is that faction's mind;
    the hub never carries it (pass 8B)."""
    tnb = int(commerce.get("tenebrium") or 0)
    return {"nullmercs": tnb, "ashwalkers": tnb}


def _world_surface(state: dict) -> dict:
    """The planet the globe draws: walked maps and the roads between them (company record)."""
    try:
        return _roads.world_surface(state, ROOT)
    except Exception as exc:  # noqa: BLE001
        print(f"VA_WORLD_SURFACE_FAIL {exc}")
        return {"openMaps": [], "roads": []}


def _bond_perks(state: dict, aces: list) -> dict:
    from verdance.company.synergy import bond_perks
    try:
        return bond_perks(state, [a.get("id") for a in aces or [] if a.get("id")], ROOT)
    except Exception as exc:  # noqa: BLE001
        print(f"VA_BOND_PERKS_FAIL {exc}")
        return {"bondXp": [], "bondGifts": []}


def _water_surface(state: dict) -> dict:
    """The next sortie's waterline on every map: level, trend, zones under, and the assault word."""
    from verdance.campaign import WORLD_MAPS, waterline_surface
    out: dict = {}
    for map_id in WORLD_MAPS:
        try:
            out[map_id] = waterline_surface(state, map_id, ROOT)
        except Exception as exc:  # noqa: BLE001
            print(f"VA_WATER_SURFACE_FAIL {map_id} {exc}")
    return out


def build_hub(state: dict, war: dict) -> dict:
    repair_session_home(state)
    rep = dict(state.get("reputation") or {})
    null_rep = float(rep.get("nullmercs") or 0)
    aces = build_aces(state)
    regions = build_regions(war)
    # Soft-evaluate home clear readiness before open-node choices.
    home_eval: dict = {}
    try:

        home_eval = evaluate_home_clear(state) or {}
    except Exception:  # noqa: BLE001
        home_eval = {}
    node = build_open_node(state, regions, aces, rep)
    # Soft unlock: chips / Theaters tab only light maps that appear in journeys
    # (plus home / recommended sortie). Scales as more deploy choices are emitted.
    open_maps: set[str] = set()
    for ch in node.get("choices") or []:
        if not isinstance(ch, dict) or ch.get("kind") != "deploy":
            continue
        mid = str((ch.get("effect") or {}).get("mapId") or "").strip()
        if mid:
            open_maps.add(mid)
    for key in ("sessionHomeMap",):
        v = state.get(key)
        if v:
            open_maps.add(str(v))
    for key in ("sortieMapId", "regionHint", "sessionHomeMap"):
        v = (node or {}).get(key)
        if v:
            open_maps.add(str(v))
    camp_map = ((state.get("homeCamp") or {}).get("mapId")) or HOME_MAP_ID
    open_maps.add(str(camp_map))
    if not open_maps:
        open_maps.update({"greenest_fields", HOME_MAP_ID})
    for r in regions:
        r["selectable"] = str(r.get("mapId") or "") in open_maps
    companion = state.get("companion") or {}
    mission_n = int(state.get("missionNumber") or war.get("missionNumber") or 1)
    fresh_opening = mission_n == 1 and not state.get("history") and not state.get("lastResult")
    arc = arc_from_mission(mission_n)
    commerce = build_commerce_surface(state, mission_n)
    faction_banks = build_faction_banks(state, commerce)
    session_mode = state.get("sessionMode") or "same_map"
    occupation_model = state.get("occupationModel") or "living_shell"
    session_home = state.get("sessionHomeMap") or pick_focus_region(regions, state)

    company_surface: dict = {}
    try:
        try:

            ensure_roster(state)
        except Exception:  # noqa: BLE001
            pass

        ensure_company(state, ROOT)
        company_surface = hub_company_surface(state, ROOT)
    except Exception:  # noqa: BLE001
        company_surface = {
            "sealed": bool((state.get("company") or {}).get("sealed")),
            "preambleNeeded": not bool((state.get("company") or {}).get("sealed")),
            "core": [],
            "band": list((state.get("company") or {}).get("band") or []),
            "joinedLater": list((state.get("company") or {}).get("joinedLater") or []),
            "seatCap": 3,
            "pool": [],
            "wild": [],
        }

    # Hub capture: claimed nodes + open contracts (clear + hold under regrow).
    capture_contracts: list = []
    claim_surface: dict = {
        "occupationModel": occupation_model,
        "captureMode": "clear_hold_shell",
        "nodes": [],
        "count": 0,
    }
    try:

        capture_contracts = cnc.hub_capture_contracts(ROOT, state, limit=6)
        claim_surface = cnc.hub_claim_surface(state)
    except Exception:  # noqa: BLE001
        capture_contracts = []

    focus_map = (node.get("regionHint") if isinstance(node, dict) else None) or session_home
    theater = build_theater(state, focus_map, capture_contracts)
    home_camp = dict(state.get("homeCamp") or {"mapId": HOME_MAP_ID, "label": "Jungle shelf camp"})
    home_camp.pop("level", None)
    flags = dict(state.get("flags") or {})
    if home_eval:
        flags["homeClearReady"] = home_eval.get("homeClearReady")
        flags["homeCleared"] = home_eval.get("homeCleared")
    # The camp: what stands in the Rock Jungle. Nothing to buy here; Tenebrium is spent by building there.
    home_cleared = bool(flags.get("homeCleared") or (home_eval or {}).get("homeCleared"))
    home_camp["built"] = camp_footprint(state)
    _hp = home_pull(state)
    home_camp["pull"] = _hp["pull"]
    home_camp["worthK"] = _hp["stake"]
    home_camp["stockWanted"] = _hp["threshold"]
    home_camp["cleared"] = home_cleared
    # The muster (verdance.world.roads.muster_job): the rail's line on the two pressures, the bag and the army.
    try:
        _mj = _roads.muster_job(state, ROOT)
    except Exception as exc:  # noqa: BLE001
        print(f"VA_MUSTER_HUB_FAIL {exc}")
        _mj = None
    home_camp["muster"] = ({k: _mj[k] for k in ("tenebrium", "floor", "stakes", "army", "reserve", "cap")} if _mj else None)
    home_camp["clearReady"] = bool(flags.get("homeClearReady") or (home_eval or {}).get("homeClearReady"))
    try:

        walker_on = commander_is_unlocked(state)
    except Exception:  # noqa: BLE001
        commander = ((state.get("roster") or {}).get("commander") or {})
        walker_on = isinstance(commander, dict) and commander.get("unlocked") is True
    home_camp["commanderUnlocked"] = walker_on
    home_camp["commanderLine"] = (
        "The command walker walks with you."
        if walker_on
        else "The command walker is scrap. The company is the line until the story rebuilds it."
    )

    epilogue = build_epilogue(state, aces)
    return {
        "schemaVersion": "verdance-hub-state/1.0",
        "narrative": narrative_project(state, node.get("choices") or [], ROOT),
        "campaignId": state.get("campaignId") or war.get("campaignId") or "verdance_ashes",
        "missionNumber": mission_n,
        "arc": arc,
        "pathSignal": state.get("pathSignal") or "B",
        "seed": state.get("seed") or 28,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tagline": (
            "Found the Rock Jungle camp — or raid Greenest Fields for Tenebrium to fund it."
            if fresh_opening
            # the pathway (owner call, 2026-11-11): build at home, then invade
            else "Home is the Rock Jungle. Build the army there, then take it out along the roads."
        ),
        "sessionMode": session_mode,
        "sessionHomeMap": session_home,
        "theater": theater,
        # pass six: the interstitial faces the board and debrief draw from
        "belief": hub_belief.belief_surface(ROOT, state, None),
        "camp": hub_belief.camp_surface(state, ROOT),
        "exposure": hub_belief.exposure_surface(ROOT),
        "homeCamp": home_camp,
        "homeEval": home_eval if isinstance(home_eval, dict) else {},
        "occupationModel": occupation_model,
        "captureMode": "clear_hold_shell",
        "captureContracts": capture_contracts,
        "claimedNodes": claim_surface,
        "nodeClaims": state.get("nodeClaims") or state.get("claimedNodes") or {},
        "factionBanks": faction_banks,
        "tenebrium": commerce.get("tenebrium", 0),
        "reputation": rep,
        "companion": {
            "id": companion.get("id") or "ketha",
            "name": companion.get("name") or "Ketha",
            "morale": companion.get("morale"),
            "loyalty": companion.get("loyalty"),
            "stress": companion.get("stress"),
        },
        "bay": {
            "unlocked": null_rep >= BAY_THRESHOLD,
            "threshold": BAY_THRESHOLD,
            "label": "Null Mercs mod bay",
            "hint": (
                "Bay open — loadouts land in G8."
                if null_rep >= BAY_THRESHOLD
                else f"Bay locked — Null Mercs rep {null_rep:.0f}/{BAY_THRESHOLD}."
            ),
        },
        "commerce": commerce,
        "aces": aces,
        "supportWeb": _support_web_surface(aces, company_surface, state),
        "company": company_surface,
        "reserve": _reserve_surface(state),
        "storyState": _story_surface(state, mission_n),
        "world": _world_surface(state),
        "water": _water_surface(state),
        "theaters": _theater_surface(state),
        # Bonds worth something on the field: the Drop dialog shows the rows whose pair both drop.
        "bondPerks": _bond_perks(state, aces),
        "regions": regions,
        "node": node,
        **({"epilogue": epilogue} if epilogue else {}),
        "lastResult": _with_manifest(_load_last_hub_result(), state),
        "history": [],
        "flags": {
            "mode": "hub",
            # True until HTML is opened via hub_host (runtime clears this).
            "deployStub": True,
            "hubHostHint": "PLAY.bat",
            "source": "build_hub_state_v1",
            "shopSurface": True,
            "deployCompileLaunch": True,
            "resultPull": True,
            "modeASameMap": session_mode == "same_map",
            "captureNodeClaims": True,
            "noFreeTnbMint": True,
            "livePurchase": True,
            "companyPreamble": True,
            "companySealed": bool(company_surface.get("sealed")),
            "homeClearReady": flags.get("homeClearReady"),
            "homeCleared": flags.get("homeCleared"),
        },
    }


def _with_manifest(payload, state):
    """The last bead's manifest rides on the debrief (pass five): going / staying / destination."""
    if (payload or {}).get("terminalReason") == "mission_mismatch":
        return payload
    try:
        m = hub_belief.last_manifest(state)
    except Exception:  # noqa: BLE001
        m = None
    if not m:
        return payload
    out = dict(payload or {})
    out["manifest"] = m
    return out


def _story_surface(state: dict, mission_n: int) -> dict:
    """The story state for the hub's graph: the checkpoint graph (data/story/attractors.json)
    with how near the company stands to each checkpoint now, the six questions, the path
    signals that pick the finale, and the path so far (one snapshot per sortie)."""
    from verdance.campaign.acts import ACT2_END_MISSION, FINALE_PLANS, finale_path_for_state
    from verdance.readings import readings as rd
    doc = load_json(ROOT / "data" / "story" / "attractors.json") or {}
    face_path = ROOT / "outbox" / "readings.latest.json"
    face = None
    try:
        face = load_json(face_path) if face_path.is_file() else None
        if face and (face.get("generatedFrom") or {}).get("campaignId") != state.get("campaignId"):
            face = None
        face = face or rd.project(json.loads(json.dumps(state)), ROOT)
    except Exception:  # noqa: BLE001
        face = {}
    att = (face or {}).get("attractor") or {}
    scored = {a["id"]: a for a in att.get("all") or []}
    nodes = []
    for a in doc.get("attractors") or []:
        sc = scored.get(a["id"], {})
        nodes.append({"id": a["id"], "title": a.get("title"), "gloss": a.get("gloss"),
                      "terminal": bool(a.get("terminal")), "fidelity": sc.get("fidelity", 0.0),
                      "inside": bool(sc.get("inside")), "unmet": sc.get("unmet") or [],
                      "edges": [{"to": e.get("to"), "when": e.get("when")} for e in a.get("edges") or []]})
    g = state.get("graph") or {}
    path = {k: round(float(g.get("pathSignal" + k) or 0.0), 3) for k in ("A", "B", "C")}
    timeline = [{"mission": b.get("missionNumber"), "mapId": b.get("mapId"), "verdict": b.get("verdict"),
                 "attractor": (b.get("story") or {}).get("attractor"),
                 "settled": sum(1 for q in ((b.get("story") or {}).get("questions") or {}).values() if q.get("status") == "settled")}
                for b in state.get("history") or [] if isinstance(b, dict) and b.get("story")]
    return {
        "nodes": nodes, "current": att.get("current"), "inside": bool(att.get("inside")),
        "settledPairs": att.get("settledPairs", 0),
        "questions": [{"pair": q["pair"], "question": q.get("question"), "c": q["c"], "status": q["status"],
                       "leaning": q.get("leaning")} for q in (face or {}).get("coherence") or []],
        "path": path, "pathLeader": finale_path_for_state(state),
        "pathReads": _path_reads(),
        "finales": {k: {"kind": v["kind"], "title": v["title"]} for k, v in FINALE_PLANS.items()},
        "finaleAtMission": ACT2_END_MISSION + 1, "missionNumber": mission_n,
        "timeline": timeline,
    }


def _path_reads() -> dict:
    """What each finale path reads off the company's questions (verdance.belief.world.PATH_READS)."""
    try:
        from verdance.belief.world import PATH_READS, QUESTIONS
    except Exception:  # noqa: BLE001
        return {}
    return {k: [{"question": QUESTIONS[q]["question"], "pole": pole} for q, pole in reads] for k, reads in PATH_READS.items()}


def _reserve_surface(state: dict) -> dict:
    """The company's reserve for the hub: units, names, values, the lift limit, the suggestion."""
    from verdance.company import reserve
    try:
        return reserve.hub_surface(state, ROOT)
    except Exception as exc:  # noqa: BLE001
        print(f"VA_RESERVE_HUB_FAIL {exc}")
        return reserve.unreadable_surface(state)


def _load_last_hub_result():
    p = ROOT / "outbox" / "hub_result.latest.json"
    if not p.is_file():
        return None
    try:
        data = load_json(p)
        payload = data.get("lastResult") or data
        # Sortie-2 ghost guard: after a wipe, campaign_state is mission 1 with
        # empty history, but a leftover hub_result.latest.json can still paint
        # "sortie 2" chrome. Ignore stale result paint in that case.
        state_path = ROOT / "state" / "campaign_state.json"
        if state_path.is_file():
            try:
                state = load_json(state_path)
                mission_n = int(state.get("missionNumber") or 1)
                hist = state.get("history") or []
                if mission_n <= 1 and not hist:
                    return None
                painted = int(
                    (payload or {}).get("missionNumber")
                    or data.get("missionNumber")
                    or 0
                )
                # Result from a later mission must not override an earlier state.
                if painted and painted > mission_n:
                    return None
            except Exception:  # noqa: BLE001
                pass
        return payload
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    if not STATE_PATH.is_file():
        print(f"missing {STATE_PATH}", file=sys.stderr)
        return 1
    if not WAR_MAP_PATH.is_file():
        print(f"missing {WAR_MAP_PATH}", file=sys.stderr)
        return 1

    state = load_json(STATE_PATH)
    war = load_json(WAR_MAP_PATH)
    # Persist company scaffolding / authored roster so Drop gate + ace list match hub.
    try:

        snap = json.dumps(
            {
                "company": state.get("company"),
                "fieldPool": state.get("fieldPool"),
                "unlockPool": state.get("unlockPool"),
                "roster": state.get("roster"),
                "characters": state.get("characters"),
            },
            sort_keys=True,
        )
        ensure_roster(state)
        ensure_company(state, ROOT)
        snap2 = json.dumps(
            {
                "company": state.get("company"),
                "fieldPool": state.get("fieldPool"),
                "unlockPool": state.get("unlockPool"),
                "roster": state.get("roster"),
                "characters": state.get("characters"),
            },
            sort_keys=True,
        )
        if snap != snap2:
            STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            print(f"updated roster/company fields on {STATE_PATH}")
    except Exception as e:  # noqa: BLE001
        print(f"company/roster ensure skipped: {e}", file=sys.stderr)

    hub = build_hub(state, war)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(hub, indent=2) + "\n", encoding="utf-8")
    OUT_EMBED.write_text(
        "window.HUB_STATE = " + json.dumps(hub, indent=None) + ";\n",
        encoding="utf-8",
    )
    shop_n = len((hub.get("commerce") or {}).get("shop") or [])
    avail = sum(1 for s in ((hub.get("commerce") or {}).get("shop") or []) if s.get("available"))
    company = hub.get("company") or {}
    print(f"wrote {OUT_JSON}")
    print(f"wrote {OUT_EMBED}")
    print(
        f"aces={len(hub['aces'])} regions={len(hub['regions'])} "
        f"choices={len(hub['node']['choices'])} shop={shop_n} available={avail} "
        f"tnb={hub.get('tenebrium')} mode={hub.get('sessionMode')} "
        f"companySealed={bool(company.get('sealed'))} pool={len(company.get('pool') or [])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
