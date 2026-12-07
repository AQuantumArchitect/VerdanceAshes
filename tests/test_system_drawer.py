"""System drawer panels (issue #68): Save / Load / Reset open in-hub panels, no browser prompt.
Runs the hub's real system.js in Node against a stub page. Skipped where Node is not installed."""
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
// A small real element tree for the panel; everything else is the permissive stub.
class El {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.hidden = false; this.disabled = false; this.value = ""; this.textContent = ""; }
  append(...k) { this.children.push(...k); }
  replaceChildren(...k) { this.children = k; }
  setAttribute(k, v) { this.attrs[k] = v; }
  find(pred, out = []) { if (pred(this)) out.push(this); this.children.forEach(c => c.find && c.find(pred, out)); return out; }
}
const els = {};
const doc = stub();
doc.getElementById = (id) => (els[id] ||= stub());
doc.createElement = (tag) => new El(tag);
doc.querySelectorAll = () => [];
globalThis.document = doc;
globalThis.window = globalThis;
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
globalThis.location = { protocol: "http:", origin: "http://stub" };
globalThis.setTimeout = () => 0;
globalThis.setInterval = () => 0;
console.error = () => {};
let prompts = 0;
globalThis.prompt = () => { prompts++; return null; };
globalThis.confirm = () => { prompts++; return false; };

const panel = new El("section"); panel.hidden = true; els["cc-sys-panel"] = panel;
const requests = [];
const calls = [];
globalThis.fetch = (url, opts) => {
  const u = String(url);
  if (u.includes("/api/saves")) return Promise.resolve({ ok: true, status: 200, json: async () => ({ ok: true, saves: [
    { id: "alpha", label: "Alpha", missionNumber: 2, savedAt: "2026-01-01T10:00:00Z" },
    { id: "beta", label: "Beta", missionNumber: 3, savedAt: "2026-01-02T10:00:00Z" } ] }) });
  if (/save-campaign|load-campaign|reset-campaign/.test(u)) {
    calls.push({ u, body: JSON.parse(opts.body) });
    return new Promise((resolve) => requests.push({
      answer: (ok, body) => resolve({ ok, status: ok ? 200 : 400, json: async () => body }) }));
  }
  return Promise.reject(new Error("offline"));
};
const toasts = [];
els.toast = new Proxy({}, {
  get: (t, k) => (k in t ? t[k] : stub()),
  set(t, k, v) { if (k === "textContent") toasts.push(v); t[k] = v; return true; },
});

const { state } = await import("./state.js");
const system = await import("./system.js");
state.hostLive = true;
state.hub = { missionNumber: 1, company: { sealed: false, seatCap: 3 }, flags: {}, commerce: {}, aces: [] };
system.installSystemDrawer();
const tick = () => new Promise(r => setImmediate(r));
const btn = (label) => panel.find(e => e.tag === "button" && (e.textContent === label || e.attrs["aria-busy"] === "true"))[0];
const go = () => panel.find(e => e.tag === "button" && e.className === "cc-sys-go")[0];
const msg = () => panel.find(e => e.className === "cc-sys-msg")[0];

// Reset: nothing is sent until YES is typed; refusal shows in the panel.
els["btn-reset-campaign"].onclick();
assert.equal(panel.hidden, false);
const yes = panel.find(e => e.tag === "input")[0];
assert.equal(go().disabled, true);
go().onclick(); await tick();
assert.equal(calls.length, 0, "no request before YES");
yes.value = "no"; yes.oninput();
assert.equal(go().disabled, true);
yes.value = " yes "; yes.oninput();
assert.equal(go().disabled, false);
go().onclick(); go().onclick(); await tick();
assert.equal(calls.length, 1, "second click while busy sends one request");
assert.equal(go().disabled, true);
assert.equal(go().textContent, "Resetting…");
assert.equal(go().attrs["aria-busy"], "true");
requests[0].answer(false, { ok: false, error: "kernel is mid-sortie" });
await tick(); await tick();
assert.equal(msg().hidden, false);
assert.equal(msg().textContent, "kernel is mid-sortie");
assert.ok(toasts.includes("kernel is mid-sortie"));
assert.equal(go().textContent, "Reset campaign");
assert.equal(go().attrs["aria-busy"], "false");

// Load: the slot clicked is the slot sent.
calls.length = 0; requests.length = 0;
await els["btn-load-campaign"].onclick();
const slots = panel.find(e => e.dataset && e.dataset.slot);
assert.deepEqual(slots.map(s => s.dataset.slot), ["alpha", "beta"]);
slots[1].onclick();
go().onclick(); go().onclick(); await tick();
assert.equal(calls.length, 1);
assert.equal(calls[0].body.slot, "beta");
assert.equal(go().attrs["aria-busy"], "true");
requests[0].answer(false, { ok: false, error: "no" });
await tick(); await tick();

// Save: mission_N default goes out as typed.
calls.length = 0; requests.length = 0;
els["btn-save-campaign"].onclick();
const name = panel.find(e => e.tag === "input")[0];
assert.equal(name.value, "mission_1");
go().onclick(); go().onclick(); await tick();
assert.equal(calls.length, 1);
assert.equal(calls[0].body.slot, "mission_1");

assert.equal(prompts, 0, "window.prompt / confirm never called");
console.log("SYSTEM_DRAWER_OK");
process.exit(0);
"""


@unittest.skipIf(NODE is None, "node is not installed")
class SystemDrawer(unittest.TestCase):
    def test_panels_replace_prompts(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "console"
            shutil.copytree(ROOT / "app" / "showoff" / "console", page)
            (page / "package.json").write_text('{"type":"module"}', encoding="utf-8")
            (page / "driver.js").write_text(DRIVER, encoding="utf-8")
            r = subprocess.run([NODE, "driver.js"], cwd=page, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, (r.stderr or r.stdout)[-2000:])
        self.assertIn("SYSTEM_DRAWER_OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
