// The reserve: the army the company built and lifted home. At the drop the player picks what
// boards, up to the drop limit (liftCap in the kernel: metal value, +1k with every sortie played).
// The kernel clamps the same way, so this is a view of the rule, not the rule.
//
// One row per unit type, with how many board and − / + (playtest, 2026-11-04: 22 identical kit
// tiles read as noise).
//
// The drop limit is never below the kernel's starting 1k, so a missing, zero or junk liftCap means
// "not loaded", and the screen then prints no limit (playtest, 2026-11-13: "it's giving me zero").
import { state } from "./state.js";
import { $, esc } from "./render.js";

function surface() { return state.hub.reserve || {}; }
function dropLimit() {
  const n = Number(surface().liftCap);
  return Number.isFinite(n) && n > 0 ? n : null;
}
// false: the hub sent no reserve, or the kernel could not read it. That is not an empty reserve.
function reserveLoaded() { return Array.isArray(surface().units) && !surface().unreadable; }
const row = (def) => (surface().units || []).find(u => u.unitDef === def) || {};
const valueOf = (def) => row(def).value || 0;
const metal = (v) => Math.round(Number(v) || 0).toLocaleString("en-US");
export function bringValue(bring) {
  return Object.entries(bring || {}).reduce((s, [d, n]) => s + valueOf(d) * n, 0);
}
export function resetReserveBring() { state.reserveBring = { ...(surface().suggested || {}) }; }
export function reserveBring() {
  if (!state.reserveBring) resetReserveBring();
  return state.reserveBring;
}
// What the drop and the deploy plan send. With no reserve loaded the player chose nothing, so send
// no choice and the kernel boards its suggestion; an empty {} would board nothing.
export function chosenBring() { return reserveLoaded() ? { ...reserveBring() } : undefined; }
// The "What comes" tab's status line. An empty reserve shows the limit alone, with no "0 of".
export function reserveTabStatus() {
  const cap = dropLimit();
  if (!cap) return "mercenaries and gear";
  if (!reserveLoaded() || !surface().units.length) return `drop limit ${metal(cap)}`;
  return `dropping ${metal(bringValue(reserveBring()))} of ${metal(cap)}`;
}

function setCount(def, n) {
  const bring = reserveBring();
  const cap = dropLimit() ?? Infinity;   // not loaded: the kernel still trims at the drop
  const have = row(def).count || 0;
  n = Math.max(0, Math.min(have, n));
  const others = bringValue(bring) - valueOf(def) * (bring[def] || 0);
  const v = valueOf(def);
  if (v > 0) n = Math.min(n, Math.max(0, Math.floor((cap - others) / v)));
  if (n) bring[def] = n; else delete bring[def];
}

// The limit's rule shows with or without a reserve: before anything is home, the player should
// already know what they may bring and that it grows. The numbers are the kernel's.
function limitRule(s) {
  if (!s.base || !s.perMission) return "";
  return `<p class="rv-note" title="How much of the reserve a drop can start with, in metal value">` +
    `The drop limit starts at ${metal(s.base)} metal and grows by ${metal(s.perMission)} with every sortie you fight.</p>`;
}

export function renderReserve(locked) {
  const host = $("drop-reserve");
  if (!host) return;
  const s = surface();
  const cap = dropLimit();
  const meter = (used) => cap ? `<div class="rv-meter"><i style="width:${Math.min(100, used / cap * 100).toFixed(1)}%"></i></div>` : "";
  const padRule = `<p class="rv-rule">Only what stands on the pad at extract comes home. What you build and leave becomes a holding.</p>`;
  if (!reserveLoaded() || !s.units.length) {
    const why = reserveLoaded()
      ? "Nothing in reserve yet. What you build, raise or capture and get onto the pad comes home and waits here."
      : "The reserve did not load. Restart PLAY.bat to reload the hub.";
    host.innerHTML = `<div class="drop-squad-kicker">The reserve${cap ? ` · drop limit <b>${metal(cap)}</b>` : ""}</div>` +
      meter(0) + limitRule(s) + `<p class="hint">${why}</p>` + padRule;
    return;
  }
  const bring = reserveBring();
  const used = bringValue(bring);
  const room = (cap ?? Infinity) - used;
  // Builders (playtest 2026-11-13: "most of my build units [are gone] ... I didn't really check
  // carefully"). Say plainly when the reserve has constructors and none are boarding.
  const buildersHere = s.units.filter(u => u.builder).reduce((a, u) => a + u.count, 0);
  const buildersBoarding = s.units.filter(u => u.builder).reduce((a, u) => a + (bring[u.unitDef] || 0), 0);
  const builderNote = !buildersHere ? "" : buildersBoarding
    ? `<p class="rv-builders ok">Builders boarding: <b>${buildersBoarding}</b> of ${buildersHere}.</p>`
    : `<p class="rv-builders warn" role="alert">No builders boarding. ${buildersHere} wait in the reserve; ` +
      `without one you land with no one to build or repair. Add a builder (marked below) or press Suggested.</p>`;
  const rows = s.units.map(u => {
    const n = bring[u.unitDef] || 0;
    const canAdd = !locked && n < u.count && u.value <= room;
    const canDrop = !locked && n > 0;
    return `<li class="rv-row${n ? " on" : ""}${""}">` +
      `<span class="rv-name">${esc(u.name)}${u.builder ? ` <i class="rv-tag">builder</i>` : ""}</span>` +
      `<span class="rv-each">${metal(u.value)} each</span>` +
      `<span class="rv-step">` +
        `<button type="button" data-rv-minus="${esc(u.unitDef)}" aria-label="One fewer ${esc(u.name)}" ${canDrop ? "" : "disabled"}>−</button>` +
        `<b>${n}</b><small>of ${u.count}</small>` +
        `<button type="button" data-rv-plus="${esc(u.unitDef)}" aria-label="One more ${esc(u.name)}" ${canAdd ? "" : "disabled"}>+</button>` +
      `</span></li>`;
  }).join("");
  host.innerHTML =
    `<div class="drop-squad-kicker">The reserve · dropping <b>${metal(used)}</b>${cap ? ` of ${metal(cap)}` : ""}` +
    (locked ? "" : ` <button type="button" class="btn-ghost rv-suggest" data-rv-suggest="1">Suggested</button>`) + `</div>` +
    meter(used) + limitRule(s) +
    builderNote + `<ul class="rv-rows">${rows}</ul>` + padRule;
}

export function installReserve() {
  const host = $("drop-reserve");
  if (!host) return;
  host.addEventListener("click", ev => {
    const b = ev.target.closest("button");
    if (!b || b.disabled) return;
    const bring = reserveBring();
    if (b.dataset.rvSuggest) resetReserveBring();
    else if (b.dataset.rvPlus) setCount(b.dataset.rvPlus, (bring[b.dataset.rvPlus] || 0) + 1);
    else if (b.dataset.rvMinus) setCount(b.dataset.rvMinus, (bring[b.dataset.rvMinus] || 0) - 1);
    renderReserve(false);
  });
}
