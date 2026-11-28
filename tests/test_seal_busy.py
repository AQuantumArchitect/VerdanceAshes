"""Confirm company while the seal is in flight (issue #32): busy button, one request, one outcome.
Runs the hub's real company.js in Node against a stub page. Skipped where Node is not installed."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

# A page where every element accepts anything; only the seal button is inspected.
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
const button = { disabled: false, textContent: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
const els = { "btn-seal-company-intro": button };
const doc = stub();
doc.getElementById = (id) => (els[id] ||= stub());
doc.querySelectorAll = () => [];
globalThis.document = doc;
globalThis.window = globalThis;
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.location = { protocol: "http:", origin: "http://stub" };
globalThis.setTimeout = () => 0;
globalThis.setInterval = () => 0;
console.error = () => {};

const requests = [];
globalThis.fetch = (url) => {
  if (!String(url).includes("/api/seal-company")) return Promise.reject(new Error("offline"));
  return new Promise((resolve, reject) => requests.push({
    answer: (ok, body) => resolve({ ok, status: ok ? 200 : 400, json: async () => body }),
    drop: () => reject(new Error("connection lost")),
  }));
};

const toasts = [];
els.toast = new Proxy({}, {
  get: (t, k) => (k in t ? t[k] : stub()),
  set(t, k, v) { if (k === "textContent") toasts.push(v); t[k] = v; return true; },
});

const { state } = await import("./state.js");
const company = await import("./company.js");

state.hostLive = true;
state.hub = { company: { sealed: false, seatCap: 3 }, flags: {}, commerce: { tenebrium: 99, metalK: 99 }, aces: [] };
state.crewYou = "pavise";
state.crewBand = ["solarium", "halbard"];

const busy = () => {
  assert.equal(button.disabled, true);
  assert.equal(button.textContent, "Sealing company…");
  assert.equal(button.attrs["aria-busy"], "true");
};
const ready = () => {
  assert.equal(button.disabled, false);
  assert.equal(button.textContent, "Confirm company");
  assert.equal(button.attrs["aria-busy"], "false");
};

// A refusal and a lost connection both hand the button back.
for (const fail of [(r) => r.answer(false, { ok: false, error: "no" }), (r) => r.drop()]) {
  requests.length = 0;
  const first = company.sealCompany();
  busy();
  const before = toasts.length;
  await company.sealCompany();
  assert.equal(requests.length, 1, "a second click sends nothing");
  assert.equal(toasts.length, before, "a second click says nothing");
  company.showCompanyIntro(); // a refresh re-renders the picker mid-seal
  busy();
  fail(requests[0]);
  await first;
  ready();
}

// Success: sealed, picker hidden, button no longer busy.
requests.length = 0;
let hidden = false;
els["company-intro"] = { classList: { add() {}, remove(c) { if (c === "show") hidden = true; } } };
const last = company.sealCompany();
await company.sealCompany();
assert.equal(requests.length, 1);
requests[0].answer(true, { ok: true, hub: { ...state.hub, company: { sealed: true, seatCap: 3 } } });
await last;
assert.equal(state.sealBusy, false);
assert.equal(button.attrs["aria-busy"], "false");
assert.equal(hidden, true);
console.log("SEAL_BUSY_OK " + JSON.stringify(toasts));
process.exit(0);
"""


@unittest.skipIf(NODE is None, "node is not installed")
class SealBusy(unittest.TestCase):
    def test_second_click_is_ignored_and_failure_rearms(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "console"
            shutil.copytree(ROOT / "app" / "showoff" / "console", page)
            (page / "package.json").write_text('{"type":"module"}', encoding="utf-8")
            (page / "driver.js").write_text(DRIVER, encoding="utf-8")
            r = subprocess.run([NODE, "driver.js"], cwd=page, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, (r.stderr or r.stdout)[-2000:])
        self.assertIn("SEAL_BUSY_OK", r.stdout)
        self.assertIn("Company sealed", r.stdout)


if __name__ == "__main__":
    unittest.main()
