// Shell: the four workspaces, the operations rail, the matters column and its inspector,
// the HUD badges, and the narrative poll that keeps them fresh.
import { state, session, CREW, BOARDS, commerce, metalKOf, prettyMap, sessionLabel, jobLabel } from "./state.js";
import { api } from "./api.js";
import { $, esc, escape, pretty, field, operation, thread, reactions, scene, fieldLine, toast } from "./render.js";
import { updateIntelligence, zoneInspector, predictedFieldRecruits } from "./board.js";
import { onChoice } from "./operations.js";
import { companyMemberIds, fieldPeople } from "./company.js";
import { renderCampCard } from "./home.js";
import { renderChronicle } from "./chronicle.js";

const snapshot = () => ({ hub: state.hub, plan: state.plan, focusMap: state.focusMap, live: state.hostLive });

/* ---- HUD ------------------------------------------------------------------------- */
export function renderBadges() {
  const h = state.hub;
  const live = state.hostLive;
  const arc = h.arc || {};
  $("hud-title").textContent = `${(arc.title) || "First Scar"} · sortie ${h.missionNumber || 1}`;
  const home = h.sessionHomeMap || "the_rock_jungle";
  const sortie = (h.node && (h.node.sortieMapId || h.node.regionHint)) || state.focusMap || home;
  // Three chips: whether the campaign is connected, where the next sortie is, and the bag.
  const metal = (metalKOf(commerce()) * 1000).toLocaleString();
  const tnb = h.tenebrium ?? commerce().tenebrium ?? 0;
  $("hud-badges").innerHTML = [
    live ? `<span class="badge live" title="PLAY.bat is running: results come home on their own">Connected</span>`
         : `<span class="badge warn" title="Start PLAY.bat and keep its window open to fight">Map only</span>`,
    `<span class="badge steam" title="${esc(sessionLabel(h.sessionMode))} · home: ${esc(prettyMap(home))}">Next: ${esc(prettyMap(sortie))}</span>`,
    `<span class="badge gold" title="Campaign metal and Tenebrium, spent in the mercenary store and at home">${metal} metal · <span class="tnb">${tnb} Tnb</span></span>`,
  ].join("");
  $("foot-left").textContent = "";  // the header chip says whether the campaign is connected
}
// Kicker + title over the theater.
export function renderHeadline() {
  const h = state.hub;
  const node = h.node || {};
  const home = h.sessionHomeMap || node.regionHint;
  $("kicker").textContent = `${(h.arc && h.arc.title) || "First Scar"} · sortie ${h.missionNumber || 1} · ${prettyMap(home)}`;
  $("title").textContent = h.tagline || "The green is dying. Ashwalkers hold the line.";
}

/* ---- workspaces ------------------------------------------------------------------- */
const WORKSPACES = { operations: "workspace-operations", company: "col-aces", chronicle: "workspace-chronicle" };
export function showWorkspace(name) {
  session.workspace = name;
  for (const [key, id] of Object.entries(WORKSPACES)) $(id).hidden = key !== name;
  // One question per screen: the side column (company matters, the inspector) is the Company tab's
  // only. The matters reach the player as camp talks in the sortie flow (flow.js).
  const app = $("app");
  if (app) { for (const key of Object.keys(WORKSPACES)) app.classList.toggle("ws-" + key, key === name); }
  document.querySelectorAll(".cc-nav button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.workspace === name)));
  $("theater-actions").hidden = name !== "operations";
  renderInspector();
}

function renderInspector() {
  const n = session.narrative;
  const snap = snapshot();
  const t = n?.threads?.find(t => t.id === session.selectedThread);
  if ($("cc-operation-details")) $("cc-operation-details").innerHTML = operation(n?.operations?.find(o => o.id === snap.plan?.choiceId));
  $("cc-map-details").hidden = !session.selectedZone;
  if (session.selectedZone) $("cc-map-details").innerHTML = "<summary>Selected map location</summary>" + zoneInspector(session.selectedZone, snap.focusMap, n);
  const inspector = $("cc-inspector");
  if (t && session.workspace === "operations") inspector.innerHTML = thread(t, snap.live);
  else if (session.workspace === "company" && session.selectedHero) {
    const ace = (snap.hub.aces || []).find(a => a.id === session.selectedHero);
    const pack = CREW.heroes?.[session.selectedHero] || {};
    const related = (n?.threads || []).filter(t => t.perspectives.some(p => p.speaker === session.selectedHero));
    inspector.innerHTML = ace ? `<p class="cc-eyebrow">Company member</p><h2>${escape(ace.name || pretty(ace.id))}</h2>` +
      field("Role", pack.blurb || ace.role || "Company specialist") + field("Condition", ace.status || "Status unavailable") +
      reactions((n?.reactions || []).filter(r => r.speaker === ace.id)) + field("Experience", `${ace.xp ?? "Not recorded"} campaign XP`) +
      field("Current commitments", related.filter(t => t.stage === "Committed").map(t => t.title).join(", ") || "No current narrative commitment involving this member.") +
      `<details><summary>Pack and progression</summary><pre>${escape(JSON.stringify({ unit: pack.unitDef, count: pack.packTotal, fieldEffect: pack.fieldEffect, wounds: ace.wounds, bonds: ace.bonds }, null, 2))}</pre></details>` :
      field("Member unavailable", "This member is no longer in the current company.");
  }
  else if (session.workspace === "company") inspector.innerHTML = field("Bring people with a purpose", "Core members travel with the company. Your initial three packs establish its strengths; later recruits expand your options.") + field("Readiness", "Inspect wounds and roles before deployment. Recovery, construction, and fighting power each serve a different need.") + field("Relationships", "Company scenes unlock from recorded shared deployments. Reading them never spends resources or advances a deadline.");
  else inspector.innerHTML = field("What kind of company are we?", "Select a company matter above to hear the disagreement and choose your response. These promises shape your history; operations on the left determine where you deploy.");
}

// One job card on the rail: the job's name (no "Lean ·" prefix: a pill says it), then the map and the
// kind of job, or the reason the company is pushing it.
function opCard(c, op, snap) {
  const raw = String(c.label || "Operation");
  // One draw (verdance.world.roads, 2026-11-12): the job the world leans to is the recommendation, so
  // a card carries one mark; "the world leans here" shows alone only on a card the hub did not recommend.
  const recommended = !!c.recommended;
  const lean = !recommended && !!(c.lean || raw.startsWith("Lean · "));
  const title = raw.replace(/^Lean · /, "");
  const kind = (c.effect && (c.effect.objectiveArchetype || c.effect.contractKind)) || "";
  // The muster says why it is (or is not) the move: its first line (verdance.world.roads._muster_card).
  const why = c.muster ? String(c.blurb || "").split(/\r?\n/)[0] : "";
  const sub = why ? [prettyMap(c.effect && c.effect.mapId), why].filter(Boolean).join(" · ")
    : (op && op.recommendation) || [prettyMap(c.effect && c.effect.mapId), kind ? jobLabel(kind) : ""].filter(Boolean).join(" · ");
  // Who the company may meet on this job's field (the kernel's draw; nobody is promised).
  const eff = c.effect || {};
  let meet = [];
  try {
    meet = predictedFieldRecruits(eff.mapId, { mapId: eff.mapId, marks: { captureZoneIds: eff.captureZoneIds || (eff.preferredCaptureZoneId ? [eff.preferredCaptureZoneId] : []), deployZoneId: eff.preferredDeployZoneId || null } })
      .map(r => {
        // who, where, and whether they fight you first: the rescue mark as the board shows it
        const z = r.zoneId && ((BOARDS[r.mapId] || {}).zones || []).find(x => x.zoneId === r.zoneId);
        const where = z ? ` at ${z.label || r.zoneId}` : "";
        const hostile = !!(r.stance && r.stance.kind === "hostile");
        return { text: `${r.name || r.id}${where}${hostile ? " (against us: beat them first)" : ""}`, hostile };
      });
  } catch (err) { meet = []; }
  // A rescue that fights you first is never folded into "and N more" (playtester note, 2026-11-04):
  // hostile ones are always listed, then friendly ones up to two lines in all.
  const hostileMeet = meet.filter(m => m.hostile);
  const shownMeet = hostileMeet.concat(meet.filter(m => !m.hostile).slice(0, Math.max(0, 2 - hostileMeet.length)));
  const moreMeet = meet.length - shownMeet.length;
  // Standing where the job touches it (playtest, 2026-11-04): who you fight, and how they regard you now.
  const rep = snap.hub.reputation || {};
  const sideName = { armada: "Armada", cortex: "Cortex", legion: "Legion", nullmercs: "the Null Mercs" };
  const against = String(eff.against || "");
  const standing = sideName[against] && rep[against] != null
    ? `<span class="cc-standing">against ${escape(sideName[against])} · standing ${Math.round(Number(rep[against]))} of 100</span>` : "";
  return `<button class="cc-operation" type="button" data-operation="${escape(c.id)}" ${c.disabled ? "disabled" : ""} aria-pressed="${c.id === snap.plan?.choiceId}">` +
    `${recommended ? `<em class="cc-lean cc-recommended" title="The world leans this way: the company's best move">recommended</em>` : ""}` +
    `${lean ? `<em class="cc-lean" title="The war is moving this way">the world leans here</em>` : ""}<strong>${escape(title)}</strong><span>${escape(sub)}</span>${standing}` +
    `${shownMeet.map(m => `<span class="cc-meet rescue${m.hostile ? " hostile" : ""}">rescue ${escape(m.text)}</span>`).join("")}${moreMeet > 0 ? `<span class="cc-meet rescue more">and ${moreMeet} more</span>` : ""}</button>`;
}
// Tenebrium at home in one line. Once the Rock Jungle is founded it shows the two pressures on the
// draw (verdance.world.roads, the muster's notes): the bag's stakes pull home, the army in hand pulls
// out. Before that, the pull home (verdance.campaign.home.home_pull).
function homePullLine(hub) {
  const c = (hub && hub.homeCamp) || {};
  const m = c.muster;
  if (m) {
    const k = v => `${(Number(v) / 1000).toFixed(1)}k`;
    const bag = m.stakes > 0 ? `${m.tenebrium} Tenebrium sits unstaked (${m.stakes} builder${m.stakes === 1 ? "" : "s"}' stake) and pulls home`
      : `Nothing to stake: a builder takes ${m.floor} Tenebrium`;
    return `<p class="cc-home-pull">${escape(`${bag}; the army in hand, ${k(m.army)} of a ${k(m.cap)} drop, pulls out.`)}</p>`;
  }
  if (c.cleared || !(Number(c.pull) >= 0.5)) return "";
  const tnb = Number((hub.commerce || {}).tenebrium ?? hub.tenebrium ?? 0);
  const want = Math.round(Number(c.stockWanted) || 0);
  const why = Number(c.worthK) >= 0.05 ? `the camp stands at ${Number(c.worthK).toFixed(1)}k metal, so a visit wants about ${want}`
    : `nothing stands in the camp yet, and about ${want} is enough to start one`;
  return `<p class="cc-home-pull">${escape(`${tnb} Tenebrium in the bag: ${Number(c.pull) >= 0.8 ? "take it home and build" : "worth the trip home"}. Ketha: ${why}.`)}</p>`;
}
// The end of the campaign (hub.epilogue, verdance.hub.build_hub_state.build_epilogue): the finale won,
// what it took, who saw it through, who fell, and who is unlocked for the next campaign.
function epiloguePanel(hub) {
  const e = hub.epilogue;
  const line = escape((e && e.ketha) || hub.node?.text || "");
  if (!e) return `<section class="cc-epilogue"><p class="cc-epilogue-ketha">${line}</p><p>The campaign is complete. System → Reset starts a new one.</p></section>`;
  const names = list => list.map(h => `<li>${escape(h.name || h.id)}${h.status === "wounded" ? " <small>wounded</small>" : ""}</li>`).join("");
  const n = Number(e.sorties) || 0;
  return `<section class="cc-epilogue" aria-label="Campaign complete"><p class="cc-eyebrow">Campaign complete</p>` +
    `<h3>${escape(e.finaleTitle)} won</h3><p class="cc-epilogue-sorties">${n} sortie${n === 1 ? "" : "s"} to the end.</p>` +
    `<p class="cc-epilogue-ketha">${line}</p>` +
    `<div class="cc-roll"><div><h4>Saw it through</h4>${e.survivors?.length ? `<ul>${names(e.survivors)}</ul>` : "<p>No one.</p>"}</div>` +
    `<div class="fallen"><h4>Fell</h4>${e.fallen?.length ? `<ul>${names(e.fallen)}</ul>` : "<p>No one. Every name came home.</p>"}</div></div>` +
    (e.unlocked?.length ? `<p class="cc-unlocked">Unlocked for your next campaign: ${e.unlocked.map(h => `<b>${escape(h.name || h.id)}</b>`).join(", ")}</p>` : "") +
    `<p class="cc-epilogue-next">The chronicle and the company remain to be read. <b>System → Reset</b> starts a new campaign.</p></section>`;
}
export function paint() {
  const n = session.narrative;
  const snap = snapshot();
  $("cc-pending").hidden = snap.hub.lastResult?.verdict !== "incomplete";
  // The finale shows from any map (it is the only operation left); everything else is per theater.
  const choices = (snap.hub.node?.choices || []).filter(c => c.kind === "deploy" && (c.finale || c.effect?.mapId === snap.focusMap));
  const over = snap.hub.node?.kind === "epilogue";
  const ranking = n?.operations || [];
  // The recommended job leads the rail; the story's ranking orders the rest.
  choices.sort((a, b) => (Number(!!b.recommended) - Number(!!a.recommended))
    || (ranking.findIndex(o => o.id === a.id) - ranking.findIndex(o => o.id === b.id)));
  const signature = JSON.stringify([snap.hub.node?.kind, snap.hub.node?.choices?.length, snap.hub.epilogue, n, snap.live, snap.focusMap, snap.plan?.choiceId, snap.hub.homeCamp, snap.hub.reputation, snap.hub.aces, snap.hub.lastResult, snap.hub.camp, session.allThreads, session.selectedThread, session.error]);
  updateIntelligence(n, snap.focusMap);
  if (signature === session.signature) return;
  session.signature = signature;
  const actionable = n?.threads?.filter(t => ["Available", "Committed", "Changed"].includes(t.stage)) || [];
  const shown = session.allThreads ? actionable : actionable.filter(t => n.recommended.includes(t.id));
  $("operations-rail").innerHTML = (over ? '<h2>The war is over</h2>' : '<h2>What are we doing next?</h2>' + homePullLine(snap.hub) + fieldLine(fieldPeople())) +
    choices.slice(0, 3).map(c => opCard(c, ranking.find(o => o.id === c.id), snap)).join("") +
    (choices.length > 3 ? `<details><summary>All ${choices.length} operations</summary>${choices.slice(3).map(c => opCard(c, ranking.find(o => o.id === c.id), snap)).join("")}</details>` : "") +
    (over ? epiloguePanel(snap.hub)
      : !choices.length ? "<p>No operation on this theater. Select another map or refresh after your return.</p>" : "") +
    `<section id="cc-operation-details" aria-label="Selected operation"${over ? " hidden" : ""}></section>`;
  // Rescues are marks on the board (REZ), not a list beside it.
  $("cc-matters").innerHTML = '<p class="cc-eyebrow">Around the company table</p><h2>Company matters</h2><p class="cc-matters-intro">People, principles, and promises.</p>' +
    shown.map(t => `<button class="cc-thread" type="button" data-thread="${escape(t.id)}" data-stage="${escape(t.stage)}" aria-pressed="${t.id === session.selectedThread}"><small>${escape(t.stage)}${t.remaining !== null ? ` · ${t.remaining} sorties left` : ""}</small><strong>${escape(t.title)}</strong><span>${escape(t.reason)}</span></button>`).join("") +
    (actionable.length > 3 ? `<button type="button" id="cc-more">${session.allThreads ? "Show recommended" : "Show all matters"}</button>` : "") +
    (session.error ? `<p role="status" class="cc-error">${escape(session.error)}</p>` : "");
  renderChronicle(n);
  renderCampCard();
  const condition = st => ({ active: "Ready", wounded: "Wounded: sits out until healed", dead: "Fallen", lost: "Lost" })[String(st || "active").toLowerCase()] || pretty(st);
  // the mood the camp left them in (verdance.company.temper, hub aces.temper), when it is notable
  const mood = t => {
    if (!t) return "";
    const n = Number(t.nerve) || 0, d = Number(t.drive) || 0;
    return Math.abs(n) >= Math.abs(d) ? (n >= 0.25 ? "steady" : n <= -0.25 ? "shaken" : "") : (d >= 0.3 ? "eager" : d <= -0.3 ? "grieving" : "");
  };
  $("cc-company-members").innerHTML = "<div class=\"cc-members\">" + (snap.hub.aces || []).filter(a => companyMemberIds().includes(a.id)).map(a => {
    const p = CREW.heroes?.[a.id] || {};
    const m = String(a.status || "active").toLowerCase() === "active" ? mood(a.temper) : "";
    return `<button type="button" data-hero="${escape(a.id)}"><strong>${escape(a.name || pretty(a.id))}</strong><span>${escape(condition(a.status))}${m ? ` · ${escape(m)}` : ""}</span><p>${escape(p.blurb || a.role || "Company specialist")}</p></button>`;
  }).join("") + "</div>";
  const scenes = $("cc-company-scenes");
  const openScenes = new Set([...scenes.querySelectorAll("details[open][data-scene]")].map(el => el.dataset.scene));
  // Each section shows only once it has something in it; before the first answer, one line says where answers go.
  const promises = (n?.leadership || []).slice(-6).reverse().map(c => `<blockquote><strong>${escape(c.stance)}</strong><p>${escape(c.words)}</p><small>Chosen after sortie ${escape(c.turn)}</small></blockquote>`).join("");
  const between = (n?.scenes || []).map(s => scene(s, snap.live)).join("");
  const seen = reactions(n?.reactions);
  scenes.innerHTML =
    (promises ? "<h2>The promises we live by</h2>" + promises : `<p class="cc-empty">Answer a company matter (right) and your words are kept here.</p>`) +
    (between ? "<h2>Between sorties</h2>" + between : "") +
    (seen ? "<h2>How they see your command</h2>" + seen : "");
  scenes.querySelectorAll("[data-scene]").forEach(el => el.open = openScenes.has(el.dataset.scene));
  renderInspector();
}

/* ---- narrative poll ----------------------------------------------------------------- */
async function readNarrative() {
  const body = await api.narrative().catch(() => ({}));
  if (!body.ok) throw new Error(body.error || "Campaign information is unavailable.");
  return body.narrative;
}
async function commitChoice(choiceId) {
  const { ok, data: body } = await api.narrativeChoice({ choiceId, expectedRevision: session.narrative.revision, requestId: crypto.randomUUID() });
  if (!ok || !body.ok) throw new Error(body.error || "The commitment could not be recorded.");
  session.narrative = body.narrative;
  return body;
}
let polling = false;
async function refresh() {
  if (polling) return;
  polling = true;
  try {
    if (state.hostLive) { session.narrative = await readNarrative(); session.error = ""; }
    else session.narrative = state.hub.narrative || null;
    paint();
  } catch (err) {
    session.error = err.message;
    paint();
  } finally {
    polling = false;
  }
}

export function installShell() {
  document.querySelector(".cc-nav").onclick = e => { const b = e.target.closest("[data-workspace]"); if (b) showWorkspace(b.dataset.workspace); };
  $("cc-recover-result").onclick = () => $("btn-pull-result").click();
  // A pending result blocks the next Drop: no narrative deadline advances while sync is incomplete.
  document.addEventListener("click", e => {
    if (e.target.closest("#btn-deploy,#drop-confirm-go") && state.hub.lastResult?.verdict === "incomplete") {
      e.preventDefault();
      e.stopImmediatePropagation();
      toast("Recover the pending battle result before deploying again.");
    }
  }, true);
  $("board-zones").addEventListener("click", e => { const z = e.target.closest("[data-zone]"); if (z) { session.selectedZone = z.dataset.zone; renderInspector(); } });
  document.addEventListener("click", async e => {
    const op = e.target.closest("[data-operation]");
    const matter = e.target.closest("[data-thread]");
    const commit = e.target.closest("[data-commit]");
    const hero = e.target.closest("[data-hero]");
    if (hero) { session.selectedHero = hero.dataset.hero; session.selectedThread = null; session.selectedZone = null; showWorkspace("company"); renderInspector(); }
    if (op) { session.selectedZone = null; showWorkspace("operations"); onChoice(op.dataset.operation); paint(); renderInspector(); }
    if (matter) {
      showWorkspace("operations");
      session.selectedThread = matter.dataset.thread;
      session.selectedZone = null;
      const t = session.narrative.threads.find(t => t.id === session.selectedThread);
      if (t?.maps.length && !t.maps.includes(state.focusMap)) {
        const legalMaps = (state.hub.regions || []).filter(r => r.selectable !== false).map(r => r.mapId);
        const mid = t.maps.find(m => legalMaps.includes(m));
        if (mid) window.Verdance.focusMap(mid);
      }
      paint();
      renderInspector();
    }
    if (e.target.id === "cc-more") { session.allThreads = !session.allThreads; paint(); }
    if (commit) {
      commit.disabled = true;
      try { await commitChoice(commit.dataset.commit); session.error = ""; paint(); }
      catch (err) { session.error = err.message; paint(); }
      finally { commit.disabled = false; }
    }
  });
  showWorkspace("operations");
  refresh();
  setInterval(refresh, 3000);
  setInterval(paint, 500); // selection changes repaint without rebuilding the board or losing its position
}
