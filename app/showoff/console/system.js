// System drawer: READY TO DROP, the feedback bundle, campaign controls (save / load /
// reset / refresh), the theaters list and the ρ diagnostics. Plus the how-to coach.
import { state, availableMaps, deployChoicesForMap, companySealed } from "./state.js";
import { api } from "./api.js";
import { $, esc, pretty, toast, logLine } from "./render.js";
import { beliefCountsForMap, focusMapAndRepaint } from "./board.js";
import { renderCompany, syncCrewFromHub, showCompanyIntro, hideCompanyIntro, crewSeatCap } from "./company.js";
import { pullHubState } from "./homecoming.js";

/* ---- READY TO DROP: one honest checklist from /api/health, polled every 5 s while open ---- */
const FIXES = {
  python: "Install Python 3.10+ from python.org",
  numpy: "Run SETUP.bat again (numpy is missing)",
  scipy: "Run SETUP.bat again (scipy is missing)",
  umwelt: "Belief engine not found — the map will show no belief; see INSTALL.md",
  bar: "Install Beyond All Reason and launch it once",
  engine: "Launch Beyond All Reason once so it installs an engine",
  mod: "Press Drop once — the kernel installs the campaign into BAR",
  map: "The next map downloads on Drop (keep the window open)",
  kernel: "Start PLAY.bat and keep its window open",
};
function readyRows(h) {
  if (!h) return [{ ok: false, label: "Campaign kernel", fix: FIXES.kernel }];
  const rows = [
    { ok: !!h.pythonOk, label: "Python " + (h.python || "?"), fix: FIXES.python },
    { ok: !!h.numpy, label: "numpy", fix: FIXES.numpy },
    { ok: !!h.scipy, label: "scipy", fix: FIXES.scipy },
    { ok: !!h.umwelt, label: "Belief engine", fix: FIXES.umwelt },
    { ok: !!h.barDataRoot, label: "Beyond All Reason found", fix: FIXES.bar },
    { ok: !!h.engine, label: "BAR engine", fix: FIXES.engine },
    { ok: !!h.modInstalled, label: "Campaign installed in BAR", fix: FIXES.mod },
  ];
  if (h.nextMap) rows.push({ ok: h.mapCached === true, label: "Map for the next drop · " + pretty(h.nextMap), fix: FIXES.map, soft: h.mapCached == null });
  rows.push({ ok: h.stateMission != null, label: h.stateMission != null ? ("Campaign save · mission " + h.stateMission) : "Campaign save", fix: "Press Reset to start a campaign" });
  return rows;
}
function paintReady(h) {
  const list = $("cc-ready-list");
  if (!list) return;
  list.innerHTML = readyRows(h).map(r => `<li class="cc-ready-row ${r.ok ? "ok" : (r.soft ? "soft" : "bad")}"><span class="cc-dot" aria-hidden="true"></span><span>${esc(r.label)}${r.ok ? "" : `<small>${esc(r.fix)}</small>`}</span></li>`).join("");
  const prog = $("cc-ready-progress");
  const p = h && h.provision;
  if (prog) {
    const dl = p && p.state === "downloading";
    prog.hidden = !dl;
    if (dl) {
      const pct = Math.max(0, Math.min(100, Number(p.percent) || 0));
      const mb = x => (Number(x || 0) / 1048576).toFixed(0);
      prog.textContent = `Downloading ${p.map || "map"} · ${pct}% (${mb(p.bytes)}/${mb(p.total)} MB)`;
    }
  }
}
let readyTimer = null;
async function pollReady() {
  const drawer = $("cc-system");
  if (!drawer || !drawer.open) return;
  try { const r = await api.health(); paintReady(r.ok ? r.data : null); }
  catch (_) { paintReady(null); }
}
async function paintBuild() {
  const el = $("cc-build");
  if (!el) return;
  try {
    const r = await api.status();
    const d = r.ok ? r.data : null;
    el.textContent = d && d.kernelVersion ? "Build " + d.kernelVersion + (d.buildCommit ? " · " + d.buildCommit : "") : "";
  } catch (_) { el.textContent = ""; }
}
export function installSystemDrawer() {
  const drawer = $("cc-system");
  drawer.addEventListener("toggle", () => {
    if (drawer.open) { paintBuild(); pollReady(); readyTimer = setInterval(pollReady, 5000); }
    else if (readyTimer) { clearInterval(readyTimer); readyTimer = null; }
  });
  $("cc-feedback-export").onclick = exportFeedbackBundle;
  $("btn-sync-hub").onclick = refreshHub;
  $("btn-save-campaign").onclick = saveCampaign;
  $("btn-load-campaign").onclick = loadCampaign;
  $("btn-reset-campaign").onclick = resetCampaign;
}

async function exportFeedbackBundle() {
  const btn = $("cc-feedback-export");
  const out = $("cc-feedback-result");
  btn.disabled = true;
  out.hidden = false;
  out.textContent = "Packing…";
  try {
    const { data: j } = await api.feedbackBundle($("cc-feedback-notes").value || "");
    if (!j.ok) throw new Error(j.error || "bundle failed");
    out.textContent = "Saved: " + j.path + (j.skipped && j.skipped.length ? " · left out: " + j.skipped.join(", ") : "");
    toast("Feedback bundle saved — " + j.path, "ok");
  } catch (err) {
    out.textContent = "Could not export: " + err.message;
    toast("Feedback bundle: " + err.message, "err");
  } finally {
    btn.disabled = false;
  }
}

/* ---- campaign controls ------------------------------------------------------------- */
async function refreshHub() {
  if (!state.hostLive) return toast("Start PLAY.bat and keep its window open for a live map", "err");
  try {
    await api.rebuildHub();
    await pullHubState();
    toast("Map refreshed", "ok");
  } catch (e) {
    toast("Refresh failed: " + e.message, "err");
  }
}
function seatsText() {
  const n = crewSeatCap();
  return "pick who goes: yourself and " + (n - 1) + " other" + (n - 1 === 1 ? "" : "s");
}
function forgetLocalPicks() {
  state.crewBand = [];
  state.crewYou = null;
  state.sortieSynced = false;
  state.knownCompanyIds = null;
  state.selectedZoneId = null;
}
/* ---- campaign panels: Save / Load / Reset open one inline panel under the buttons ---- */
let panelKind = null;
let panelBusy = false;
function mk(tag, props, ...kids) {
  const e = document.createElement(tag);
  Object.assign(e, props || {});
  for (const k of kids) e.append(k);
  return e;
}
function closePanel() {
  panelKind = null;
  const panel = $("cc-sys-panel");
  panel.replaceChildren();
  panel.hidden = true;
}
// Build the panel for one action. `go()` runs the request; the panel shows the busy state and any refusal.
function openPanel(kind, title, intro, fields, actionLabel, busyLabel, go, enabled) {
  panelKind = kind;
  const panel = $("cc-sys-panel");
  const msg = mk("p", { className: "cc-sys-msg", hidden: true });
  msg.setAttribute("role", "alert");
  const act = mk("button", { type: "button", className: "cc-sys-go", textContent: actionLabel });
  act.setAttribute("aria-busy", "false");
  const cancel = mk("button", { type: "button", className: "cc-sys-cancel", textContent: "Cancel", onclick: () => { if (!panelBusy) closePanel(); } });
  const sync = () => { act.disabled = panelBusy || (enabled ? !enabled() : false); };
  const run = async () => {
    if (panelBusy || act.disabled) return;
    panelBusy = true;
    msg.hidden = true;
    act.textContent = busyLabel;
    act.setAttribute("aria-busy", "true");
    sync();
    let refusal = "";
    try { refusal = (await go()) || ""; }
    catch (e) { refusal = e.message || "Request failed"; }
    panelBusy = false;
    if (refusal) {
      toast(refusal, "err");
      if (panelKind !== kind) return;
      msg.textContent = refusal;
      msg.hidden = false;
      act.textContent = actionLabel;
      act.setAttribute("aria-busy", "false");
      sync();
    } else if (panelKind === kind) closePanel();
  };
  act.onclick = run;
  panel.replaceChildren(mk("h3", { textContent: title }), mk("p", { className: "cc-sys-note", textContent: intro }),
    ...fields(sync, run), msg, mk("div", { className: "cc-sys-row" }, act, cancel));
  panel.hidden = false;
  sync();
}
function needLive(text) {
  if (state.hostLive) return false;
  toast(text, "err");
  return true;
}
const refusalOf = (ok, j, fallback) => (!ok || (j && j.ok === false)) ? ((j && (j.error || (j.reset && j.reset.error))) || fallback) : "";

function resetCampaign() {
  if (needLive("Open the wire first — or run RESET.bat from the workspace")) return;
  let typed = "";
  openPanel("reset", "Reset the campaign",
    "A backup of the current campaign is kept first. Then the campaign starts over at mission 1 with an empty bag, and you form the company again.",
    (sync, run) => {
      const input = mk("input", { type: "text", className: "cc-sys-input", placeholder: "Type YES", autocomplete: "off", value: "",
        oninput: () => { typed = input.value; sync(); },
        onkeydown: (ev) => { if (ev.key === "Enter") run(); } });
      input.setAttribute("aria-label", "Type YES to reset");
      return [input];
    },
    "Reset campaign", "Resetting…",
    async () => {
      const { ok, data: j } = await api.resetCampaign();
      const bad = refusalOf(ok, j, "Reset failed");
      if (bad) return bad;
      forgetLocalPicks();
      await pullHubState();
      syncCrewFromHub();
      renderCompany();
      showCompanyIntro();
      const mn = (j && j.missionNumber) || (state.hub && state.hub.missionNumber) || 1;
      logLine("Campaign reset — mission " + mn + ". Form the company — " + seatsText() + " — before Drop.");
      toast("Campaign reset — pick who goes to continue.", "ok");
      return "";
    },
    () => typed.trim().toUpperCase() === "YES");
}
function saveCampaign() {
  if (needLive("Start PLAY.bat and keep its window open")) return;
  const mn = (state.hub && state.hub.missionNumber) || 1;
  let name = "mission_" + mn;
  openPanel("save", "Save the campaign",
    "Saves to a named slot. Letters, numbers, dash, underscore. Leave it blank for a timestamped slot.",
    (sync, run) => {
      const input = mk("input", { type: "text", className: "cc-sys-input", value: name, autocomplete: "off",
        oninput: () => { name = input.value; sync(); },
        onkeydown: (ev) => { if (ev.key === "Enter") run(); } });
      input.setAttribute("aria-label", "Slot name");
      return [input];
    },
    "Save", "Saving…",
    async () => {
      const { ok, data: j } = await api.saveCampaign(String(name || "").trim());
      const bad = refusalOf(ok, j, "Save failed");
      if (bad) return bad;
      const slot = (j && j.slot) || String(name || "").trim() || "?";
      logLine("Saved campaign → slot " + slot + " (mission " + ((j.meta && j.meta.missionNumber) || mn) + ")");
      toast("Saved as “" + slot + "”", "ok");
      return "";
    });
}
async function loadCampaign() {
  if (needLive("Start PLAY.bat and keep its window open")) return;
  let saves = [];
  try {
    const { ok, data: j } = await api.saves();
    const bad = refusalOf(ok, j, "Could not list saves");
    if (bad) throw new Error(bad);
    saves = j.saves || [];
  } catch (e) {
    return toast(e.message || "Could not list saves", "err");
  }
  if (!saves.length) return toast("No saves yet — hit Save first", "err");
  let slot = saves[0].id;
  openPanel("load", "Load a save",
    "Pick a slot. The current campaign is backed up first, then replaced by the slot.",
    (sync) => {
      const rows = saves.map(s => {
        const when = s.savedAt ? String(s.savedAt).replace("T", " ").replace("Z", "") : "?";
        const radio = mk("input", { type: "radio", name: "cc-sys-slot", value: s.id, checked: s.id === slot,
          onchange: () => { slot = s.id; sync(); } });
        const label = mk("label", { className: "cc-sys-slot" }, radio,
          mk("span", { textContent: (s.label || s.id) + " · mission " + (s.missionNumber ?? "?") + " · " + when }));
        label.dataset.slot = s.id;
        label.onclick = () => { slot = s.id; radio.checked = true; sync(); };
        return label;
      });
      return [mk("div", { className: "cc-sys-slots" }, ...rows)];
    },
    "Load", "Loading…",
    async () => {
      const { ok, data: j } = await api.loadCampaign(slot);
      const bad = refusalOf(ok, j, "Load failed");
      if (bad) return bad;
      forgetLocalPicks();
      await pullHubState();
      syncCrewFromHub();
      renderCompany();
      if (!companySealed()) showCompanyIntro(); else hideCompanyIntro();
      const mn = (j && j.missionNumber) || (state.hub && state.hub.missionNumber) || "?";
      logLine("Loaded save “" + slot + "” → mission " + mn);
      toast(companySealed() ? ("Loaded “" + slot + "” — company intact.") : ("Loaded “" + slot + "” — form the company before Drop."), "ok");
      return "";
    },
    () => !!slot);
}

/* ---- coach -------------------------------------------------------------------- */
export function showCoach(force) {
  try { if (!force && localStorage.getItem("va_coach_seen_v2") === "1") return; } catch (_) { /* private mode */ }
  $("coach").classList.add("show");
}
export function hideCoach(remember) {
  $("coach").classList.remove("show");
  if (remember) { try { localStorage.setItem("va_coach_seen_v2", "1"); } catch (_) { /* */ } }
}

/* ---- theaters (belief counts per map) ------------------------------------------------ */
export function renderRegions() {
  const focus = state.focusMap || (state.hub.node && state.hub.node.regionHint);
  const openIds = new Set(availableMaps());
  const el = $("regions");
  el.innerHTML = (state.hub.regions || []).map(r => {
    // Journey maps always open; builder selectable:false locks the rest.
    const locked = !openIds.has(r.mapId) && r.selectable === false;
    const cls = ["panel-card", "region", r.mapId === focus ? "focus" : "", locked ? "locked" : ""].filter(Boolean).join(" ");
    const n = deployChoicesForMap(r.mapId).length;
    const bc = beliefCountsForMap(r.mapId);
    return `<div class="${cls}" data-map="${esc(r.mapId)}" data-locked="${locked ? "1" : "0"}">
        <div class="name">${esc(r.displayName || r.mapId)}</div>
        <div class="meta">${esc(r.descriptor || r.family)}${n ? ` · ${n} sortie${n === 1 ? "" : "s"}` : ""}</div>
        <div class="row belief-counts" title="What the company believes about this ground: looked at recently / looked at once / nobody has looked">
          <span class="bc-known">● ${bc.current} known</span>
          <span class="bc-stale">◐ ${bc.stale} stale</span>
          <span class="bc-dark">? ${bc.dark} dark</span>
          ${locked ? `<span class="ctrl">locked</span>` : ""}
        </div>
      </div>`;
  }).join("");
  el.querySelectorAll(".region").forEach(card => {
    card.onclick = () => {
      if (card.dataset.locked === "1") return toast("That theater is not open yet — finish nearer objectives", "err");
      focusMapAndRepaint(card.dataset.map, "Focus theater");
    };
  });
}

/* ---- ρ diagnostics (war-map density matrix) --------------------------------------------- */
// Heat from dark green to gold, as a mix of the tokens.
