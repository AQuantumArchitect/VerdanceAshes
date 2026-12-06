// The company: formation (intro picker + seal), who drops vs who stays, the recruit
// tease, standing, and the broker (shelves + bag).
import { state, CREW, list, companySurface, companySealed, commerce, metalKOf, prettyMapShort, repLabel, zoneLabelAny } from "./state.js";
import { api } from "./api.js";
import { $, esc, toast, logLine, downloadJson, renderHeroCard, crewPack, crewHeroName, aceById, heroNameAny } from "./render.js";
import { wildRecruitAtZone, predictedFieldRecruits, renderBoard } from "./board.js";
import { updateDeployGate, noteRosterChanged, dropRosterSealed, refreshTheaterForFocus } from "./operations.js";
import { renderBadges, renderHeadline } from "./shell.js";
import { showCoach } from "./system.js";
import { pullHubState } from "./homecoming.js";

/* ---- wallet + catalogue ---------------------------------------------------------- */
export function crewSeatCap() {
  const c = companySurface();
  return Number(c.seatCap) || Number(CREW.seatCap) || 3;
}
export function crewWallet() {
  // Prefer the live commerce bag (post-sortie SoT); formationWallet* mirrors it on hub
  // rebuild; never let a falsy 0 fall through to startWalletTnb.
  const bag = (state.hub && state.hub.commerce) || {};
  if (bag.tenebrium != null && bag.tenebrium !== "") return Number(bag.tenebrium) || 0;
  const c = companySurface();
  if (c.formationWalletTnb != null && c.formationWalletTnb !== "") return Number(c.formationWalletTnb) || 0;
  return Number(CREW.startWalletTnb) || 3;
}
export function crewMetalK() {
  const bag = (state.hub && state.hub.commerce) || {};
  if (bag.metalK != null && bag.metalK !== "") return Number(bag.metalK) || 0;
  const c = companySurface();
  if (c.formationWalletKm != null && c.formationWalletKm !== "") return Number(c.formationWalletKm) || 0;
  return Number(CREW.startWalletKm) || 0;
}
export function crewHireCost(id) {
  const h = (CREW.heroes || {})[id];
  return h ? Number(h.hireTnb) || 0 : 99;
}
function crewHireKm(id) {
  const h = (CREW.heroes || {})[id];
  return h ? Number(h.hireKm) || 0 : 0;
}
function crewSpent() { return state.crewBand.reduce((n, id) => n + crewHireCost(id), 0); }
export function crewCoreIds() {
  const c = companySurface();
  if (Array.isArray(c.core) && c.core.length) return c.core.map(x => (typeof x === "string" ? x : x.id)).filter(Boolean);
  return Array.isArray(CREW.core) ? CREW.core.slice() : ["vane", "ketha"];
}
export function crewBandOrder() {
  const c = companySurface();
  let ids;
  if (Array.isArray(c.unlockedIds) && c.unlockedIds.length) ids = c.unlockedIds.slice();
  else if (Array.isArray(c.pool) && c.pool.length) ids = c.pool.map(p => p.id);
  else ids = Object.keys(CREW.heroes || {}).filter(id => CREW.heroes[id] && CREW.heroes[id].role === "band");
  return sortHeroGridIds(ids);
}
function heroIsEco(id) {
  const h = crewPack(id);
  const tags = h.tags || [];
  const fe = String(h.fieldEffect || "");
  if (fe === "energy" || fe === "build") return true;
  if (tags.includes("eco_lab") || tags.includes("pad_heart") || tags.includes("field_office") || tags.includes("combat_engineer")) return true;
  return id === "hearth" || id === "solarium" || id === "consul" || id === "twitch";
}
function sortHeroGridIds(ids) {
  // Eco cluster first, then startXp (premium/green first), then pack cost.
  const catalogRank = Object.fromEntries((Array.isArray(CREW.bandOrder) ? CREW.bandOrder : []).map((id, i) => [id, i]));
  return (ids || []).slice().sort((a, b) => {
    const ae = heroIsEco(a) ? 0 : 1, be = heroIsEco(b) ? 0 : 1;
    if (ae !== be) return ae - be;
    const ha = crewPack(a), hb = crewPack(b);
    const ax = Number(ha.startXp), bx = Number(hb.startXp);
    const axn = Number.isFinite(ax) ? ax : 0.5, bxn = Number.isFinite(bx) ? bx : 0.5;
    if (axn !== bxn) return axn - bxn;
    const ac = Number(ha.packCombined) || 0, bc = Number(hb.packCombined) || 0;
    if (ac !== bc) return ac - bc;
    const ar = catalogRank[a], br = catalogRank[b];
    if (ar != null && br != null && ar !== br) return ar - br;
    return String(a).localeCompare(String(b));
  });
}
export function companyOwnedBand() {
  const c = companySurface();
  // + heroes rented from the Cortex mercenary store for this drop (verdance.company.rentals)
  return list(c.band).concat(list(c.joinedLater), list(c.rented));
}
export function rentedIds() { return list(companySurface().rented); }

/* ---- where people are --------------------------------------------------------------- */
function heroAwayRec(id) {
  const camp = (state.hub && state.hub.camp) || {};
  const people = Array.isArray(camp.people) ? camp.people : [];
  return people.find(p => p && (p.heroId === id || p.hid === id)) || null;
}
export function heroAway(id) {
  const ace = aceById(id);
  const rec = heroAwayRec(id);
  const where = String((rec && rec.where) || (ace && ace.where) || "camp").toLowerCase();
  return where === "posted" || where === "transit" || where === "field";
}
export function heroWhereLabel(id) {
  // "posted · Northwest Bastion" / "in the field · Central Gate" / "on the road"
  const ace = aceById(id);
  const rec = heroAwayRec(id);
  const where = String((rec && rec.where) || (ace && ace.where) || "camp").toLowerCase();
  const place = rec && (rec.label || rec.zoneId);
  const word = ({ posted: "posted", transit: "on the road", field: "in the field" })[where] || where;
  return place ? `${word} · ${place}` : word;
}
export function heroIsDeployable(id) {
  // Dead / lost stay on the company roll but do not drop; people posted, on the road or
  // left in the field are not at camp and cannot board until they come home.
  const ace = aceById(id);
  const st = String((ace && ace.status) || "active").toLowerCase();
  if (st === "dead" || st === "lost") return false;
  if (ace && ace.deployable === false) return false;
  return !heroAway(id);
}
// Each player's hero always boards, like core: [{heroId, tag}] where tag names the player.
export function playerHeroLocks() {
  const rows = Array.isArray(companySurface().players) ? companySurface().players : [];
  const core = new Set(crewCoreIds());
  return rows.filter(p => p && p.heroId && !core.has(p.heroId))
    .map(p => ({ heroId: String(p.heroId), who: p.player === 0 ? "you" : `player ${Number(p.player) + 1}` }));
}
export function playerHeroIds() { return playerHeroLocks().map(p => p.heroId).filter(heroIsDeployable); }
// One plain line per player whose hero cannot board (away, fallen, lost); the server words it.
export function playerHeroNotes() {
  const rows = companySurface().playerNotes;
  return Array.isArray(rows) ? rows.map(n => String((n && n.note) || "")).filter(Boolean) : [];
}
export function livingCoreIds() { return crewCoreIds().filter(heroIsDeployable); }
export function droppingPackIds() {
  // Packs on this Drop. Before the first hub sync, assume the whole company so a fast
  // click cannot ship core-only by accident.
  const core = new Set(crewCoreIds());
  const mine = playerHeroIds().filter(id => !core.has(id));
  const rest = (companySealed() && !state.sortieSynced) ? companyOwnedBand() : state.crewBand;
  return [...new Set(mine.concat(rest.filter(id => !core.has(id) && heroIsDeployable(id))))];
}
export function sealedDeployAces() { return livingCoreIds().concat(droppingPackIds()); }
export function companyMemberIds() {
  return [...new Set([...crewCoreIds(), ...(companySealed() ? companyOwnedBand() : state.crewBand)])];
}
// People of ours not at camp, with where they are: for the operations rail.
export function fieldPeople() {
  const camp = (state.hub && state.hub.camp) || {};
  return (Array.isArray(camp.people) ? camp.people : [])
    .filter(p => p && ["posted", "transit", "field"].includes(String(p.where || "").toLowerCase()))
    .map(p => {
      // Someone on the pathway (a road door) is found by a drop on either field it joins.
      const mapId = (state.plan && state.plan.mapId) || state.focusMap;
      const joins = Array.isArray(p.joinsDropsOn) ? p.joinsDropsOn : [];
      return { heroId: p.heroId, name: p.name || heroNameAny(p.heroId), where: p.where, label: p.label || zoneLabelAny(p.zoneId, p.mapId), wounded: !!p.wounded,
        joinsThisDrop: !!mapId && joins.includes(mapId), joinsDropsOn: joins };
    });
}

export function syncCrewFromHub() {
  const c = companySurface();
  if (!c.sealed) return;
  const ownedList = companyOwnedBand().filter(heroIsDeployable);
  const owned = new Set(ownedList);
  // Server Drop stamps company.deployBand (formation band + joinedLater). Prefer that on
  // first paint so The Company matches what BAR actually receives.
  const serverBand = list(c.deployBand).filter(id => owned.has(id) && heroIsDeployable(id));
  if (!state.knownCompanyIds) state.knownCompanyIds = new Set();
  if (!state.sortieSynced) {
    state.crewBand = (serverBand.length ? serverBand : ownedList).slice();
    state.knownCompanyIds = new Set(ownedList);
    state.sortieSynced = true;
    return;
  }
  // Keep local Dropping↔Base picks for people already sorted; absorb brand-new members
  // (field rescues) into Dropping so the Drop ships them.
  state.crewBand = state.crewBand.filter(id => owned.has(id) && heroIsDeployable(id));
  for (const id of ownedList) {
    if (!state.knownCompanyIds.has(id)) {
      if (!state.crewBand.includes(id)) state.crewBand.push(id);
      state.knownCompanyIds.add(id);
    }
  }
  for (const id of [...state.knownCompanyIds]) if (!owned.has(id)) state.knownCompanyIds.delete(id);
}

/* ---- picking ------------------------------------------------------------------------- */
export function toggleCrew(id) {
  if (dropRosterSealed()) return toast("This company is locked for the drop. Close Recoil to change who ships.", "warn");
  if (crewCoreIds().includes(id)) {
    if (!heroIsDeployable(id)) return toast(`${crewHeroName(id)} is fallen — they are not dropping`, "warn");
    return toast(
      `${crewHeroName(id)} is core — always drops, and does not use a pack seat. ` +
      (companySealed() ? "You can bring every other living pack, or click one to leave it at base." : `Pick exactly ${crewSeatCap()} other packs.`),
      "ok"
    );
  }
  const owned = new Set(companyOwnedBand());
  const i = state.crewBand.indexOf(id);
  if (companySealed()) {
    // Post-seal: move between Dropping ↔ At base (company members only).
    if (!owned.has(id)) return toast("Still locked — find them in the field", "err");
    if (!heroIsDeployable(id)) {
      if (i >= 0) state.crewBand.splice(i, 1);
      if (state.plan) state.plan.deployAces = sealedDeployAces();
      renderCompany();
      renderBoard();
      if (heroAway(id)) return toast(`${crewHeroName(id)} is ${heroWhereLabel(id)} — not at camp, so not boarding`, "warn");
      return toast(`${crewHeroName(id)} is fallen — that's why they're not here`, "warn");
    }
    if (i >= 0) {
      state.crewBand.splice(i, 1);
      toast(`${crewHeroName(id)} stays at base`, "ok");
    } else {
      state.crewBand.push(id);
      toast(`${crewHeroName(id)} joins the sortie`, "ok");
    }
    if (state.plan) state.plan.deployAces = sealedDeployAces();
    renderCompany();
    renderBoard();
    noteRosterChanged();
    return;
  }
  // Preamble formation: the first pick is you (state.crewYou; must walk), then companions.
  if (state.crewYou === id) state.crewYou = null;
  else if (i >= 0) state.crewBand.splice(i, 1);
  else if (state.crewBand.length + (state.crewYou ? 1 : 0) >= crewSeatCap()) return toast(`Pick exactly ${crewSeatCap()}: yourself and ${crewSeatCap() - 1} others`, "err");
  else if (formationSpent() + crewHireCost(id) > crewWallet()) return toast("Not enough formation Tnb for that build-power seat", "err");
  else if (!state.crewYou && heroCanLead(id)) state.crewYou = id;
  else if (state.crewBand.length >= crewSeatCap() - 1) return toast(`${crewHeroName(id)} cannot lead; pick who you are first`, "err");
  else state.crewBand.push(id);
  renderCompany();
  renderCompanyIntro();
}

/* The first pick is you: the hero the player is. Buildings cannot lead. */
export function heroCanLead(id) { return crewPack(id).canLead !== false; }
function formationPicks() { return (state.crewYou ? [state.crewYou] : []).concat(state.crewBand); }
function formationSpent() { return formationPicks().reduce((n, id) => n + crewHireCost(id), 0); }

export function recommendCompany() {
  if (companySealed()) return;
  // You are Pavise; Solarium and Halbard come with you (Halbard's heat ray runs on Solarium's energy bank). The real choice it sets up:
  // swap Halbard for Vane (stronger, worse against the early beamer fights).
  const pool = new Set(crewBandOrder());
  const pick = ["pavise", "solarium", "halbard"].filter(id => pool.has(id) && !["dead", "lost"].includes(String(aceById(id)?.status || "active")));
  if (pick.length !== crewSeatCap() || pick.reduce((n, id) => n + crewHireCost(id), 0) > crewWallet()) {
    return toast("The recommended company is not available. Choose individually.", "warn");
  }
  state.crewYou = pick[0];
  state.crewBand = pick.slice(1);
  renderCompany();
  renderCompanyIntro();
  toast("You are Pavise, with Solarium and Halbard: her heat ray runs on the energy bank Solarium fills. Swap Halbard for Vane if you want more punch.", "ok");
}

/* ---- company intro (first run) ------------------------------------------------------- */
export function showCompanyIntro() {
  const el = $("company-intro");
  if (!el) return;
  el.classList.add("show");
  try { renderCompanyIntro(); }
  catch (err) {
    console.error("company intro render failed", err);
    toast("Company picker hit a snag — try Refresh", "err");
  }
}
export function hideCompanyIntro() {
  const el = $("company-intro");
  if (el) el.classList.remove("show");
}
export function syncCompanyIntroGate() {
  if (companySealed()) { hideCompanyIntro(); return false; }
  showCompanyIntro();
  return true;
}
function renderCompanyIntro() {
  const grid = $("company-intro-grid");
  const slotsEl = $("company-intro-slots");
  const metaEl = $("company-intro-meta");
  const countEl = $("company-intro-count");
  const sealBtn = $("btn-seal-company-intro");
  if (!grid) return;
  if (companySealed()) { hideCompanyIntro(); return; }
  const cap = crewSeatCap();
  const coreIds = crewCoreIds();
  const picks = formationPicks();
  const pool = crewBandOrder().filter(id => !coreIds.includes(id));
  if (metaEl) {
    const spent = formationSpent(), wallet = crewWallet();
    const anyCost = pool.some(id => crewHireCost(id) > 0);
    metaEl.innerHTML =
      `<span class="chip">${picks.length} of ${cap} chosen</span>` +
      (anyCost ? `<span class="chip">${spent > 0 ? `${wallet - spent} of ${wallet} Tnb left` : `${wallet} Tnb`}: fighters are free, builders cost Tenebrium</span>` : "");
  }
  // Slots: you (void-touched, top), then the companions.
  if (slotsEl) {
    const youCard = state.crewYou
      ? renderHeroCard({ id: state.crewYou, classes: ["on", "toggleable"], panel: true, compact: true, hideCost: true, formation: true, dataCrew: state.crewYou, type: "button" })
      : `<div class="slot-empty">Choose who you are. Anyone who can walk.</div>`;
    const companions = [];
    for (let k = 0; k < cap - 1; k++) {
      const id = state.crewBand[k];
      companions.push(id
        ? renderHeroCard({ id, classes: ["on", "toggleable"], panel: true, compact: true, hideCost: true, formation: true, dataCrew: id, type: "button" })
        : `<div class="slot-empty">${state.crewYou ? "Pick someone below" : "Then two who come with you"}</div>`);
    }
    slotsEl.innerHTML =
      `<div class="slot-you"><div class="slot-label">You (void-touched)</div>${youCard}</div>` +
      `<div class="slot-companions"><div class="slot-label">Who comes with you</div><div class="slot-row">${companions.join("")}</div></div>`;
  }
  const full = picks.length >= cap;
  const needYou = !state.crewYou;
  grid.innerHTML = pool.filter(id => !picks.includes(id)).map(id => {
    const cost = crewHireCost(id), costKm = crewHireKm(id);
    const broke = formationSpent() + cost > crewWallet();
    // While "you" is open and only one seat is left, a building cannot take it.
    const noLead = needYou && !heroCanLead(id) && state.crewBand.length >= cap - 1;
    const locked = full || broke || noLead;
    return renderHeroCard({
      id,
      tag: heroCanLead(id) ? null : "can't be you",
      classes: [locked ? "locked" : "toggleable"].filter(Boolean),
      costTnb: cost, costKm, pickable: true, showFreeCost: false, panel: true, compact: true, formation: true,
      dataCrew: locked ? null : id, disabled: locked, type: "button",
    });
  }).join("");
  if (countEl) {
    countEl.innerHTML = picks.length === cap
      ? `Ready: you are <b>${crewHeroName(state.crewYou)}</b>, with ${state.crewBand.concat(coreIds).map(crewHeroName).join(", ")}`
      : (needYou ? "Click a card below to choose who you are" : `Pick <b>${cap - picks.length}</b> more`);
  }
  paintSealButton(sealBtn);
}

/* One painter for Confirm company: a re-render while the seal is in flight must not re-arm it. */
function paintSealButton(sealBtn) {
  if (!sealBtn) return;
  const cap = crewSeatCap(), n = formationPicks().length;
  sealBtn.disabled = state.sealBusy || n !== cap || !state.crewYou;
  sealBtn.textContent = state.sealBusy ? "Sealing company…" : (n === cap ? "Confirm company" : `Confirm (${n} of ${cap})`);
  sealBtn.setAttribute("aria-busy", String(state.sealBusy));
}

export async function sealCompany() {
  if (state.sealBusy) return; // silent: the button already says it is sealing
  if (companySealed()) return toast("Company already sealed", "ok");
  if (!state.crewYou || formationPicks().length !== crewSeatCap()) return toast("Choose who you are, then " + (crewSeatCap() - 1) + " others", "err");
  if (!state.hostLive) return toast("Start PLAY.bat and keep its window open to seal the company", "err");
  state.sealBusy = true;
  paintSealButton($("btn-seal-company-intro"));
  try {
    toast("Sealing company…");
    const { ok, data: j } = await api.sealCompany(formationPicks());
    if (!ok || j.ok === false) return toast((j && j.error) || "Seal failed", "err");
    if (j.hub) state.hub = j.hub;
    else await pullHubState();
    // Formation picks become the first sortie roster; the rest of the catalogue stays locked.
    state.sortieSynced = true;
    state.crewYou = null;
    syncCrewFromHub();
    hideCompanyIntro();
    renderCompany();
    renderHeadline();
    refreshTheaterForFocus();
    logLine("Company sealed — " + sealedDeployAces().map(crewHeroName).join(", "));
    toast("Company sealed — only your run roster is on the board.", "ok");
    showCoach(false); // after first seal, show the how-to coach once
  } catch (e) {
    toast("Seal failed: " + e.message, "err");
  } finally {
    state.sealBusy = false;
    paintSealButton($("btn-seal-company-intro"));
  }
}

/* ---- roster entries (drop confirm) -------------------------------------------------------- */
function companyStatusRank(entry) {
  return ({ deployed: 0, base: 1, away: 2, dead: 3, locked: 4 })[entry.tier || "locked"] ?? 9;
}
export function buildCompanyEntries() {
  const sealed = companySealed();
  const coreIds = crewCoreIds();
  const deployIds = new Set(sealedDeployAces());
  const ownedBand = companyOwnedBand();
  const laterIds = new Set(list(companySurface().joinedLater));
  const rentIds = new Set(list(companySurface().rented));
  const aces = (state.hub.aces || []).slice();
  const aceMap = Object.fromEntries(aces.map(a => [a.id, a]));
  const seen = new Set();
  const entries = [];
  function push(id, tier, extra) {
    if (!id || seen.has(id)) return;
    seen.add(id);
    const ace = aceMap[id] || null;
    const st = String((ace && ace.status) || (extra && extra.status) || "").toLowerCase();
    entries.push(Object.assign({
      id, tier: (st === "dead" || st === "lost") ? "dead" : tier, ace, pack: crewPack(id),
      name: (extra && extra.name) || (ace && ace.name) || crewHeroName(id),
    }, extra || {}));
  }
  if (!sealed) {
    coreIds.forEach(id => push(id, "deployed", { tag: "core", pickable: false }));
    state.crewBand.forEach(id => push(id, "deployed", { tag: "picked", pickable: true, on: true }));
  } else {
    // Sealed: only this-run company. Dropping ↔ At base. Never dump unlocks.
    deployIds.forEach(id => push(id, "deployed", { tag: coreIds.includes(id) ? "core · always" : (rentIds.has(id) ? "rented · this drop" : (laterIds.has(id) ? "field join" : null)), pickable: true, on: true }));
    ownedBand.forEach(id => {
      if (deployIds.has(id)) return;
      const st = String((aceMap[id] && aceMap[id].status) || "active").toLowerCase();
      if (st === "dead" || st === "lost") return push(id, "dead", { pickable: false });
      if (heroAway(id)) return push(id, "away", { tag: heroWhereLabel(id), pickable: false, on: false });
      push(id, "base", { tag: rentIds.has(id) ? "rented · this drop" : (laterIds.has(id) ? "field join" : "at base"), pickable: true, on: false });
    });
    coreIds.forEach(id => { if (!seen.has(id) && heroAway(id)) push(id, "away", { tag: "core · " + heroWhereLabel(id), pickable: false, on: false }); });
    aces.forEach(a => {
      if (!a || !a.id || seen.has(a.id)) return;
      const st = String(a.status || "").toLowerCase();
      if (st === "dead" || st === "lost") push(a.id, "dead", { pickable: false });
    });
  }
  entries.sort((a, b) => {
    const d = companyStatusRank(a) - companyStatusRank(b);
    if (d !== 0) return d;
    const ac = coreIds.includes(a.id) ? 0 : 1, bc = coreIds.includes(b.id) ? 0 : 1;
    if (ac !== bc) return ac - bc;
    return String(a.name || a.id).localeCompare(String(b.name || b.id));
  });
  return entries;
}

/* ---- the Company workspace ----------------------------------------------------------- */
/* Where you go decides who can be rescued. Always on the company panel: the heroes whose
   wrecks this drop will place (the marked zones seat first), and who waits on other maps. */
function renderCompanyRecruitSlot() {
  const wrap = $("company-recruit");
  const cardEl = $("company-recruit-card");
  const kicker = $("company-recruit-kicker");
  if (!wrap || !cardEl) return;
  const mapId = (state.plan && state.plan.mapId) || state.focusMap;
  const here = mapId ? predictedFieldRecruits(mapId, state.plan || { mapId, marks: {} }) : [];
  const wild = (companySurface().wild || []).filter(w => w && typeof w === "object");
  const elsewhere = {};
  for (const w of wild) if (w.mapId && w.mapId !== mapId) elsewhere[w.mapId] = (elsewhere[w.mapId] || 0) + 1;
  if (kicker) kicker.textContent = "Where you go decides who you can rescue";
  const rows = here.map(r => {
    const marked = (state.plan?.marks?.captureZoneIds || []).includes(r.zoneId) || state.plan?.marks?.deployZoneId === r.zoneId;
    // Tension with the party: they come in alive and against us (put them down, then raise them).
    const hostile = r.stance && r.stance.kind === "hostile";
    const how = hostile ? `<span class="bad">alive, against us</span> at` : "wreck at";
    const why = hostile && r.stance.reasons && r.stance.reasons.length ? ` <span class="muted">(${esc(r.stance.reasons.slice(0, 2).join("; "))})</span>` : "";
    return `<li><b>${esc(r.name || crewHeroName(r.id))}</b> · ${how} ${esc(zoneLabelAny(r.zoneId, mapId) || r.zoneId || "somewhere here")}${why}` +
      `${marked ? ` <span class="good">on your route</span>` : ""}</li>`;
  }).join("");
  const away = Object.entries(elsewhere).map(([m, n]) => `${esc(prettyMapShort(m))} (${n})`).join(", ");
  cardEl.innerHTML =
    (rows ? `<ul class="cr-list">${rows}</ul><p class="cr-note">Rez the wreck with Ketha and they join for this campaign; someone who comes in against us has to be put down first. Bring them home alive at the end and they become a starter.</p>`
          : `<p class="cr-note">Nobody waits on ${esc(prettyMapShort(mapId) || "this map")} this drop.</p>`) +
    (away ? `<p class="cr-note">Waiting elsewhere: ${away}.</p>` : "");
  wrap.hidden = !companySealed();
}
export function renderCompany() {
  const sealed = companySealed();
  const cap = crewSeatCap();
  const col = $("col-aces");
  const theater = $("theater");
  if (col) col.classList.toggle("company-preamble", !sealed);
  if (theater) theater.classList.toggle("company-locked", !sealed);
  // Intro modal owns formation; keep it in sync (or closed once sealed). Never silently
  // leave the picker hidden while the company is unsealed — the Drop loop looks broken.
  if (sealed) hideCompanyIntro();
  else { try { renderCompanyIntro(); } catch (err) { console.error(err); } }

  const walletEl = $("company-wallet");
  if (walletEl) {
    if (sealed) {
      const later = list(companySurface().joinedLater);
      const bag = `${crewWallet()} Tnb · ${(crewMetalK() * 1000).toLocaleString()} metal`;
      walletEl.textContent = later.length ? `${bag} · ${later.length} joined in the field` : bag;
    } else {
      const spentTnb = crewSpent(), wallet = crewWallet();
      walletEl.textContent = spentTnb > 0
        ? `${wallet - spentTnb} of ${wallet} Tnb left · ${state.crewBand.length} of ${cap} chosen`
        : `${state.crewBand.length} of ${cap} chosen`;
    }
  }
  renderCompanyRecruitSlot();
  renderCompanyPlayers();
  const rep = state.hub.reputation || {};
  if ($("rep")) {
    $("rep").innerHTML = Object.entries(rep).map(([k, v]) =>
      `<div class="panel-card"><div class="row"><span class="rep-name">${esc(repLabel(k))}</span><strong title="How they regard the company, 0 to 100">${esc(v)}</strong></div></div>`
    ).join("");
  }
  updateDeployGate();
}

/* ---- the players: one per hero (verdance.company.players) ---------------------------------
   Everyone playing commands the whole company; each person is one of its heroes. Player 1 is you. */
function renderCompanyPlayers() {
  const el = $("cc-company-players");
  if (!el) return;
  const c = companySurface();
  if (!companySealed()) { el.innerHTML = ""; return; }
  const players = Array.isArray(c.players) ? c.players : [];   // rows {player, heroId}, not ids
  const could = list(c.playerCandidates);
  const locked = dropRosterSealed();
  const rows = players.map(p => {
    const you = p.player === 0;
    const drop = !you && !locked ? ` <button type="button" class="btn-ghost cc-player-drop" data-hero="${esc(p.heroId)}">remove</button>` : "";
    return `<li><b>Player ${p.player + 1}</b> · ${esc(crewHeroName(p.heroId))}${you ? ` <span class="muted">(you)</span>` : ""}${drop}</li>`;
  }).join("");
  const add = could.length && !locked
    ? `<p class="cr-note">Add a player as: ${could.map(h => `<button type="button" class="btn-ghost cc-player-add" data-hero="${esc(h)}">${esc(crewHeroName(h))}</button>`).join(" ")}</p>` : "";
  const addr = (state.coopInfo && list(state.coopInfo.addresses)) || [];
  const how = players.length > 1
    ? `Co-op: everyone commands the whole company, and each player is one hero. This PC hosts. Once you pick the sortie, each friend runs JOIN.bat and types ` +
      (addr.length ? `<b>${addr.map(esc).join("</b> or <b>")}</b>` : "this PC's address") +
      ` (player ${players.slice(1).map(p => p.player + 1).join(", ")}). The drop waits until everyone is in. Their PC has to reach yours on port 8452: the same network, a VPN like Tailscale, or the port forwarded.`
    : "Playing alone. Give a friend one of the company's heroes and they play the sortie with you.";
  if (players.length > 1 && !state.coopInfo && state.hostLive) {
    state.coopInfo = {};
    api.coopInfo().then(r => { state.coopInfo = (r && r.data) || r || {}; renderCompanyPlayers(); }).catch(() => {});
  }
  const notes = playerHeroNotes().map(n => `<p class="cr-note">${esc(n)}</p>`).join("");
  el.innerHTML = `<h3>Players <span class="cc-hint">one per hero</span></h3><ul class="cr-list">${rows}</ul>${notes}${add}<p class="cr-note">${how}</p>`;
  const others = players.slice(1).map(p => p.heroId);
  const send = async (next) => {
    if (!state.hostLive) return toast("Start PLAY.bat and keep its window open to change the players", "err");
    const { ok, data: j } = await api.setPlayers(next);
    if (!ok || j.ok === false) return toast((j && j.error) || "Could not change the players", "err");
    if (j.company && state.hub) state.hub.company = j.company;
    else await pullHubState();
    renderCompanyPlayers();
    toast(next.length ? `${next.length + 1} players` : "Playing alone", "ok");
  };
  el.querySelectorAll(".cc-player-add").forEach(b => { b.onclick = () => send(others.concat([b.dataset.hero])); });
  el.querySelectorAll(".cc-player-drop").forEach(b => { b.onclick = () => send(others.filter(h => h !== b.dataset.hero)); });
}

/* ---- broker ------------------------------------------------------------------------- */
function shopShelfOf(item) {
  const raw = String(item.shelf || "").toLowerCase();
  if (raw) return raw;
  const tags = (item.tags || []).map(t => String(t).toLowerCase());
  if (tags.includes("armada")) return "armada";
  if (tags.includes("nullmercs") || tags.includes("null")) return "nullmercs";
  if (tags.includes("cortex")) return "cortex";
  if (item.kind === "hero_contract") return "nullmercs";
  return "cortex";
}
function shopShelfLabel(id) {
  return ({ mercs: "Mercenaries · one drop", heroes: "Heroes for hire · one drop", rights: "Build rights", specials: "Cortex specials",
    cortex: "Cortex", armada: "Armada · surplus", nullmercs: "Null Mercs", camp: "Camp" })[id] || id;
}
// The store's sections (owner call, 2026-10-27): what you hire for this drop first.
function storeSection(item) {
  const k = item.kind || "";
  if (k === "hero_rental") return "heroes";
  if (k === "constructor") return "rights";
  if (k === "commander_suit") return "specials";
  if (k === "purchase_package" || k === "loan_package") return "mercs";
  return shopShelfOf(item);
}
// The first drop: the Punch of Thugs is recommended (chaff in front of the heroes), two of them.
export function firstDrop() {
  return Number(state.hub.missionNumber || 1) <= 1;
}
function recommendation(item) {
  const rec = item.recommend || {};
  if (!rec.firstDrop || !firstDrop()) return null;
  const want = Number(rec.firstDrop) || 1, have = Number(item.ownedQty || 0);
  return { want, have, why: rec.why || "" };
}
export function storeWantsAttention() {
  return ((commerce().shop) || []).some(item => { const r = recommendation(item); return r && r.have < r.want; });
}
function storeLocked() {
  // Open while the field loads (the drop carries the shop); shut once the drop is locked or gone.
  const phase = state.warm && state.warm.phase;
  return phase === "dropping" || phase === "up" || !!(state.warm && state.warm.dropLocked);
}
// One line per listing (playtest, 2026-11-04): the first sentence; the rest is on hover.
function firstSentence(text) {
  const t = String(text || "").trim();
  const m = t.match(/^.*?[.!?](\s|$)/);
  return m ? m[0].trim() : t;
}
function renderShopListing(item) {
  const locked = !item.available || storeLocked();
  const owned = item.owned;
  const purchaseStack = item.kind === "purchase_package";
  const costs = [];
  if (item.tenebriumCost) costs.push(`${item.tenebriumCost} Tnb`);
  const mkCost = Number(item.metalCostK != null ? item.metalCostK : item.creditCost || 0);
  if (mkCost) costs.push(`${(mkCost * 1000).toLocaleString()} metal`);
  if (!costs.length) costs.push("—");
  const d = item.delivery || {};
  const etaLine = item.kind === "purchase_package" && (d.summary || d.etaText) ? `<div class="cost">${esc(d.summary || d.etaText)}</div>` : "";
  const rec = recommendation(item);
  const recLine = rec ? `<div class="rec">Recommended for your first drop: ${rec.want} (${rec.have} hired)${rec.why ? " · " + esc(rec.why) : ""}</div>` : "";
  const ownedLine = owned
    ? (purchaseStack ? `<div class="block good">Hired ×${esc(item.ownedQty || 1)} for this drop</div>`
      : item.kind === "hero_rental" ? `<div class="block good">Rented: in the party for this drop</div>` : `<div class="block good">Yours</div>`)
    : "";
  const showBuy = purchaseStack || !owned;
  const why = !item.available ? (item.blockedReason || "locked") : (storeLocked() ? "The field is loading: hire before you Launch" : "");
  const verb = item.kind === "hero_rental" ? "Rent" : item.kind === "commander_suit" ? "Buy" : (purchaseStack && owned ? "Hire another" : "Hire");
  return `<div class="listing ${owned ? "owned" : ""} ${locked ? "locked" : ""} ${rec && rec.have < rec.want ? "recommended" : ""}" data-id="${esc(item.id)}">
      <div class="title"><strong>${esc(item.label)}</strong><span class="cost">${esc(costs.join(" · "))}</span></div>
      ${recLine}
      <div class="blurb" title="${esc(item.blurb || "")}">${esc(firstSentence(item.blurb))}</div>
      ${etaLine}
      ${why ? `<div class="block">${esc(why)}</div>` : ""}
      ${ownedLine}
      ${showBuy ? `<button type="button" class="btn-buy" data-buy="${esc(item.id)}" ${locked ? "disabled" : ""}>${verb}</button>` : ""}
    </div>`;
}
export function renderShop() {
  const c = commerce();
  $("shop-balances").innerHTML = `
      <div class="bal cred">Metal to spend<strong>${(metalKOf(c) * 1000).toLocaleString()}</strong>from what you brought home</div>
      <div class="bal tnb">Tenebrium<strong>${c.tenebrium ?? 0}</strong>for builders and the suit</div>`;
  $("shop-note").textContent = storeLocked() ? "The drop is locked. What you hired is aboard; the store opens again for the next drop."
    : "Everything here is for this drop only. A rented hero joins the party; win the campaign with them in the company and they are yours.";
  const kit = c.deployKit || [];
  const inbound = c.inbound || c.pendingDeliveries || [];
  const kitHtml = kit.map(k => `<div class="kit-line"><b>${esc(k.label || k.listingId)}</b>${k.count ? " · ×" + esc(k.count) : ""}${k.loan ? " · loan" : ""}${k.factoryDef ? " · fabricator" : ""}</div>`).join("");
  const inboundHtml = inbound.map(k => {
    const d = k.delivery || {};
    return `<div class="kit-line"><b>On the way:</b> ${esc(k.label || k.listingId)}${k.count ? " · ×" + esc(k.count) : ""}${d.etaText ? " · " + esc(d.etaText) : ""}${d.sourceLabel ? " · from " + esc(d.sourceLabel) : ""}</div>`;
  }).join("");
  $("deploy-kit").innerHTML = (kitHtml || inboundHtml) ? `<div class="drop-squad-kicker">Hired for this drop</div>${kitHtml}${inboundHtml}` : "";
  const order = ["mercs", "heroes", "rights", "specials"];
  const groups = {};
  (c.shop || []).forEach(item => { const sec = storeSection(item); (groups[sec] || (groups[sec] = [])).push(item); });
  const ids = order.filter(id => groups[id] && groups[id].length).concat(Object.keys(groups).filter(id => !order.includes(id)));
  // what you can buy now comes first on each shelf (UI review 2026-11-09), in catalog order otherwise
  const byReach = (list) => list.map((item, i) => [item, i]).sort((a, b) => (b[0].available ? 1 : 0) - (a[0].available ? 1 : 0) || a[1] - b[1]).map(p => p[0]);
  $("shop-list").innerHTML = ids.map(sec => `<div class="shop-shelf">${esc(shopShelfLabel(sec))}</div>${byReach(groups[sec]).map(renderShopListing).join("")}`).join("")
    || `<div class="panel-card meta">The store is empty: re-export the campaign pack.</div>`;
  const tab = $("drop-tab-mercs");
  if (tab) {
    // keep the step's status line (operations.paintTabStatus writes it); only the badge is the store's
    const status = (tab.querySelector("span") || {}).textContent || "mercenaries and gear";
    tab.innerHTML = `<b>What comes</b><span>${esc(status)}</span>` + (storeWantsAttention() && !storeLocked() ? `<span class="badge">hire recommended</span>` : "");
  }
}
export function recomputeShopAvailability() {
  const c = commerce();
  const owned = c.owned || {};
  const upgrades = c.upgrades || {};
  // Whether a listing can be bought is the kernel's answer (verdance.campaign.commerce.listing_available,
  // shipped as item.available / item.blockedReason on the hub surface and again after every purchase).
  // The page only keeps its own bookkeeping: what is owned, and how many.
  (c.shop || []).forEach(item => {
    const kind = item.kind || "";
    item.owned = !!(owned[item.id] || upgrades[item.id] || (kind === "hero_rental" && rentedIds().includes(item.heroId)));
    item.ownedQty = Number((owned[item.id] || {}).qty || (owned[item.id] ? 1 : 0));
  });
  // rebuild deploy kit labels lightly
  const kit = [];
  for (const [lid, rec] of Object.entries(owned)) {
    if (!rec || typeof rec !== "object") continue;
    const listing = (c.shop || []).find(s => s.id === lid) || {};
    kit.push({ listingId: lid, kind: rec.kind || listing.kind, unitDef: rec.unitDef || listing.unitDef, count: rec.loanCount || rec.count || listing.count, loan: !!(rec.loan || listing.loan), label: listing.label || lid, factoryDef: rec.factoryDef, product: rec.product });
  }
  for (const uid of Object.keys(upgrades)) {
    const listing = (c.shop || []).find(s => s.id === uid) || {};
    kit.push({ listingId: uid, kind: "printer_upgrade", label: listing.label || uid });
  }
  c.deployKit = kit;
  state.hub.tenebrium = c.tenebrium;
  if (state.hub.factionBanks) {
    state.hub.factionBanks.nullmercs = c.tenebrium;
    state.hub.factionBanks.ashwalkers = c.tenebrium;
  }
}
export async function tryBuy(listingId) {
  if (state.buyBusy) return toast("Purchase already in flight…", "err");
  const c = commerce();
  const item = (c.shop || []).find(s => s.id === listingId);
  if (!item) return toast("Unknown listing", "err");
  recomputeShopAvailability();
  if (!item.available) return toast(item.blockedReason || "Locked", "err");
  const tcost = Number(item.tenebriumCost || 0);
  const mcost = Number(item.metalCostK != null ? item.metalCostK : item.creditCost || 0);

  // Live path: mutate campaign_state via the kernel → story engine purchase_listing
  if (state.hostLive) {
    state.buyBusy = true;
    document.querySelectorAll(`[data-buy="${CSS.escape(listingId)}"]`).forEach(b => { b.disabled = true; });
    try {
      toast("Purchasing…");
      const { ok, status, data } = await api.purchase(listingId);
      if (!ok || data.ok === false) return toast((data && (data.error || data.reason)) || `Buy failed (${status})`, "err");
      if (data.commerce) state.hub.commerce = data.commerce;
      if (data.tenebrium != null) state.hub.tenebrium = data.tenebrium;
      if (data.aces) state.hub.aces = data.aces;
      recomputeShopAvailability();
      renderShop();
      renderBadges();
      noteRosterChanged();
      logLine(`Bought ${item.label} (−${tcost} Tnb, −${(mcost * 1000).toLocaleString()} metal) · campaign bag live`);
      toast(`Bought ${item.label}`, "ok");
      await pullHubState();
      return;
    } catch (e) {
      return toast("Purchase error: " + e.message, "err");
    } finally {
      state.buyBusy = false;
      document.querySelectorAll(`[data-buy="${CSS.escape(listingId)}"]`).forEach(b => { if (!b.closest(".listing.locked")) b.disabled = false; });
    }
  }

  // Map-only demo bag — does not touch campaign_state
  c.tenebrium = Number(c.tenebrium || 0) - tcost;
  c.metalK = metalKOf(c) - mcost;
  delete c.scrapCredits;
  delete c.credits;
  c.owned = c.owned || {};
  c.upgrades = c.upgrades || {};
  if (item.kind === "printer_upgrade") {
    c.upgrades[listingId] = { installedAtMission: state.hub.missionNumber || 1, requires: item.requires };
  } else {
    const prev = c.owned[listingId] || {};
    const qty = (item.kind === "purchase_package") ? (Number(prev.qty || 0) + 1) : 1;
    c.owned[listingId] = { qty, loan: !!item.loan, unitDef: item.unitDef, loanCount: item.loan ? item.count : null, count: item.count, kind: item.kind, source: "hub_demo_buy", delivery: item.delivery || null };
    item.ownedQty = qty;
  }
  c.ledger = c.ledger || [];
  c.ledger.push({ op: "hub_demo_purchase", listingId, tcost, metalCostK: mcost, at: new Date().toISOString() });
  const etaNote = (item.delivery && (item.delivery.summary || item.delivery.etaText)) ? ` · ${item.delivery.summary || item.delivery.etaText}` : "";
  recomputeShopAvailability();
  renderShop();
  renderBadges();
  renderCompany();
  logLine(`Acquired ${item.label} (−${tcost} Tnb, −${(mcost * 1000).toLocaleString()} metal)${etaNote}. Demo bag only until campaign settle.`);
  toast(`Acquired ${item.label}${etaNote ? " — " + (item.delivery.etaText || "inbound") : ""} (demo)`, "ok");
  downloadJson(`hub_purchase_${listingId}.json`, {
    schemaVersion: "verdance-hub-purchase-demo/1.0", listingId, label: item.label, tenebriumCost: tcost, metalCostK: mcost,
    bag: { tenebrium: c.tenebrium, metalK: c.metalK, owned: c.owned, upgrades: c.upgrades },
    note: "Hub demo mutation. Live: PLAY.bat → POST /api/purchase.",
  });
}
