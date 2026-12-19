"""Homecoming card (issue #81): plain-language chips built in Python, and one verdict wording.
The Node check runs the hub's real homecoming.js; skipped where Node is not installed."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
NODE = shutil.which("node")

from verdance.belief import match_credit  # noqa: E402
from verdance.hub.apply_result_to_hub import chips_from_state_and_report, last_result_payload  # noqa: E402

RAW = re.compile(r"=|resultKey|mapId|rep\.|modeA")
VERDICTS = ("victory", "partial", "defeat", "abandon", "incomplete")


def _state(heroes, flip_label="Northwest Bastion"):
    return {
        "zoneMemory": {"greenest_fields": {"GF_NW_BASTION": {"label": flip_label}}},
        "characters": {"vane": {"name": "Vane"}},
        "reputation": {"nullmercs": 3.4},
        "roster": {"heroes": heroes},
    }


def _hero(hid, name, **kw):
    return dict({"heroId": hid, "name": name, "status": "active", "level": 1, "rank": "Runner",
                 "campaignXp": 0, "lastSortieXpGain": 0}, **kw)


class ChipBuild(unittest.TestCase):
    def check(self, chips):
        for c in chips:
            self.assertIsNone(RAW.search(c), c)

    def test_victory_flip_xp_rankup(self):
        st = _state([_hero("vane", "Vane", level=2, rank="Scarred", campaignXp=105, lastSortieXpGain=12)])
        rep = {"advanceReport": {"resultKey": "verdance_ashes|va_003|3|victory", "status": "victory",
                                 "mapId": "greenest_fields", "targetZoneId": "GF_NW_BASTION", "zoneFlipped": True}}
        chips = chips_from_state_and_report(st, rep)
        self.check(chips)
        self.assertIn("Northwest Bastion taken", chips)
        self.assertIn("Vane +12 XP", chips)
        self.assertIn("Vane is now Scarred", chips)
        self.assertEqual(chips, last_result_payload(st, rep, {})["chips"])

    def test_partial_no_flip(self):
        st = _state([_hero("vane", "Vane", campaignXp=20, lastSortieXpGain=5)])
        rep = {"advanceReport": {"status": "partial", "mapId": "greenest_fields", "targetZoneId": "GF_NW_BASTION"}}
        chips = chips_from_state_and_report(st, rep)
        self.check(chips)
        self.assertEqual(chips, ["Vane +5 XP"])

    def test_defeat_wounded_hero(self):
        st = _state([_hero("vane", "Vane", status="wounded", campaignXp=10, lastSortieXpGain=3)])
        chips = chips_from_state_and_report(st, {"advanceReport": {"status": "defeat"}})
        self.check(chips)
        self.assertIn("Vane wounded", chips)

    def test_nothing_changed_no_filler(self):
        st = _state([_hero("vane", "Vane")])
        self.assertEqual(chips_from_state_and_report(st, {"advanceReport": {"status": "partial"}}), [])
        self.assertEqual(last_result_payload(st, None, {})["chips"], [])


class VerdictWording(unittest.TestCase):
    def test_one_wording(self):
        js = (ROOT / "app/showoff/console/homecoming.js").read_text(encoding="utf-8")
        docs = (ROOT / "docs/UI_ASH_CONSOLE.md").read_text(encoding="utf-8")
        from verdance_kernel import api
        self.assertIs(api._HEADLINES, match_credit._HEADLINES)
        self.assertIs(api._BANNERS, match_credit._BANNERS)
        for v in VERDICTS:
            m = re.search(rf'{v}:\s*\{{\s*banner:\s*"([^"]*)",\s*headline:\s*"([^"]*)"', js)
            self.assertIsNotNone(m, v)
            self.assertEqual((m.group(1), m.group(2)), (match_credit._BANNERS[v], match_credit._HEADLINES[v]), v)
            self.assertIn(f"| {v} | {match_credit._BANNERS[v]} | {match_credit._HEADLINES[v]} |", docs, v)
        html = (ROOT / "app/showoff/index.html").read_text(encoding="utf-8")
        for label in ("After the fight — bring it home", "Abandon sortie"):
            self.assertIn(label, html)
            self.assertIn(label, match_credit._HEADLINES["incomplete"])


DRIVER = r"""
import assert from "node:assert/strict";
const stub = () => new Proxy(function () {}, {
  get(t, k) {
    if (k === Symbol.toPrimitive) return () => "";
    if (k === Symbol.iterator) return function* () {};
    if (k === "then") return undefined;
    if (!Object.hasOwn(t, k) || k === "name" || k === "length") return (t["_" + String(k)] ||= stub());
    return t[k];
  },
  set(t, k, v) { Object.defineProperty(t, k, { value: v, writable: true, configurable: true }); return true; },
  apply() { return stub(); },
});
const els = {};
const made = [];
const doc = stub();
doc.getElementById = (id) => (els[id] ||= stub());
doc.querySelectorAll = () => [];
doc.createElement = () => {
  const e = { className: "", textContent: "", children: [], classList: { add() {} }, appendChild(c) { this.children.push(c); } };
  made.push(e);
  return e;
};
globalThis.document = doc;
globalThis.window = globalThis;
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.location = { protocol: "http:", origin: "http://stub" };
globalThis.setTimeout = () => 0;
globalThis.setInterval = () => 0;
console.error = () => {};
const chipsBox = { innerHTML: "", children: [], appendChild(c) { this.children.push(c); } };
els["hc-chips"] = chipsBox;

const { state } = await import("./state.js");
const hc = await import("./homecoming.js");
state.hub = { company: {}, flags: {}, commerce: {}, aces: [] };

const RAW = /=|resultKey|mapId|rep\.|modeA|zone=|verdict=|xp vane|rank vane|zone flip eligible|xp full|mission advances/;
const render = (patch) => { chipsBox.children = []; hc.mergeHubPatch(patch); return chipsBox.children.map((c) => c.textContent); };

const raw = ["resultKey=verdance_ashes|va_003|3|victory", "verdict=victory", "mapId=greenest_fields", "zone=GF_NW_BASTION",
  "xp vane+12", "rank vane=hardened", "rep.nullmercs=3.4", "modeA=greenest_fields:3"];
const base = { verdict: "victory", headline: "Secured.", tokens: raw, at: "t1" };

let out = render({ lastResult: { ...base, chips: ["Northwest Bastion taken", "Vane +12 XP"] }, debrief: { verdict: "victory", changed: ["zone flip eligible", "xp full", "mission advances"] } });
assert.deepEqual(out, ["Northwest Bastion taken", "Vane +12 XP"]);
for (const c of out) assert.ok(!RAW.test(c), c);

out = render({ lastResult: { ...base }, debrief: { verdict: "victory", changed: ["zone flip eligible", "xp full"] } });
assert.deepEqual(out, [], "no chips list, no chips");
console.log("CHIPS_OK");
process.exit(0);
"""


@unittest.skipIf(NODE is None, "node is not installed")
class RenderedChips(unittest.TestCase):
    def test_raw_tokens_never_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "console"
            shutil.copytree(ROOT / "app" / "showoff" / "console", page)
            (page / "package.json").write_text('{"type":"module"}', encoding="utf-8")
            (page / "driver.js").write_text(DRIVER, encoding="utf-8")
            r = subprocess.run([NODE, "driver.js"], cwd=page, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, (r.stderr or r.stdout)[-2000:])
        self.assertIn("CHIPS_OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
