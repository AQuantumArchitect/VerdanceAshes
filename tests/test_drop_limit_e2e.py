"""The first drop you can pick for never reads a limit of 0 (playtest 2026-11-13: "it's giving me
zero"; #29). End to end: the campaign save, through the hub payload build_hub writes, into the
shipped reserve.js run under Node. The screen tests are skipped where Node is not installed."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from verdance.campaign import build_war_map
from verdance.campaign.schema import default_v1_state, migrate_state
from verdance.company import reserve as R
from verdance.company.company import seal_company
from verdance.hub.build_hub_state import build_hub

ROOT = Path(__file__).resolve().parents[1]
CONSOLE = ROOT / "app" / "showoff" / "console"
NODE = shutil.which("node")

# Loads the page's own modules with only the DOM they touch: one host element for the reserve.
HARNESS = """
const host = { innerHTML: "" };
globalThis.window = {};
globalThis.document = { getElementById: (id) => id === "drop-reserve" ? host : null };
const { state } = await import("./state.js");
const R = await import("./reserve.js");
let input = "";
for await (const chunk of process.stdin) input += chunk;
const out = JSON.parse(input).map((hub) => {
  state.hub = hub;
  state.reserveBring = null;
  R.renderReserve(false);
  const sent = R.chosenBring();
  return { html: host.innerHTML, tab: R.reserveTabStatus(), sendsChoice: sent !== undefined, sent: sent || null };
});
process.stdout.write(JSON.stringify(out));
"""


def sealed_company():
    state = migrate_state(default_v1_state())
    ok, err, _ = seal_company(state, ["pavise", "solarium", "halbard"], workspace=ROOT)
    assert ok, err
    return state


def hub_payload(state):
    """The payload as the page receives it: build_hub, through JSON."""
    state = json.loads(json.dumps(state))
    return json.loads(json.dumps(build_hub(state, build_war_map(state))))


def screens(hubs):
    """The drop screen reserve.js paints for each hub payload."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for name in ("reserve.js", "state.js", "render.js"):
            shutil.copy(CONSOLE / name, d / name)
        (d / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        (d / "harness.js").write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, "harness.js"], cwd=tmp, input=json.dumps(hubs), capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def shows_no_zero_limit(screen):
    text = screen["html"] + " | " + screen["tab"]
    for bad in ("drop limit <b>0<", "drop limit 0", "</b> of 0<", "of 0 ", "grows by 0 ", "NaN", "undefined", "null"):
        assert bad not in text, (bad, text)
    assert not screen["tab"].endswith(" of 0"), screen["tab"]


class HubPayload(unittest.TestCase):
    def test_a_fresh_save_and_a_freshly_sealed_company_start_at_1000(self):
        for state in (migrate_state(default_v1_state()), sealed_company()):
            self.assertEqual(state["history"], [])
            rsv = hub_payload(state)["reserve"]
            self.assertEqual((rsv["liftCap"], rsv["missionsPlayed"]), (1000, 0))

    def test_one_played_sortie_makes_it_2000_and_an_abandon_does_not_count(self):
        state = sealed_company()
        state["history"] = [{"verdict": "abandon", "mapId": "greenest_fields"}]
        self.assertEqual(hub_payload(state)["reserve"]["liftCap"], 1000)
        state["history"].append({"verdict": "partial", "mapId": "greenest_fields"})
        self.assertEqual(hub_payload(state)["reserve"]["liftCap"], 2000)

    def test_a_reserve_the_kernel_cannot_read_still_carries_the_true_limit(self):
        state = sealed_company()
        state["history"] = [{"verdict": "partial", "mapId": "greenest_fields"}]
        with mock.patch.object(R, "hub_surface", side_effect=ValueError("bad cost row")):
            rsv = hub_payload(state)["reserve"]
        self.assertTrue(rsv["unreadable"])
        self.assertEqual((rsv["liftCap"], rsv["perMission"]), (2000, 1000))

    def test_even_a_limit_that_cannot_be_worked_out_is_the_1k_start(self):
        self.assertEqual(R.unreadable_surface({"history": 7})["liftCap"], 1000)


@unittest.skipIf(NODE is None, "node is not installed")
class DropScreen(unittest.TestCase):
    def test_an_empty_reserve_still_shows_the_limit_and_its_meter(self):
        state = sealed_company()
        first = hub_payload(state)
        self.assertEqual(first["reserve"]["units"], [])
        state["history"] = [{"verdict": "partial", "mapId": "greenest_fields"}]
        for hub, cap, tab in zip((first, hub_payload(state)), ("1000", "2000"), ("1,000", "2,000")):
            s = screens([hub])[0]
            shows_no_zero_limit(s)
            self.assertIn(f"drop limit <b>{tab}</b>", s["html"])
            self.assertIn('class="rv-meter"', s["html"])
            self.assertIn("Nothing in reserve yet", s["html"])
            self.assertEqual(s["tab"].replace(" ", " "), f"drop limit {tab}")

    def test_the_first_pick_is_made_against_1000(self):
        state = sealed_company()
        state["roster"]["reserve"] = {"legck": 1, "armfboy": 10}
        hub = hub_payload(state)
        s = screens([hub])[0]
        shows_no_zero_limit(s)
        self.assertIn("</b> of 1,000", s["html"])
        self.assertTrue(s["tab"].endswith(" of 1,000"), s["tab"])
        self.assertEqual(s["sent"], hub["reserve"]["suggested"])

    def test_a_missing_surface_or_limit_prints_no_limit(self):
        unit = {"unitDef": "legck", "name": "Constructor", "count": 2, "value": 150, "builder": True}
        hubs = [
            {},                                                     # no hub.reserve at all
            {"reserve": {"units": [], "liftCap": 0, "suggested": {}}},        # the old Python fallback
            {"reserve": {"units": [unit], "suggested": {"legck": 2}}},        # no limit field
            {"reserve": {"units": [unit], "dropLimit": 1000, "suggested": {}}},  # a different field
        ]
        out = screens(hubs)
        for s in out:
            shows_no_zero_limit(s)
            self.assertNotIn("rv-meter", s["html"])
            self.assertEqual(s["tab"], "mercenaries and gear")
        self.assertIn("did not load", out[0]["html"])
        self.assertNotIn("Nothing in reserve yet", out[0]["html"])
        # an unknown limit does not act as 0: a unit can still be added (the kernel trims at the drop)
        self.assertIn('data-rv-plus="legck"', out[3]["html"])
        self.assertNotRegex(out[3]["html"], r'data-rv-plus="legck"[^>]*disabled')

    def test_no_reserve_loaded_sends_no_choice_so_the_kernel_boards_its_suggestion(self):
        unreadable = R.unreadable_surface({"history": []})
        for s in screens([{}, {"reserve": unreadable}]):
            self.assertFalse(s["sendsChoice"])
            self.assertNotIn("Nothing in reserve yet", s["html"])
        s = screens([{"reserve": unreadable}])[0]
        self.assertIn("drop limit <b>1,000</b>", s["html"])

    def test_the_drop_sheet_takes_its_tab_line_and_its_choice_from_reserve_js(self):
        ops = (CONSOLE / "operations.js").read_text(encoding="utf-8")
        self.assertIn('put("reserve", reserveTabStatus())', ops)
        self.assertEqual(ops.count("chosenBring()"), 2)   # the deploy plan and the drop
        self.assertNotIn("liftCap", ops)


if __name__ == "__main__":
    unittest.main()
