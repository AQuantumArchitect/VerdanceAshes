"""Knowledge decay and rumor: how old the company's read of each zone is, and what it heard.

A zone's read is exact on the Drop that measured it and goes vague as Drops pass without
eyes on it; a freshly measured neighbour slows that, because scouts on the next ridge see
some of it. Offscreen clashes in a zone next to one the company just measured come home as
rumors with a source zone and an age, never as facts. Classical bookkeeping over the save;
the parameters live in data/story/knowledge_decay.json and apply to every zone alike.

``refresh_zone_knowledge`` stamps ``zone_mem["knowledge"]``; ``measure.expected_presence_band``
widens its band by that stamp, so every briefing that quotes a band is honestly vaguer for a
stale zone.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from verdance.common import WORKSPACE_ROOT, canonical_map_id, load_json

KNOWLEDGE_FILE = Path("data") / "story" / "knowledge_decay.json"

_PARAMS_CACHE: Dict[str, Dict[str, Any]] = {}


def load_knowledge_params(workspace: Optional[Path] = None) -> Dict[str, Any]:
    """The decay rule's named parameters: the workspace copy, else the repo's. {} turns it off."""
    roots = ([Path(workspace)] if workspace is not None else []) + [WORKSPACE_ROOT]
    for root in roots:
        path = root / KNOWLEDGE_FILE
        key = str(path)
        if key in _PARAMS_CACHE:
            return _PARAMS_CACHE[key]
        if path.exists():
            try:
                data = load_json(path)
            except Exception:
                continue
            if isinstance(data, dict):
                _PARAMS_CACHE[key] = data
                return data
    return {}


def _num(block: Mapping[str, Any], key: str, default: float = 0.0) -> float:
    try:
        return float(block.get(key, default))
    except (TypeError, ValueError):
        return default


def current_drop(state: Mapping[str, Any]) -> int:
    """The Drop being briefed (state.missionNumber). Reads are aged against the one before it."""
    return max(1, int(state.get("missionNumber", 1) or 1))


def drops_since(drop: Optional[int], now: int) -> int:
    """Drops played since ``drop``: 0 for the Drop just played. Never measured counts from Drop 0."""
    return max(0, int(now) - 1 - int(drop if drop is not None else 0))


def confidence_width(age_drops: float, neighbour_age: Optional[float], params: Mapping[str, Any]) -> Dict[str, float]:
    """The smooth rule. Width grows with Drops since measured toward ``width.ceiling``; a measured
    neighbour of age n relieves up to ``neighbour.relief`` of that staleness, halving every
    ``neighbour.reliefHalfLifeDrops``."""
    width_p = params.get("width") or {}
    neigh_p = params.get("neighbour") or {}
    ceiling = max(0.0, _num(width_p, "ceiling", 0.0))
    half = max(1e-6, _num(width_p, "halfWidthDrops", 1.0))
    relief = 0.0
    if neighbour_age is not None:
        relief_max = min(1.0, max(0.0, _num(neigh_p, "relief", 0.0)))
        relief_half = max(1e-6, _num(neigh_p, "reliefHalfLifeDrops", 1.0))
        relief = relief_max * 0.5 ** (max(0.0, float(neighbour_age)) / relief_half)
    staleness = max(0.0, float(age_drops)) * (1.0 - relief)
    width = ceiling * (1.0 - 0.5 ** (staleness / half))
    return {"staleness": staleness, "relief": relief, "width": width}


def _adjacency(workspace: Optional[Path], map_id: str,
               given: Optional[Mapping[str, Mapping[str, Sequence[str]]]]) -> Dict[str, List[str]]:
    if given is not None:
        block = given.get(map_id) or given.get(canonical_map_id(map_id)) or {}
        return {str(k): [str(n) for n in v] for k, v in block.items()}
    from verdance.world.offscreen_clash import load_map_adjacency
    return load_map_adjacency(workspace or WORKSPACE_ROOT, map_id)


def _all_adjacency(workspace: Optional[Path]) -> Optional[Dict[str, Dict[str, List[str]]]]:
    """Every map's same-map edges from one read of the world zone graph; None if there is none."""
    from verdance.world import zone_graph as wzg
    try:
        graph = wzg.load_world_zone_graph(Path(workspace or WORKSPACE_ROOT))
        if graph:
            return {str(m): {str(z): [str(n) for n in ns] for z, ns in block.items()}
                    for m, block in wzg.adjacency_from_graph(graph, kinds={"same_map"}).items()}
    except Exception:
        pass
    return None


def _neighbours(adj: Mapping[str, Sequence[str]], zone_id: str) -> List[str]:
    """Both directions: an authored edge either way makes two zones neighbours."""
    out = set(str(n) for n in adj.get(zone_id) or [])
    out.update(str(k) for k, v in adj.items() if zone_id in (v or []))
    out.discard(zone_id)
    return sorted(out)


def stamp_measured(state: Dict[str, Any], map_id: str, zone_ids: Iterable[str]) -> None:
    """The Drop just played measured these zones."""
    drop = current_drop(state)
    zones = (state.get("zoneMemory") or {}).get(canonical_map_id(map_id)) or {}
    for zid in zone_ids:
        zone_mem = zones.get(str(zid))
        if isinstance(zone_mem, dict):
            zone_mem["measuredAtDrop"] = drop


def refresh_zone_knowledge(state: Dict[str, Any], workspace: Optional[Path] = None,
                           adjacency: Optional[Mapping[str, Mapping[str, Sequence[str]]]] = None,
                           params: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Stamp ``knowledge`` on every zone for the Drop about to be briefed. Idempotent."""
    params = load_knowledge_params(workspace) if params is None else params
    now = current_drop(state)
    band_p = params.get("band") or {}
    low_shrink = min(1.0, max(0.0, _num(band_p, "lowShrink", 0.0)))
    high_stretch = max(0.0, _num(band_p, "highStretch", 0.0))
    widest = 0.0
    if adjacency is None and params:
        adjacency = _all_adjacency(workspace)
    for map_id, zones in (state.get("zoneMemory") or {}).items():
        if not isinstance(zones, dict):
            continue
        adj = _adjacency(workspace, map_id, adjacency) if params else {}
        for zone_id, zone_mem in zones.items():
            if not isinstance(zone_mem, dict):
                continue
            age = drops_since(zone_mem.get("measuredAtDrop"), now)
            best_age: Optional[int] = None
            best_id: Optional[str] = None
            for nid in _neighbours(adj, str(zone_id)):
                n_mem = zones.get(nid)
                if not isinstance(n_mem, dict) or n_mem.get("measuredAtDrop") is None:
                    continue
                n_age = drops_since(n_mem.get("measuredAtDrop"), now)
                if best_age is None or n_age < best_age:
                    best_age, best_id = n_age, nid
            rule = confidence_width(age, best_age, params)
            width = rule["width"]
            widest = max(widest, width)
            zone_mem["knowledge"] = {
                "measuredAtDrop": zone_mem.get("measuredAtDrop"),
                "dropsSinceMeasured": age,
                "freshestNeighbour": best_id,
                "neighbourDropsSince": best_age,
                "staleness": round(rule["staleness"], 4),
                "width": round(width, 4),
                "bandLowScale": round(1.0 - low_shrink * width, 4),
                "bandHighScale": round(1.0 + high_stretch * width, 4),
            }
    return {"drop": now, "widest": round(widest, 4)}


def record_clash_rumors(state: Dict[str, Any], clash_events: Iterable[Mapping[str, Any]],
                        workspace: Optional[Path] = None,
                        adjacency: Optional[Mapping[str, Mapping[str, Sequence[str]]]] = None,
                        params: Optional[Mapping[str, Any]] = None) -> List[Dict[str, Any]]:
    """Offscreen clashes seen from a zone measured this Drop become rumors with that zone as the
    source. A clash nobody of ours was next to stays unheard. One rumor per zone per Drop; a flip
    outranks a clash."""
    params = load_knowledge_params(workspace) if params is None else params
    if not params:
        return []
    drop = current_drop(state)
    zm_all = state.get("zoneMemory") or {}
    found: Dict[tuple, Dict[str, Any]] = {}
    adj_cache: Dict[str, Dict[str, List[str]]] = {}
    for ev in clash_events or []:
        if not isinstance(ev, Mapping) or ev.get("skipped"):
            continue
        map_id = canonical_map_id(ev.get("mapId") or "")
        zones = zm_all.get(map_id) or {}
        if not zones:
            continue
        if map_id not in adj_cache:
            adj_cache[map_id] = _adjacency(workspace, map_id, adjacency)
        adj = adj_cache[map_id]
        pair = [str(z) for z in (ev.get("zoneA"), ev.get("zoneB")) if z]

        def measured_now(zid: str) -> bool:
            mem = zones.get(zid)
            return isinstance(mem, dict) and mem.get("measuredAtDrop") == drop

        flipped = bool(ev.get("flipped"))
        subjects = [str(ev["zoneId"])] if flipped and ev.get("zoneId") else pair
        for zid in subjects:
            if measured_now(zid):
                continue  # we were there; that is a measurement, not a rumor
            # The clash partner is adjacent by construction; authored edges add the rest.
            near = set(_neighbours(adj, zid)) | {z for z in pair if z != zid}
            sources = sorted(z for z in near if measured_now(z))
            if not sources:
                continue
            src = sources[0]
            mem = zones.get(zid) or {}
            src_mem = zones.get(src) or {}
            rumor = {
                "kind": "rumor",
                "about": "flip" if flipped else "clash",
                "mapId": map_id,
                "zoneId": zid,
                "label": mem.get("label", zid),
                "sourceZoneId": src,
                "sourceLabel": src_mem.get("label", src),
                "heardAtDrop": drop,
                "winnerFaction": ev.get("winnerFaction"),
                "loserFaction": ev.get("loserFaction"),
            }
            if flipped:
                rumor["toFaction"] = ev.get("toFaction")
                rumor["fromFaction"] = ev.get("fromFaction")
            key = (map_id, zid)
            if key not in found or (flipped and found[key]["about"] != "flip"):
                found[key] = rumor
    new = [found[k] for k in sorted(found)]
    if new:
        book = state.setdefault("zoneRumors", [])
        book[:] = [r for r in book if not (r.get("heardAtDrop") == drop
                                           and (r.get("mapId"), r.get("zoneId")) in found)]
        book.extend(new)
        keep = max(1, int(_num(params.get("rumors") or {}, "keep", 24)))
        if len(book) > keep:
            del book[:-keep]
    return new


def rumor_superseded(state: Mapping[str, Any], rumor: Mapping[str, Any]) -> bool:
    """Has the company measured the rumored zone since hearing the rumor?"""
    map_id = canonical_map_id(rumor.get("mapId") or "")
    zones = (state.get("zoneMemory") or {}).get(map_id) or {}
    zone = zones.get(str(rumor.get("zoneId"))) or {}
    measured = zone.get("measuredAtDrop")
    heard = rumor.get("heardAtDrop")
    return measured is not None and heard is not None and int(measured) > int(heard)


def fresh_rumors(state: Mapping[str, Any], params: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Recent rumors still unverified, newest first, each with its age in Drops."""
    rp = params.get("rumors") or {}
    max_age = _num(rp, "maxBriefingAgeDrops", 0.0)
    limit = max(0, int(_num(rp, "maxBriefingLines", 0.0)))
    now = current_drop(state)
    rows = []
    for r in state.get("zoneRumors") or []:
        if not isinstance(r, dict):
            continue
        age = drops_since(r.get("heardAtDrop"), now)
        if age <= max_age and not rumor_superseded(state, r):
            rows.append(dict(r, ageDrops=age))
    rows.sort(key=lambda r: (r["ageDrops"], r.get("about") != "flip", str(r.get("mapId")), str(r.get("zoneId"))))
    return rows[:limit]


def _faction_name(params: Mapping[str, Any], faction: Any) -> str:
    names = params.get("factionNames") or {}
    return str(names.get(str(faction or "").lower()) or faction or "someone")


def _when(age: int) -> str:
    return "last Drop" if age <= 0 else "{} Drops back".format(age + 1)


def rumor_fields(rumor: Mapping[str, Any], params: Mapping[str, Any]) -> Dict[str, str]:
    return {
        "zone": str(rumor.get("label") or rumor.get("zoneId")),
        "source": str(rumor.get("sourceLabel") or rumor.get("sourceZoneId")),
        "winner": _faction_name(params, rumor.get("winnerFaction")),
        "loser": _faction_name(params, rumor.get("loserFaction")),
        "faction": _faction_name(params, rumor.get("toFaction") or rumor.get("winnerFaction")),
        "when": _when(int(rumor.get("ageDrops") or 0)),
    }


def stale_zone_fields(map_id: str, zone_mem: Mapping[str, Any]) -> Dict[str, str]:
    from .measure import expected_presence_band
    k = zone_mem.get("knowledge") or {}
    band = expected_presence_band(map_id, dict(zone_mem))
    age = int(k.get("dropsSinceMeasured") or 0)
    return {
        "zone": str(zone_mem.get("label") or zone_mem.get("zoneId")),
        "drops": str(age + 1),
        "low": rough(band["low"], up=False),
        "high": rough(band["high"], up=True),
    }


def rough(value: Any, up: bool) -> str:
    """A vague band is spoken vaguely: outward to the hundred, with thousands separators."""
    n = max(0, int(value or 0))
    n = -(-n // 100) * 100 if up else (n // 100) * 100
    return "{:,}".format(n)


__all__ = [
    "load_knowledge_params",
    "confidence_width",
    "stamp_measured",
    "refresh_zone_knowledge",
    "record_clash_rumors",
    "rumor_superseded",
    "fresh_rumors",
    "rumor_fields",
    "stale_zone_fields",
    "rough",
]
