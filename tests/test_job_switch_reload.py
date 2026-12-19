"""Hot drop: choosing another job while a field is loaded reloads it (issue #71).
Runs the hub's real operations.js in Node against a stub page and a stubbed fetch.
Skipped where Node is not installed."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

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
const doc = stub();
doc.getElementById = (id) => (els[id] ||= stub());
doc.querySelectorAll = () => [];
globalThis.document = doc;
globalThis.window = globalThis;
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.location = { protocol: "http:", origin: "http://stub" };
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};
globalThis.setInterval = () => 0;
globalThis.requestAnimationFrame = () => 0;
globalThis.Image = class {};
console.error = () => {};
const zone = (zoneId) => ({ zoneId, label: zoneId, deployDefault: true, capturable: true });
globalThis.ZONE_BOARDS = {
  the_rock_jungle: { zones: [zone("pad_a"), zone("tgt_a")] },
  eye_of_horus: { zones: [zone("pad_b"), zone("tgt_b")] },
};

const sent = [];
globalThis.fetch = async (url, init) => {
  const path = String(url).replace(/^.*\/api\//, "/api/");
  sent.push({ path, body: init && init.body ? JSON.parse(init.body) : null });
  const body = path === "/api/preload" ? { ok: true, accepted: true, phase: "loading" } : { ok: true, crewBand: [] };
  return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
};

const { state } = await import("./state.js");
const ops = await import("./operations.js");

const job = (id, mapId, pad, target) => ({
  id, kind: "deploy", title: id,
  effect: { mapId, contractKind: "seize_lane", preferredDeployZoneId: pad, captureZoneIds: [target], padLocked: true },
});
state.hostLive = true;
state.hub = {
  company: { sealed: true, seatCap: 3 }, flags: { companySealed: true }, commerce: { tenebrium: 9, metalK: 9 },
  aces: [], node: { choices: [job("c_a", "the_rock_jungle", "pad_a", "tgt_a"), job("c_b", "eye_of_horus", "pad_b", "tgt_b")] },
};
state.crewYou = "pavise";
state.crewBand = ["solarium", "halbard"];
const preloads = () => sent.filter((r) => r.path === "/api/preload");
const settle = () => new Promise((r) => setImmediate(r));

// Choose job A, open the sheet: its field starts loading.
ops.onChoice("c_a");
ops.showDropConfirm();
await settle();
assert.equal(preloads().length, 1);
assert.equal(preloads()[0].body.mapId, "the_rock_jungle");
assert.equal(state.warm.phase, "loading");

// Back to the jobs, reopen for the same job: resumes, no reload.
ops.hideDropConfirm();
ops.showDropConfirm();
await settle();
assert.equal(preloads().length, 1, "the same job sends no second preload");

// Pick job B while A loads, reopen the sheet: B's field is requested.
ops.hideDropConfirm();
ops.onChoice("c_b");
ops.showDropConfirm();
await settle();
assert.equal(preloads().length, 2, "another job reloads the field");
assert.equal(preloads()[1].body.mapId, "eye_of_horus");
assert.deepEqual(preloads()[1].body.marks.captureZoneIds, ["tgt_b"]);
assert.equal(preloads()[1].body.marks.deployZoneId, "pad_b");
assert.equal(state.warm.phase, "loading");

// And again for B: still no reload.
ops.hideDropConfirm();
ops.showDropConfirm();
await settle();
assert.equal(preloads().length, 2);

// The drop carries the current plan.
state.warm.phase = "ready";
state.dropTab = "reserve";
ops.onDropConfirmGo();
await settle();
const drops = sent.filter((r) => r.path === "/api/drop");
assert.equal(drops.length, 1);
assert.equal(drops[0].body.plan.mapId, "eye_of_horus");
assert.deepEqual(drops[0].body.plan.marks.captureZoneIds, ["tgt_b"]);
console.log("JOB_SWITCH_OK");
process.exit(0);
"""


@unittest.skipIf(NODE is None, "node is not installed")
class JobSwitchReload(unittest.TestCase):
    def test_another_job_reloads_the_field_and_the_drop_carries_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "console"
            shutil.copytree(ROOT / "app" / "showoff" / "console", page)
            (page / "package.json").write_text('{"type":"module"}', encoding="utf-8")
            (page / "driver.js").write_text(DRIVER, encoding="utf-8")
            r = subprocess.run([NODE, "driver.js"], cwd=page, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, (r.stderr or r.stdout)[-2000:])
        self.assertIn("JOB_SWITCH_OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
