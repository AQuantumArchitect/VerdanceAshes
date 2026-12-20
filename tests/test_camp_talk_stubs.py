#!/usr/bin/env python3
"""Camp talks read as written, never as a template (issue #52): no spoken line is its speaker's hook
word for word, no line recurs across pairs, and the chemistry web only picks the pair (every shipped
talk is a written one, every edge points only at talks that exist)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import camp_talk_stubs_v1 as stubs  # noqa: E402


def test_no_hook_verbatim_and_no_cross_pair_repeats():
    talks = stubs.load("camp_talks.json")["talks"]
    r = stubs.audit(talks, stubs.hooks())
    assert r["hookVerbatim"] == 0, r["verbatim"][:5]
    assert r["crossPairRepeats"] == 0, [x["line"] for x in r["repeats"][:5]]
    assert r["generated"] == 0
    embed = (ROOT / "app" / "showoff" / "camp_talks.embed.js").read_text(encoding="utf-8")
    shown = json.loads(embed.split("=", 1)[1].strip().rstrip(";"))["talks"]
    assert [t["id"] for t in shown] == [t["id"] for t in talks]


def test_the_web_points_only_at_written_talks():
    ids = {t["id"] for t in stubs.load("camp_talks.json")["talks"]}
    for e in stubs.load("support_web.json")["edges"]:
        assert set((e.get("talkIds") or {}).values()) <= ids, e["id"]


def test_the_audit_catches_a_stub():
    hook = {"anvil": "The river learns my weight."}
    talks = [{"id": "x:C", "pairId": "x", "beats": [{"speaker": "anvil", "line": "The river learns my weight."},
                                                    {"speaker": "narrator", "line": "Not enemies. Not easy."}]},
             {"id": "y:C", "pairId": "y", "beats": [{"speaker": "narrator", "line": "Not  enemies. Not easy. "}]}]
    r = stubs.audit(talks, hook)
    assert r["hookVerbatim"] == 1 and r["crossPairRepeats"] == 1
