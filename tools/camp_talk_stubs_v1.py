#!/usr/bin/env python3
"""Stub check for the camp talks (issue #52): spoken lines that are the speaker's own hook word for
word, and lines that recur in more than one pair's talks. Either one makes a talk read as a template.

    python tools/camp_talk_stubs_v1.py                 data/story/camp_talks.json, counts
    python tools/camp_talk_stubs_v1.py --list          also every offending line and where it sits
    python tools/camp_talk_stubs_v1.py --md FILE       write the report as Markdown

Hooks come from data/story/hero_codex.json (voice.hook). Lines compare after trimming and collapsing
whitespace; narrator lines count for repeats, not for hooks. Exit status 1 if either count is above 0.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORY = ROOT / "data" / "story"


def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def load(name: str):
    return json.loads((STORY / name).read_text(encoding="utf-8-sig"))


def hooks() -> dict:
    return {h["heroId"]: norm((h.get("voice") or {}).get("hook")) for h in load("hero_codex.json")["heroes"]}


def audit(talks: list, hook_of: dict) -> dict:
    """Counts over the talks given. Pure: the test calls it on the shipped file."""
    spoken = 0
    verbatim = []
    pairs_of = defaultdict(set)
    where = defaultdict(list)
    for t in talks:
        for b in t.get("beats") or []:
            line, who = norm(b.get("line")), b.get("speaker")
            if not line:
                continue
            pairs_of[line].add(t.get("pairId"))
            where[line].append(t.get("id"))
            if who == "narrator":
                continue
            spoken += 1
            if hook_of.get(who) and line == hook_of[who]:
                verbatim.append({"talk": t.get("id"), "speaker": who, "line": line})
    repeats = sorted(({"line": ln, "pairs": len(p), "talks": where[ln]} for ln, p in pairs_of.items() if len(p) > 1),
                     key=lambda r: (-r["pairs"], r["line"]))
    return {"talks": len(talks), "generated": sum(1 for t in talks if t.get("generated") is not False),
            "spokenLines": spoken, "hookVerbatim": len(verbatim), "crossPairRepeats": len(repeats),
            "crossPairRepeatUses": sum(len(r["talks"]) for r in repeats), "verbatim": verbatim, "repeats": repeats}


def report(r: dict, full: bool) -> list:
    out = [f"camp_talks.json: {r['talks']} talks ({r['generated']} generated), {r['spokenLines']} spoken lines",
           f"hook-verbatim lines: {r['hookVerbatim']}",
           f"cross-pair repeats: {r['crossPairRepeats']} lines, used {r['crossPairRepeatUses']} times"]
    if full:
        out += ["", "## Hook verbatim", ""] + [f"- {v['talk']} · {v['speaker']}: {v['line']}" for v in r["verbatim"]]
        out += ["", "## Cross-pair repeats", ""] + [f"- {x['pairs']} pairs: {x['line']}  ({', '.join(x['talks'])})"
                                                    for x in r["repeats"]]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--md")
    a = ap.parse_args()
    r = audit(load("camp_talks.json").get("talks") or [], hooks())
    lines = report(r, a.list or bool(a.md))
    print("\n".join(lines))
    if a.md:
        Path(a.md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if r["hookVerbatim"] or r["crossPairRepeats"] else 0


if __name__ == "__main__":
    sys.exit(main())
