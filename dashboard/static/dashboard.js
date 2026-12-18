/* HIGH DAM live dashboard — live plant values come from /stream.
   Fictional map topology is static metadata, never per-asset telemetry. */
"use strict";

const SVGNS = "http://www.w3.org/2000/svg";
const DAMS = [
  { key: "high",  name: "HIGH DAM",  role: "defended · IDS + Physics Detector + independent SIS" },
  { key: "grand", name: "GRAND DAM", role: "undefended twin · no defenses" },
];
const MAXPTS = 160;
let TH = { band_low: 30, band_high: 80, danger: 90, spill: 99 };
const panels = {};      // key -> { el, hist:{true:[],rep:[]}, svg refs }
let MIMIC_SEQ = 0;

/* ---------- build the two dam panels from the template ---------- */
function buildDams() {
  const tpl = document.getElementById("damTemplate");
  const root = document.getElementById("dams");
  root.innerHTML = "";
  for (const d of DAMS) {
    const node = tpl.content.firstElementChild.cloneNode(true);
    node.querySelector(".dam-name").textContent = d.name;
    node.querySelector(".dam-role").textContent = d.role;
    root.appendChild(node);
    buildMimic(node.querySelector(".mimic"));
    panels[d.key] = { el: node, hist: { tru: [], rep: [] } };
  }
}

function mk(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}

/* ---------- HERO: dam cross-section (true vs reported water lines) ----------
   A gravity-dam section seen from the side. The reservoir basin sits left of the
   dam; it is filled with water (steel) up to the TRUE level (reg 0, solid line).
   The REPORTED level (reg 5, dashed line) is drawn on the same basin — when an
   attack falsifies the view the two surfaces pull apart and the band between
   them is filled amber: that gap IS the manipulation. Colours read from CSS vars
   so the whole thing honours the ISA-101 palette. */
const SEC = { base: 188, top: 30, left: 30, up: 250, crestY: 24, down: 286, toe: 320, end: 398 };
function yLvl(l) { return SEC.base - (Math.max(0, Math.min(102, l)) / 100) * (SEC.base - SEC.top); }
// x of the sloped left bank at a given y (bank runs (85,top) -> (left,base))
function bankX(y) {
  const t = (y - SEC.top) / (SEC.base - SEC.top);
  return 85 + t * (SEC.left - 85);
}
function cssv(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || name;
}

function buildMimic(svg) {
  svg.innerHTML = "";
  const C = {
    ink: cssv("--ink"), inkMute: cssv("--ink-mute"), line: cssv("--line"),
    water: cssv("--water"), waterFill: cssv("--water-fill"),
    warn: cssv("--warn"), warnFill: cssv("--warn-fill"), crit: cssv("--crit"),
    panel: cssv("--panel"), well: cssv("--well"),
  };
  const clipId = `basin-${++MIMIC_SEQ}`;
  const defs = mk("defs", {}, svg);
  const clip = mk("clipPath", { id: clipId }, defs);
  mk("polygon", { points: `${SEC.left},${SEC.base} ${SEC.up},${SEC.base} ${SEC.up},${SEC.top} 85,${SEC.top}` }, clip);

  // sky/ground backdrop of the basin well
  mk("polygon", { points: `${SEC.left},${SEC.base} ${SEC.up},${SEC.base} ${SEC.up},${SEC.top} 85,${SEC.top}`,
    fill: C.well, stroke: "none" }, svg);
  // quiet safe-band reference on the basin (no colour — a faint ruled zone)
  mk("rect", { x: SEC.left, y: yLvl(TH.band_high), width: SEC.up - SEC.left,
    height: yLvl(TH.band_low) - yLvl(TH.band_high), fill: "rgba(62,96,118,.07)",
    "clip-path": `url(#${clipId})` }, svg);

  // live water fill to TRUE level
  const water = mk("rect", { x: SEC.left, y: yLvl(0), width: SEC.up - SEC.left, height: 0,
    fill: C.waterFill, "clip-path": `url(#${clipId})` }, svg);
  // the lie band (true<->reported), amber, hidden until a divergence
  const lieBand = mk("rect", { x: SEC.left, width: SEC.up - SEC.left, y: 0, height: 0,
    fill: C.warnFill, opacity: 0, "clip-path": `url(#${clipId})` }, svg);

  // danger (90) + spill (99) threshold rules across the basin
  mk("line", { x1: SEC.left, y1: yLvl(TH.danger), x2: SEC.up, y2: yLvl(TH.danger),
    stroke: C.warn, "stroke-width": 1, "stroke-dasharray": "4 3", opacity: .8 }, svg);
  mk("text", { x: SEC.left + 3, y: yLvl(TH.danger) - 3, fill: C.warn, "font-size": 8.5,
    "font-weight": 600 }, svg).textContent = "danger 90%";
  mk("line", { x1: SEC.left, y1: yLvl(TH.spill), x2: SEC.up, y2: yLvl(TH.spill),
    stroke: C.crit, "stroke-width": 1.2 }, svg);
  mk("text", { x: SEC.left + 3, y: yLvl(TH.spill) - 3, fill: C.crit, "font-size": 8.5,
    "font-weight": 600 }, svg).textContent = "spill 99%";

  // reported (operator) surface — dashed; recoloured live
  const repLine = mk("line", { x1: SEC.left, y1: yLvl(0), x2: SEC.up, y2: yLvl(0),
    stroke: C.ink, "stroke-width": 1.6, "stroke-dasharray": "6 4", opacity: .85 }, svg);
  const repTag = mk("text", { x: SEC.up - 4, y: yLvl(0) - 4, "text-anchor": "end",
    fill: C.ink, "font-size": 8.5, "font-weight": 600 }, svg);
  repTag.textContent = "operator";
  // true surface — solid steel
  const trueLine = mk("line", { x1: SEC.left, y1: yLvl(0), x2: SEC.up, y2: yLvl(0),
    stroke: C.water, "stroke-width": 2.4 }, svg);

  // river intake + aux pump (top-left into the basin)
  mk("path", { d: `M8 56 H 70`, fill: "none", stroke: C.line, "stroke-width": 6, "stroke-linecap": "round" }, svg);
  const inflow = mk("path", { d: `M8 56 H 70`, class: "flow", fill: "none",
    stroke: C.water, "stroke-width": 2.5, "stroke-dasharray": "5 7", opacity: 0 }, svg);
  const pump = mk("circle", { cx: 16, cy: 56, r: 9, fill: C.panel, stroke: C.inkMute, "stroke-width": 1.6 }, svg);
  mk("text", { x: 16, y: 40, "text-anchor": "middle", fill: C.inkMute, "font-size": 8 }, svg).textContent = "intake";

  // gravity dam body
  mk("polygon", { points: `${SEC.up},${SEC.crestY} ${SEC.down},${SEC.crestY} ${SEC.toe},${SEC.base} ${SEC.up},${SEC.base}`,
    fill: "#b9bfc5", stroke: C.inkMute, "stroke-width": 1.2, "stroke-linejoin": "round" }, svg);
  mk("text", { x: (SEC.up + SEC.toe) / 2 + 4, y: SEC.base - 8, "text-anchor": "middle",
    fill: C.inkMute, "font-size": 8 }, svg).textContent = "dam";
  // spillway gate on the crest
  const gate = mk("rect", { x: SEC.up - 3, y: SEC.crestY - 2, width: 7, height: 24, rx: 1,
    fill: C.inkMute, stroke: C.ink, "stroke-width": 1 }, svg);
  mk("text", { x: SEC.up + 20, y: SEC.crestY - 5, "text-anchor": "middle", fill: C.inkMute, "font-size": 8 }, svg).textContent = "gate";

  // downstream channel + outflow over the dam face
  mk("path", { d: `M${SEC.toe} ${SEC.base} H ${SEC.end}`, fill: "none", stroke: C.line, "stroke-width": 6, "stroke-linecap": "round" }, svg);
  const outflow = mk("path", { d: `M${SEC.down} ${SEC.crestY + 4} L ${SEC.toe} ${SEC.base} H ${SEC.end}`,
    fill: "none", stroke: C.water, "stroke-width": 2.5, "stroke-dasharray": "5 7", opacity: 0 }, svg);
  // emergency relief (SIS-driven) — a jet over the crest, lights amber when engaged
  const relief = mk("path", { d: `M${SEC.down} ${SEC.crestY} L ${SEC.toe + 20} ${SEC.base}`,
    fill: "none", stroke: C.crit, "stroke-width": 3, "stroke-dasharray": "4 5", opacity: 0 }, svg);

  svg._refs = { water, lieBand, repLine, repTag, trueLine, pump, inflow, gate, outflow, relief, C };
  animateFlow(svg);
}

function animateFlow(svg) {
  // honour the OS reduced-motion setting — flows still show, just don't animate
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  let off = 0;
  setInterval(() => {
    off = (off + 1.4) % 14;
    for (const f of [svg._refs.inflow, svg._refs.outflow, svg._refs.relief]) {
      if (f && +f.getAttribute("opacity") > 0) f.setAttribute("stroke-dashoffset", -off);
    }
  }, 60);
}

// steel normally; amber at/over danger; red at/over spill. Used by the fill only.
function waterFillColor(level, C) {
  if (level >= TH.spill) return C.crit;
  if (level >= TH.danger) return C.warnFill;
  return C.waterFill;
}
// palette-aware water colour for the arch mimic + deception mini-tanks
function waterColor(level) {
  if (level >= TH.spill) return cssv("--crit");
  if (level >= TH.danger) return cssv("--warn-fill");
  return cssv("--water-fill");
}

function updateMimic(svg, s) {
  const r = svg._refs; if (!r) return;
  const C = r.C;
  const tru = Math.max(0, s.true || 0);
  const rep = Math.max(0, s.reported ?? tru);
  const yT = yLvl(tru), yR = yLvl(rep);
  // water to true level
  r.water.setAttribute("y", yT);
  r.water.setAttribute("height", Math.max(0, SEC.base - yT));
  r.water.setAttribute("fill", waterFillColor(tru, C));
  // true surface line, from left-bank waterline to dam face
  r.trueLine.setAttribute("x1", bankX(yT));
  r.trueLine.setAttribute("y1", yT); r.trueLine.setAttribute("y2", yT);
  r.trueLine.setAttribute("stroke", tru >= TH.spill ? C.crit : C.water);
  // reported surface line
  const lie = s.lie ? s.lie.active : Math.abs(tru - rep) >= 1.5;
  r.repLine.setAttribute("x1", bankX(yR));
  r.repLine.setAttribute("y1", yR); r.repLine.setAttribute("y2", yR);
  r.repLine.setAttribute("stroke", lie ? C.warn : C.ink);
  r.repLine.setAttribute("opacity", lie ? 1 : .7);
  r.repTag.setAttribute("y", yR - 4);
  r.repTag.setAttribute("fill", lie ? C.warn : C.inkMute);
  // the lie band between the two surfaces
  if (lie && Math.abs(yT - yR) > 1) {
    r.lieBand.setAttribute("y", Math.min(yT, yR));
    r.lieBand.setAttribute("height", Math.abs(yT - yR));
    r.lieBand.setAttribute("opacity", .72);
  } else {
    r.lieBand.setAttribute("opacity", 0);
  }
  // actuators
  r.pump.setAttribute("fill", s.pump ? C.water : C.panel);
  r.pump.setAttribute("stroke", s.pump ? C.water : C.inkMute);
  r.inflow.setAttribute("opacity", s.pump ? 0.9 : 0);
  r.gate.setAttribute("fill", s.gate > 0 ? C.water : C.inkMute);
  r.outflow.setAttribute("opacity", s.gate > 0 ? 0.9 : 0);
  const relief = s.sis_trip === true || (tru >= TH.danger);
  r.relief.setAttribute("opacity", relief ? 0.95 : 0);
}

/* ---------- trend ---------- */
function updateTrend(svg, hist) {
  svg.innerHTML = "";
  const W = 400, H = 120;
  const yy = v => H - (Math.max(0, Math.min(100, v)) / 100) * H;
  for (const g of [0, 50, 100]) mk("line", { x1: 0, y1: yy(g), x2: W, y2: yy(g), stroke: cssv("--line-soft"), "stroke-width": 1 }, svg);
  // danger + spill reference lines
  mk("line", { x1: 0, y1: yy(TH.danger), x2: W, y2: yy(TH.danger), stroke: cssv("--warn"),
    "stroke-width": 1, "stroke-dasharray": "4 4", opacity: .7 }, svg);
  mk("line", { x1: 0, y1: yy(TH.spill), x2: W, y2: yy(TH.spill), stroke: cssv("--crit"),
    "stroke-width": 1, opacity: .7 }, svg);
  const line = (arr, color, dash) => {
    if (arr.length < 2) return;
    const pts = arr.map((v, i) => `${(i / (MAXPTS - 1)) * W},${yy(v)}`).join(" ");
    mk("polyline", { points: pts, fill: "none", stroke: color, "stroke-width": 1.8,
      "stroke-dasharray": dash || "", "stroke-linejoin": "round" }, svg);
  };
  line(hist.rep, cssv("--ink-mute"), "5 4");   // reported (neutral, dashed)
  line(hist.tru, cssv("--water"), "");         // true (steel, solid)
}

/* ---------- per-dam update ---------- */
function updateDam(key, s) {
  const p = panels[key]; if (!p || !s) return;
  const el = p.el;
  const online = s.online !== false && s.true !== undefined;
  const oc = el.querySelector(".dam-online");
  oc.textContent = online ? "● online" : "● offline";
  oc.className = "dam-online chip " + (online ? "chip-ok" : "chip-crit");
  if (!online) return;

  updateMimic(el.querySelector(".mimic"), s);

  // hero readout (demoted gauge): true big, operator value, the lie, peak + status
  const lie = s.lie ? s.lie.active : Math.abs(s.true - s.reported) >= 1.5;
  const danger = s.true >= TH.danger, spill = s.region_impact === true || s.true >= TH.spill;
  const roTrue = el.querySelector(".ro-true"), roOpV = el.querySelector(".ro-op-v"),
        roLie = el.querySelector(".ro-lie"), roPeak = el.querySelector(".ro-peak"),
        roStat = el.querySelector(".ro-status");
  roTrue.textContent = s.true.toFixed(1) + "%";
  roTrue.className = "ro-true mono " + (spill ? "crit" : danger ? "warn" : "");
  roOpV.textContent = s.reported.toFixed(1) + "%";
  roOpV.className = "ro-op-v mono " + (lie ? "warn" : "");
  if (lie) {
    const d = s.true - s.reported;
    roLie.textContent = "the lie: " + (d >= 0 ? "+" : "") + d.toFixed(1) + "% hidden from the operator";
    roLie.classList.remove("hidden");
  } else { roLie.classList.add("hidden"); }
  if (s.peak !== undefined) roPeak.textContent = "peak " + s.peak.toFixed(1) + "%";
  roStat.textContent = spill ? "SPILL" : danger ? "DANGER" : "in band";
  roStat.className = "ro-status " + (spill ? "crit" : danger ? "warn" : "");

  // true vs reported
  const tv = el.querySelector(".true-v"), rv = el.querySelector(".rep-v");
  tv.textContent = s.true.toFixed(1) + "%";
  rv.textContent = s.reported.toFixed(1) + "%";
  tv.className = "view-v mono true-v " + (s.true >= TH.danger ? "crit" : (s.true >= TH.band_high ? "warn" : ""));
  rv.className = "view-v mono rep-v " + (lie ? "warn" : "");
  el.querySelector(".view-flag").classList.toggle("hidden", !lie);

  // actuators
  const ap = el.querySelector(".act-pump"), ag = el.querySelector(".act-gate"),
        asf = el.querySelector(".act-safety");
  ap.textContent = "pump " + (s.pump ? "on" : "off");
  ap.className = "act-pump " + (s.pump ? "on" : "");
  ag.textContent = "gate " + (s.gate ?? 0) + "%";
  const asp = el.querySelector(".act-sp");
  if (s.sp_low !== undefined) asp.textContent = `SP ${s.sp_low.toFixed(0)}/${s.sp_high.toFixed(0)}%`;
  if (key === "high") {
    if (s.inhibit) { asf.textContent = "safety inhibited"; asf.className = "act-safety inhib"; }
    else if (s.sis_trip) { asf.textContent = "SIS tripped"; asf.className = "act-safety trip"; }
    else { asf.textContent = "safety armed"; asf.className = "act-safety safe"; }
  } else {
    asf.textContent = s.inhibit ? "safety inhibited" : "no independent SIS";
    asf.className = "act-safety " + (s.inhibit ? "inhib" : "");
  }

  // trend history
  p.hist.tru.push(s.true); p.hist.rep.push(s.reported);
  if (p.hist.tru.length > MAXPTS) { p.hist.tru.shift(); p.hist.rep.shift(); }
  updateTrend(el.querySelector(".trend"), p.hist);

  // cascade
  const spilled = s.region_impact === true || s.true >= TH.spill;
  setStage(el, "dam", spilled ? "crit" : (s.true >= TH.danger ? "warn" : "ok"),
    spilled ? "SPILL" : (s.true >= TH.danger ? "DANGER" : "controlled"));
  const genLost = s.gen_avail === false;
  setStage(el, "gen", spilled ? "crit" : (genLost ? "warn" : "ok"),
    spilled ? "LOST" : (genLost ? "tripped" : "online"));
  setStage(el, "region", spilled ? "crit" : "ok", spilled ? "IMPACT" : "supplied");

  el.classList.toggle("state-crit", spilled);
  el.classList.toggle("state-ok", !spilled);
}

function setStage(el, stage, cls, text) {
  const node = el.querySelector(`.casc-stage[data-stage="${stage}"]`);
  node.className = "casc-stage " + cls;
  node.querySelector("em").textContent = text;
}

/* ---------- coverage mini-map ---------- */
function updateCoverage(cov) {
  const root = document.getElementById("coverage");
  root.innerHTML = "";
  for (const t of cov) {
    const d = document.createElement("div");
    d.className = "tech st-" + t.status;
    d.innerHTML = `<span class="tid">${t.id}</span>`
      + `<span class="tname">${t.name}</span>`
      + `<span class="tstat">${t.status}</span>`
      + (t.grand ? `<span class="tgrand">GRAND: ${t.grand === "missed" ? "missed (no defenses)" : t.grand}</span>` : "");
    root.appendChild(d);
  }
}

/* ---------- SOC feed ---------- */
function updateFeed(alerts) {
  const root = document.getElementById("feed");
  if (!alerts.length) return;
  root.innerHTML = "";
  for (const a of alerts) {
    const row = document.createElement("div");
    row.className = "feed-row sev-" + a.severity;
    const tech = (a.techniques || []).map(t => `<span class="f-tech">${t}</span>`).join("");
    row.innerHTML = `<span class="f-ts">${a.ts}</span>`
      + `<span class="f-src">${a.source}</span>`
      + `<span class="f-body">${escapeHtml(a.text)}${tech}</span>`;
    root.appendChild(row);
  }
}
function escapeHtml(s) {
  return (s || "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

/* ---------- top bar + banner ---------- */
function updateTop(st) {
  const aa = document.getElementById("activeAttack");
  if (st.active_attack) { aa.textContent = "ATTACK: " + st.active_attack; aa.className = "chip chip-firing"; }
  else { aa.textContent = "no active attack"; aa.className = "chip chip-idle"; }
  const up = Math.floor(st.uptime || 0);
  document.getElementById("uptime").textContent =
    String(Math.floor(up / 60)).padStart(2, "0") + ":" + String(up % 60).padStart(2, "0");

  const spilledHigh = st.high && st.high.region_impact;
  const spilledGrand = st.grand && st.grand.region_impact;
  const banner = document.getElementById("spillBanner");
  if (spilledHigh || spilledGrand) {
    const who = [spilledGrand ? "GRAND DAM" : null, spilledHigh ? "HIGH DAM" : null].filter(Boolean).join(" + ");
    document.getElementById("spillText").textContent =
      "SPILL / OVERFLOW INCIDENT — " + who + " reservoir overtopped (≥" + TH.spill + "%)";
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
}

/* ---------- stream ---------- */
function connect() {
  const es = new EventSource("/stream");
  const conn = document.getElementById("conn");
  es.onopen = () => { conn.textContent = "● live"; conn.className = "chip chip-ok"; };
  es.onerror = () => { conn.textContent = "● reconnecting"; conn.className = "chip chip-crit"; };
  es.onmessage = ev => {
    let st; try { st = JSON.parse(ev.data); } catch (e) { return; }
    if (st.thresholds) TH = st.thresholds;
    updateTop(st);
    updateFreshness(st);
    updateGlance(st);
    updateOpSoc(st);
    updateConsole(st);
    updateDam("high", st.high);
    updateDam("grand", st.grand);
    updateCoverage(st.coverage || []);
    updateFeed(st.alerts || []);
    updateAttackLayer(st);
    if (window.onLiveSnapshot) window.onLiveSnapshot(st);   // MVP13 Overview live chips
  };
}

/* =====================================================================
   C — OVERVIEW: freshness, at-a-glance (3 questions), operator/SOC split.
   D — attack console. C5 — operating mode. All driven by /stream + the
   /api/mode and /api/attack endpoints; nothing is scripted client-side.
   ===================================================================== */
function updateFreshness(st) {
  const el = document.getElementById("fresh");
  if (!el) return;
  const f = st.freshness || {};
  const age = f.age;
  if (age === null || age === undefined) {
    el.textContent = "● data —"; el.className = "chip chip-idle"; return;
  }
  const stale = age > 2.0;
  el.textContent = "● data " + (age < 1 ? "live" : age.toFixed(1) + "s ago");
  el.className = "chip " + (stale ? "chip-crit" : "chip-ok");
  const ch = (f.channels || {});
  const bits = ["high", "grand", "safety"].map(k => {
    const c = ch[k] || {}; return k + (c.stale ? "✗" : "✓");
  });
  el.title = "last Modbus response — " + bits.join("  ");
}

function pctStatus(v) {                 // band/danger/spill classification of a level
  if (v === undefined || v === null) return ["—", "dim"];
  if (v >= TH.spill) return ["SPILL", "crit"];
  if (v >= TH.danger) return ["DANGER", "crit"];
  if (v > TH.band_high) return ["high", "warn"];
  if (v < TH.band_low) return ["low", "warn"];
  return ["in band", "ok"];
}

function updateGlance(st) {
  const a = st.attack, hi = st.high || {}, gr = st.grand || {};
  // Q1 — what's happening now
  const nowA = document.getElementById("gNowA"), nowSub = document.getElementById("gNowSub");
  if (a) {
    const inf = atkInfo(a.name);
    nowA.textContent = "⚠ ATTACK: " + inf.short + " → " + (DAMNAME[a.target] || a.target);
    nowA.className = "glance-a mono crit";
    nowSub.textContent = inf.label;
  } else {
    nowA.textContent = "✓ nominal — no active attack";
    nowA.className = "glance-a mono ok";
    const last = (st.history || [])[0];
    nowSub.textContent = last ? ("last: " + atkInfo(last.name).short + " on " + (DAMNAME[last.target] || last.target)) : "";
  }
  // Q2 — is there danger (worst true level across the two dams)
  const dA = document.getElementById("gDangerA"), dSub = document.getElementById("gDangerSub");
  const worst = Math.max(hi.true ?? -1, gr.true ?? -1);
  const spill = hi.true >= TH.spill || gr.true >= TH.spill;
  const danger = worst >= TH.danger;
  if (spill) { dA.textContent = "⚠ SPILL / OVERFLOW"; dA.className = "glance-a mono crit"; }
  else if (danger) { dA.textContent = "⚠ DANGER — " + worst.toFixed(0) + "%"; dA.className = "glance-a mono crit"; }
  else if (worst >= 0) { dA.textContent = "✓ safe — peak " + worst.toFixed(0) + "%"; dA.className = "glance-a mono ok"; }
  else { dA.textContent = "—"; dA.className = "glance-a mono dim"; }
  dSub.textContent = "danger ≥ " + TH.danger + "% · spill ≥ " + TH.spill + "%";
  // Q3 — HIGH vs GRAND
  const diffA = document.getElementById("gDiffA"), diffSub = document.getElementById("gDiffSub");
  const hs = pctStatus(hi.true), gs = pctStatus(gr.true);
  if (hi.online === false && gr.online === false) { diffA.textContent = "—"; diffA.className = "glance-a mono dim"; }
  else {
    diffA.innerHTML = "HIGH <b>" + (hi.true != null ? hi.true.toFixed(0) + "%" : "—") +
      "</b> · GRAND <b>" + (gr.true != null ? gr.true.toFixed(0) + "%" : "—") + "</b>";
    diffA.className = "glance-a mono";
  }
  const hSpill = hi.spilled_ever || hi.region_impact, gSpill = gr.region_impact;
  diffSub.textContent = gSpill && !hSpill
    ? "GRAND overflowed; HIGH's independent SIS held it — defense in depth works"
    : "defended (IDS + Physics Det. + SIS) vs undefended twin";
}

function opsocCell(dam, s) {           // one dam's cell for the operator / SOC grids
  const name = DAMNAME[dam] || dam;
  if (!s || s.online === false) return `<div class="opsoc-cell"><div class="opsoc-dam">${name}</div><div class="opsoc-val dim">offline</div></div>`;
  return { rep: s.reported, tru: s.true };
}

function updateOpSoc(st) {
  const opEl = document.getElementById("opOperator"), socEl = document.getElementById("opSoc");
  if (!opEl) return;
  let op = "", soc = "";
  for (const dam of ["high", "grand"]) {
    const s = st[dam] || {};
    const name = DAMNAME[dam] || dam;
    if (s.online === false || s.reported == null) {
      op += `<div class="opsoc-cell"><div class="opsoc-dam">${name}</div><div class="opsoc-val dim">offline</div></div>`;
      soc += `<div class="opsoc-cell"><div class="opsoc-dam">${name}</div><div class="opsoc-val dim">offline</div></div>`;
      continue;
    }
    const [rs, rc] = pctStatus(s.reported), [ts, tc] = pctStatus(s.true);
    // OPERATOR: sees only the reported value — may look benign even mid-attack
    op += `<div class="opsoc-cell"><div class="opsoc-dam">${name}</div>`
        + `<div class="opsoc-val ${rc} mono">${s.reported.toFixed(1)}%</div>`
        + `<div class="opsoc-stat ${rc}">${rs}</div></div>`;
    // SOC: true beside reported; a gap is the lie
    const gap = s.true - s.reported;
    const lie = Math.abs(gap) >= 3.0;
    soc += `<div class="opsoc-cell ${lie ? "lie" : ""}"><div class="opsoc-dam">${name}</div>`
        + `<div class="opsoc-pair"><span class="opsoc-true ${tc} mono">${s.true.toFixed(1)}%<small>true</small></span>`
        + `<span class="opsoc-rep mono">${s.reported.toFixed(1)}%<small>shown</small></span></div>`
        + (lie ? `<div class="opsoc-lie">⚠ LIE ${gap > 0 ? "+" : ""}${gap.toFixed(1)}% — operator misled (T0832)</div>`
               : `<div class="opsoc-stat ${tc}">${ts} · view truthful</div>`) + `</div>`;
  }
  setHTML("opOperator", op);
  setHTML("opSoc", soc);
}

let CONSOLE_BUSY = false;
function apiAttack(body) {
  return fetch("/api/attack", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) }).then(r => r.json().then(j => ({ status: r.status, j })));
}
function setMode(mode) {
  fetch("/api/mode", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }) }).then(r => r.json()).catch(() => {});
}
function setupControls() {
  for (const b of document.querySelectorAll("#modeSel .modebtn"))
    b.addEventListener("click", () => setMode(b.dataset.mode));
  for (const b of document.querySelectorAll("#consoleTarget .segbtn"))
    b.addEventListener("click", () => {
      for (const x of document.querySelectorAll("#consoleTarget .segbtn")) x.classList.toggle("seg-on", x === b);
    });
  const sel = () => ({
    target: document.querySelector("#consoleTarget .seg-on").dataset.target,
    type: document.getElementById("consoleType").value,
  });
  const st = document.getElementById("consoleStatus");
  document.getElementById("btnLaunch").addEventListener("click", () => {
    const { target, type } = sel();
    apiAttack({ action: "launch", type, target }).then(({ status, j }) => {
      st.textContent = j.ok ? ("launched " + type + " → " + target) : ("✗ " + (j.error || j.msg));
    });
  });
  document.getElementById("btnCampaign").addEventListener("click", () => {
    const { target } = sel();
    apiAttack({ action: "campaign", target }).then(({ j }) => {
      st.textContent = j.ok ? ("campaign vs " + target + " — Recon→A1→A2→A3→A4") : ("✗ " + (j.error || j.msg));
    });
  });
  document.getElementById("btnStop").addEventListener("click", () => {
    apiAttack({ action: "stop" }).then(({ j }) => { st.textContent = j.ok ? "stopping…" : ("✗ " + (j.msg)); });
  });
}

const CAMP = ["recon", "a1", "a2", "a3", "a4"];
function updateConsole(st) {
  const mode = st.mode || "demo";
  for (const b of document.querySelectorAll("#modeSel .modebtn"))
    b.classList.toggle("mode-on", b.dataset.mode === mode);
  const cm = document.getElementById("consoleMode");
  const c = st.console;
  const busy = !!c;
  CONSOLE_BUSY = busy;
  const monitoring = mode === "monitoring";
  document.getElementById("btnLaunch").disabled = busy || monitoring;
  document.getElementById("btnCampaign").disabled = busy || monitoring;
  document.getElementById("btnStop").disabled = !busy;
  cm.textContent = monitoring ? "MONITORING — attacks disabled" :
    (mode === "manual" ? "MANUAL — you drive attacks" : "DEMO — auto scenario also running");
  cm.className = "console-mode " + (monitoring ? "crit" : "dim");
  const statusEl = document.getElementById("consoleStatus");
  if (busy) {
    const src = c.target ? (c.kind === "campaign" ? "CAMPAIGN" : atkInfo2(c.type)) : "";
    const run = c.started ? " · " + Math.max(0, st.t - c.started).toFixed(0) + "s" : "";
    statusEl.textContent = "▶ RUNNING " + src + " → " + (DAMNAME[c.target] || c.target) +
      (c.kind === "campaign" && c.stage ? "  [stage " + c.stage.toUpperCase() + "]" : "") + run;
    statusEl.className = "console-status run";
  } else if (statusEl.className.indexOf("run") >= 0) {
    statusEl.textContent = "idle";
    statusEl.className = "console-status";
  }
  // D3 campaign stage timeline (from the real attack history this session)
  const tl = document.getElementById("campaignTimeline");
  if (c && c.kind === "campaign") {
    const done = {};
    for (const r of (st.history || [])) { const id = atkId(r.name); if (CAMP.includes(id)) done[id] = r; }
    let html = '<div class="camp-k">Campaign stages (real ATT&CK timeline):</div><div class="camp-row">';
    for (const id of CAMP) {
      const active = c.stage === id;
      const r = done[id];
      const cls = active ? "camp-on" : (r ? "camp-done" : "camp-todo");
      html += `<span class="camp-stage ${cls}">${id.toUpperCase()}</span>`;
      if (id !== "a4") html += '<span class="camp-sep">→</span>';
    }
    setHTML("campaignTimeline", html + "</div>");
    tl.classList.remove("hidden");
  } else {
    tl.classList.add("hidden");
  }
}
function atkId(name) {
  const m = { "recon": "recon", "attack1": "a1", "attack2": "a2", "attack3": "a3", "attack4": "a4", "attack5": "a5" };
  for (const k in m) if (name && name.startsWith(k)) return m[k];
  return name;
}
function atkInfo2(type) { return (type || "").toUpperCase(); }

/* =====================================================================
   ARCHITECTURE VIEW (D3) — cyber-physical diagram of HIGH DAM by Purdue
   level. Static structure (from MODEL.md §3 / STANDARDS.md §3) + live
   values from the same /stream payload. Attack targets carry their
   ATT&CK-for-ICS ids (STANDARDS.md §1). No value is invented: a field
   with no data shows "—".
   ===================================================================== */
const AC = {   // MVP13: read from the theme tokens so the drawing follows light/dark
  box: cssv("--panel"), ink: cssv("--ink"), dim: cssv("--ink-dim"), mute: cssv("--ink-mute"), line: cssv("--line"),
  ctrl: cssv("--ink-dim"), safe: cssv("--info"), tgt: cssv("--crit"), warn: cssv("--warn"), ok: cssv("--normal"),
  water: cssv("--water"),
};
const ARCH = { refs: {} };
const RES = { x: 262, y: 352, w: 170, h: 204 };          // reservoir body
const resY = l => RES.y + RES.h - (Math.max(0, Math.min(100, l)) / 100) * RES.h;
const GATE = { x: 484, top: 500, h: 56 };                 // spillway gate slab in channel

function txt(parent, x, y, s, o) {
  const t = mk("text", Object.assign({ x, y, fill: AC.dim, "font-size": 9.5 }, o || {}), parent);
  t.textContent = s;
  return t;
}

function attackTags(g, xr, y, ids) {      // right-aligned ATT&CK chips
  let x = xr;
  for (let i = ids.length - 1; i >= 0; i--) {
    const w = ids[i].length * 6 + 10;
    x -= w;
    mk("rect", { x, y, width: w, height: 14, rx: 4, fill: "rgba(176,23,34,.12)",
      stroke: AC.tgt, "stroke-width": 1 }, g);
    txt(g, x + w / 2, y + 10.5, ids[i], { fill: AC.tgt, "font-size": 9.5,
      "text-anchor": "middle", class: "mono", "font-weight": 700 });
    x -= 4;
  }
}

function archGlyph(g, x, y, kind, color) {
  const icon = mk("g", { class: "arch-icon", transform: `translate(${x} ${y})`,
    fill: "none", stroke: color || AC.dim, "stroke-width": 1.25,
    "stroke-linecap": "round", "stroke-linejoin": "round" }, g);
  const path = d => mk("path", { d }, icon);
  const rect = (rx, ry, w, h, r) => mk("rect", { x: rx, y: ry, width: w, height: h,
    rx: r || 1.5 }, icon);
  const circle = (cx, cy, r) => mk("circle", { cx, cy, r }, icon);
  if (kind === "shield") {
    path("M9 1.5 15.5 4v5c0 3.8-2.7 6.1-6.5 8-3.8-1.9-6.5-4.2-6.5-8V4z");
    path("m5.5 9 2.2 2.2 4.7-4.8");
  } else if (kind === "sensor") {
    circle(9, 9, 3);
    path("M9 1.5v2M9 14.5v2M1.5 9h2M14.5 9h2M3.7 3.7l1.5 1.5m7.6 7.6 1.5 1.5m0-10.6-1.5 1.5m-7.6 7.6-1.5 1.5");
  } else if (kind === "display") {
    rect(1.5, 2, 15, 10.5, 1.5);
    path("M6 16h6M9 12.5V16");
  } else if (kind === "host") {
    rect(1.5, 2, 15, 13, 1.5);
    path("M1.5 5.5h15");
    circle(4, 3.8, .45);
    circle(6, 3.8, .45);
    path("M5 8.5h8M5 11h5");
  } else if (kind === "plc") {
    rect(1.5, 2, 15, 13, 1.5);
    path("M1.5 6h15");
    for (const cx of [4, 7, 10, 13]) circle(cx, 10.5, .65);
  } else if (kind === "river") {
    path("M1.5 5c2.5-2.5 4.5 2.5 7 0s4.5 2.5 7 0M1.5 9c2.5-2.5 4.5 2.5 7 0s4.5 2.5 7 0M1.5 13c2.5-2.5 4.5 2.5 7 0s4.5 2.5 7 0");
  } else if (kind === "valve") {
    path("M9 1.5v4M9 12.5v4M2 5.5l7 3.5-7 3.5zM16 5.5 9 9l7 3.5z");
  }
  return icon;
}

function abox(svg, x, y, w, h, title, opt) {
  opt = opt || {};
  const g = mk("g", { class: "arch-component" }, svg);
  const tip = mk("title", {}, g);
  tip.textContent = opt.help ? `${title}: ${opt.help}` : title || "Process component";
  mk("rect", { x, y, width: w, height: h, rx: 6, fill: opt.fill || AC.box,
    stroke: opt.target ? AC.tgt : (opt.stroke || AC.mute),
    "stroke-width": opt.target ? 1.6 : 1, filter: "url(#arch-card-shadow)",
    "stroke-dasharray": opt.target ? "5 3" : (opt.dash || "") }, g);
  if (opt.icon) archGlyph(g, x + 8, y + 5, opt.icon, opt.iconColor || opt.stroke);
  if (title) txt(g, x + (opt.icon ? 29 : 8), y + 15, title, { fill: opt.titleFill || AC.ink, "font-size": 10,
    "font-weight": 700, "letter-spacing": ".05em" });
  if (opt.tags) attackTags(g, x + w - 5, y + 4, opt.tags);
  if (opt.id) ARCH.comp[opt.id] = g;          // D4: handle for live highlighting
  return g;
}

function buildArch() {
  const svg = document.getElementById("archSvg");
  if (!svg) return;
  svg.innerHTML = "";
  const R = ARCH.refs = {};
  ARCH.comp = {};
  ARCH.absent = [];                           // things NOT deployed on GRAND DAM
  const lv = (p, x, y, key, o) => (R[key] = txt(p, x, y, "—",
    Object.assign({ fill: AC.ink, "font-size": 10.5, class: "mono" }, o || {})));
  const line = (pts, o) => mk("polyline", Object.assign({ points: pts, fill: "none",
    stroke: AC.mute, "stroke-width": 1.2 }, o || {}), svg);

  const defs = mk("defs", {}, svg);
  const shadow = mk("filter", { id: "arch-card-shadow", x: "-15%", y: "-15%",
    width: "130%", height: "140%" }, defs);
  mk("feDropShadow", { dx: 0, dy: 2, stdDeviation: 2, "flood-color": "#000",
    "flood-opacity": ".22" }, shadow);
  const mkr = mk("marker", { id: "arrW", viewBox: "0 0 8 8", refX: 7, refY: 4,
    markerWidth: 7, markerHeight: 7, orient: "auto" }, defs);
  mk("path", { d: "M0 0 L8 4 L0 8 z", fill: AC.water }, mkr);

  /* --- Purdue bands --- */
  const bands = [["L3", "Monitoring, SOC", 8, 78, "rgba(62,96,118,.06)"],
    ["L2", "Supervisory", 86, 186, "rgba(27,33,39,.03)"],
    ["L1", "CONTROL", 214, 308, "rgba(178,106,0,.06)"],
    ["L0", "Field, process", 322, 634, "rgba(62,96,118,.06)"]];
  for (const [lvl, name, y0, y1, fill] of bands) {
    mk("rect", { x: 4, y: y0, width: 952, height: y1 - y0, fill,
      stroke: AC.line }, svg);
    txt(svg, 14, y0 + 22, lvl, { fill: AC.ink, "font-size": 16, "font-weight": 700 });
    txt(svg, 14, y0 + 36, name, { fill: AC.mute, "font-size": 8, "letter-spacing": ".06em" });
  }

  /* --- IEC 62443 zones --- */
  mk("rect", { x: 104, y: 84, width: 600, height: 552, fill: "none", stroke: AC.line,
    "stroke-dasharray": "2 4" }, svg);
  txt(svg, 110, 96, "Control zone (L0 to L2)", { fill: AC.mute, "font-size": 8,
    "letter-spacing": ".1em" });
  mk("rect", { x: 716, y: 84, width: 236, height: 552, fill: "rgba(62,96,118,.08)",
    stroke: AC.safe, "stroke-dasharray": "6 4", opacity: .8 }, svg);
  txt(svg, 724, 96, "Safety zone, isolated", { fill: AC.safe, "font-size": 8,
    "letter-spacing": ".1em" });

  /* --- live source / status (L3, right) --- */
  R.srcLbl = txt(svg, 944, 30, "Showing HIGH DAM (defended)", { "text-anchor": "end", "font-size": 9,
    "letter-spacing": ".06em" });
  R.status = txt(svg, 944, 46, "● waiting for stream", { "text-anchor": "end",
    "font-size": 9.5, fill: AC.mute });
  txt(svg, 944, 62, "regs 0–13 @ :5020 · S1 @ :5021", { "text-anchor": "end",
    "font-size": 8.5, fill: AC.mute, class: "mono" });

  /* --- L3: monitoring (taps the control conduit) --- */
  let g = abox(svg, 120, 16, 180, 54, "Modbus write IDS", { id: "ids", icon: "shield",
    help: "Passive sensor of Modbus/TCP writes on the control conduit. It detects and alerts; it does not block traffic." });
  ARCH.absent.push(g);
  txt(g, 128, 47, "passive sniff of :5020 writes");
  txt(g, 128, 61, "detect & alert (FR6) · not a barrier", { fill: AC.mute, "font-size": 8.5 });
  g = abox(svg, 320, 16, 180, 54, "Physics detector", { id: "pd", icon: "sensor",
    help: "Compares process-model expectations with the reported level and raises divergence alerts." });
  ARCH.absent.push(g);
  txt(g, 328, 47, "plant model vs reported level");
  txt(g, 328, 61, "flags a falsified view (FR3)", { fill: AC.mute, "font-size": 8.5 });
  g = abox(svg, 520, 16, 170, 54, "SOC dashboard", { icon: "display",
    help: "This dashboard reads live process registers, the isolated SIS channel, and detector logs." });
  txt(g, 528, 47, "this page · polls :5020/:5021");
  txt(g, 528, 61, "+ tails detector logs", { fill: AC.mute, "font-size": 8.5 });
  const tap = { stroke: AC.mute, "stroke-dasharray": "3 3" };
  for (const x of [210, 410, 605]) line(`${x},70 ${x},80`, tap);
  line("210,80 605,80", tap);
  line("415,80 415,200", tap);
  txt(svg, 421, 186, "passive tap / reads", { fill: AC.mute, "font-size": 8.5 });

  /* --- L2: supervisory --- */
  g = abox(svg, 120, 104, 210, 74, "HMI, SCADA", { target: true, tags: ["T0832"], id: "hmi",
    icon: "display", help: "The operator-facing level is reported in writable register 5; true level is measured separately in register 0." });
  txt(g, 128, 132, "operator view = reg 5 (reported level)");
  txt(g, 128, 156, "displays:", { fill: AC.mute });
  R.hmiRep = lv(g, 174, 157, "hmiRep", { "font-size": 15, "font-weight": 700 });
  txt(g, 128, 172, "not the sensor — reg 5 is writable", { fill: AC.mute, "font-size": 8.5 });
  line("310,178 310,200", { stroke: AC.ctrl, "stroke-width": 2 });

  g = abox(svg, 500, 106, 190, 70, "Control-network host", { dash: "4 3", id: "attacker",
    icon: "host", help: "Attacks shown here are issued from the control network to dam-control registers; no workstation-level telemetry is modeled." });
  txt(g, 508, 132, "any host can read/write :5020");
  txt(g, 508, 147, "no authentication (FR1/FR2 gap)", { fill: AC.mute, "font-size": 8.5 });
  R.atkSrc = txt(g, 508, 165, "= attacker's reach", { fill: AC.tgt, "font-size": 9 });
  ARCH.comp.atkLine = line("595,176 595,200", { stroke: AC.tgt, "stroke-width": 1.4,
    "stroke-dasharray": "4 3" });
  // D4 misdirection markers (shown only during a real view-manipulation episode)
  R.markOp = mk("g", { class: "arch-mark", visibility: "hidden" }, svg);
  txt(R.markOp, 336, 122, "◀ Operator is", { fill: AC.ok, "font-size": 8.5, "font-weight": 700 });
  txt(R.markOp, 336, 134, "looking here", { fill: AC.ok, "font-size": 8.5, "font-weight": 700 });
  R.markOpVal = txt(R.markOp, 336, 147, "(benign)", { fill: AC.ok, "font-size": 8.5 });

  /* --- control conduit (Modbus/TCP :5020) --- */
  ARCH.comp.conduit = mk("line", { x1: 112, y1: 200, x2: 700, y2: 200, stroke: AC.ctrl,
    "stroke-width": 3.5 }, svg);
  txt(svg, 160, 211, "Control conduit: Modbus/TCP :5020, unauthenticated, cleartext, flat",
    { fill: AC.dim, "font-size": 8.5, "letter-spacing": ".04em" });
  // isolation point: no route from the control conduit to the safety zone
  mk("path", { d: "M705 195 L715 205 M715 195 L705 205", stroke: AC.tgt, "stroke-width": 2 }, svg);
  txt(svg, 700, 194, "no route", { fill: AC.tgt, "font-size": 8, "text-anchor": "end" });

  /* --- L1: PLC (BPCS) --- */
  abox(svg, 120, 220, 570, 82, "PLC — BPCS level control (hysteresis)", { id: "plc",
    icon: "plc", help: "The basic process control system reads the operating band and commands the pump and spillway gate." });
  line("140,200 140,220", { stroke: AC.ctrl, "stroke-width": 2 });
  g = abox(svg, 132, 240, 190, 56, "Setpoints", { target: true, tags: ["T0831", "T0836"], id: "setpoints" });
  txt(g, 140, 271, "reg 3 low · reg 4 high (band)");
  R.sp = lv(g, 140, 289, "sp");
  g = abox(svg, 332, 240, 170, 56, "Outputs", { target: true, tags: ["T0831", "T0836"], id: "outputs" });
  txt(g, 340, 271, "reg 1 pump · reg 2 gate cmd");
  R.out = lv(g, 340, 289, "out");
  g = abox(svg, 512, 240, 170, 56, "Safety trip, reg 6", { target: true, tags: ["T0836"], id: "trip" });
  txt(g, 520, 271, "BPCS interlock · defeatable");
  R.trip = lv(g, 520, 289, "trip", { "font-weight": 700 });

  /* --- independent SIS (L1–L2, safety zone) --- */
  const SG = mk("g", {}, svg);               // safety zone contents (absent on GRAND)
  ARCH.absent.push(SG);
  g = abox(SG, 730, 104, 208, 198, "Independent SIS", { stroke: AC.safe, titleFill: AC.safe,
    icon: "shield", iconColor: AC.safe,
    help: "A logically separate software safety process with its own sensor path and isolated loopback channel; this is not certified physical SIL independence." });
  txt(g, 738, 134, "defense/sis.py · spans L1–L2");
  txt(g, 738, 152, "own true-level feed (S0)");
  txt(g, 738, 168, "trips relief at ≥ 90 % (S1)");
  txt(g, 738, 190, "state:", { fill: AC.mute });
  R.sis = lv(g, 772, 191, "sis", { "font-weight": 700, "font-size": 12 });
  txt(g, 738, 222, "unreachable from :5020 (FR5)", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 738, 236, "so reg-6 modify (T0836) can't", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 738, 250, "disable it — BPCS ≠ SIS", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 738, 264, "(IEC 61511 / ISA 84)", { fill: AC.mute, "font-size": 8.5 });

  /* --- safety conduit (:5021) --- */
  mk("polyline", { points: "834,302 834,450", fill: "none", stroke: AC.safe, "stroke-width": 3 }, SG);
  mk("polyline", { points: "770,380 834,380", fill: "none", stroke: AC.safe, "stroke-width": 3 }, SG);
  txt(SG, 842, 410, "Safety conduit", { fill: AC.safe, "font-size": 8.5, "letter-spacing": ".06em" });
  txt(SG, 842, 422, ":5021 · isolated", { fill: AC.safe, "font-size": 8.5 });
  txt(SG, 842, 434, "loopback", { fill: AC.safe, "font-size": 8.5 });

  /* --- L0: field / process (control zone) --- */
  // river intake
  g = abox(svg, 120, 440, 124, 62, "River intake", { icon: "river",
    help: "Catchment inflow measurement in read-only register 7." });
  txt(g, 128, 470, "catchment · reg 7", { fill: AC.mute, "font-size": 8.5 });
  R.river = lv(g, 128, 490, "river");
  line(`244,470 ${RES.x - 2},470`, { stroke: AC.water, "stroke-width": 3, "marker-end": "url(#arrW)" });
  // auxiliary pump
  mk("circle", { cx: 190, cy: 380, r: 10, fill: AC.box, stroke: AC.mute, "stroke-width": 1.5 }, svg);
  R.pumpC = svg.lastChild;
  txt(svg, 190, 403, "Aux pump, reg 1", { "text-anchor": "middle", "font-size": 8.5 });
  R.pump = lv(svg, 190, 416, "pump", { "text-anchor": "middle", "font-size": 9.5 });
  line(`200,380 ${RES.x - 2},380`, { stroke: AC.water, "stroke-width": 2, "marker-end": "url(#arrW)" });
  line("190,370 190,302", {});               // field wiring to PLC

  // reservoir
  mk("rect", { x: RES.x, y: resY(TH.band_high), width: RES.w,
    height: resY(TH.band_low) - resY(TH.band_high), fill: "rgba(62,96,118,.06)" }, svg);
  R.water = mk("rect", { x: RES.x + 1, y: resY(0), width: RES.w - 2, height: 0, fill: AC.water }, svg);
  mk("rect", { x: RES.x, y: RES.y, width: RES.w, height: RES.h, fill: "none", stroke: cssv("--line"),
    "stroke-width": 2 }, svg);
  for (const [lvl, col, lab, dash] of [[TH.danger, AC.warn, "DANGER " + TH.danger, "3 3"],
                                       [TH.spill, AC.tgt, "SPILL " + TH.spill, ""]]) {
    mk("line", { x1: RES.x, y1: resY(lvl), x2: RES.x + RES.w, y2: resY(lvl), stroke: col,
      "stroke-width": 1.2, "stroke-dasharray": dash }, svg);
    txt(svg, RES.x + RES.w - 4, resY(lvl) + 9, lab, { fill: col, "font-size": 7.5,
      "text-anchor": "end" });
  }
  txt(svg, RES.x + RES.w / 2, RES.y + 50, "Reservoir", { "text-anchor": "middle",
    fill: AC.ink, "font-size": 10, "font-weight": 700, "letter-spacing": ".06em" });
  R.lvl = lv(svg, RES.x + RES.w / 2, RES.y + 70, "lvl", { "text-anchor": "middle",
    "font-size": 16, "font-weight": 700 });
  R.elev = lv(svg, RES.x + RES.w / 2, RES.y + 86, "elev", { "text-anchor": "middle",
    "font-size": 10, fill: AC.ink });
  txt(svg, RES.x + RES.w / 2, RES.y + 98, "true level reg 0 · elev reg 12", {
    "text-anchor": "middle", fill: "#b8c0c7", "font-size": 8 });
  // level transmitter
  mk("circle", { cx: 300, cy: 338, r: 9, fill: AC.box, stroke: AC.dim, "stroke-width": 1.3 }, svg);
  txt(svg, 300, 341, "LT", { "text-anchor": "middle", "font-size": 7.5, fill: AC.ink });
  txt(svg, 314, 341, "level / elev. sensor", { "font-size": 8.5 });
  line("300,329 300,302", {});
  line(`300,347 300,${RES.y}`, { stroke: AC.dim, "stroke-dasharray": "2 2" });
  // physical coupling to the SIS's own sensor (same water, not a network path)
  line(`${RES.x + RES.w - 12},${RES.y} ${RES.x + RES.w - 12},330 760,330 760,370`,
    { stroke: AC.mute, "stroke-dasharray": "1 3", "stroke-width": 1.4 });
  txt(svg, 650, 327, "same water (physical, not a network path)", { fill: AC.mute,
    "font-size": 7.5, "text-anchor": "middle" });

  // spillway channel + gate
  mk("rect", { x: RES.x + RES.w, y: GATE.top, width: 128, height: GATE.h, fill: "#262b30",
    stroke: AC.line }, svg);
  R.chanWater = mk("rect", { x: RES.x + RES.w, y: GATE.top + 2, width: GATE.x - RES.x - RES.w,
    height: GATE.h - 4, fill: AC.water, opacity: .6 }, svg);
  R.outWater = mk("rect", { x: GATE.x + 10, y: GATE.top + 30, width: 560 - GATE.x - 10,
    height: GATE.h - 32, fill: AC.water, opacity: 0 }, svg);
  R.slab = mk("rect", { x: GATE.x, y: GATE.top, width: 10, height: GATE.h, fill: "#9aa3ab",
    stroke: "#c9d0d6" }, svg);
  line(`${GATE.x + 5},436 ${GATE.x + 5},${GATE.top - 8}`, { stroke: AC.dim });
  g = abox(svg, 452, 362, 196, 74, "Spillway gate", { target: true, tags: ["T0831", "T0836"],
    id: "gate" });
  txt(g, 460, 392, "cmd reg 2 · position reg 8 · limits reg 9", { "font-size": 8.5 });
  R.gate = lv(g, 460, 408, "gate");
  R.ls = lv(g, 460, 426, "ls", { "font-size": 9 });
  line("560,362 560,302", {});               // field wiring to PLC
  // downstream
  line(`560,528 690,528`, { stroke: AC.water, "stroke-width": 3, "marker-end": "url(#arrW)" });
  txt(svg, 625, 518, "Downstream", { "text-anchor": "middle", "font-size": 8.5,
    "letter-spacing": ".06em" });
  R.outflow = lv(svg, 625, 546, "outflow", { "text-anchor": "middle", "font-size": 9.5 });
  txt(svg, 625, 558, "total outflow · reg 13", { "text-anchor": "middle", fill: AC.mute,
    "font-size": 8 });

  // turbine + generator
  line(`350,${RES.y + RES.h} 350,600 418,600`, { stroke: AC.water, "stroke-width": 3 });
  mk("circle", { cx: 432, cy: 600, r: 14, fill: AC.box, stroke: AC.dim, "stroke-width": 1.5 }, svg);
  txt(svg, 432, 604, "T", { "text-anchor": "middle", fill: AC.ink, "font-size": 10, "font-weight": 700 });
  line("446,600 462,600", { stroke: AC.dim, "stroke-width": 3 });
  mk("rect", { x: 462, y: 588, width: 24, height: 24, rx: 12, fill: AC.box, stroke: AC.dim,
    "stroke-width": 1.5 }, svg);
  txt(svg, 474, 604, "G", { "text-anchor": "middle", fill: AC.ink, "font-size": 10, "font-weight": 700 });
  txt(svg, 496, 594, "Turbine and generator, reg 10 and 11", { "font-size": 8.5 });
  R.gen = lv(svg, 496, 610, "gen");
  txt(svg, 496, 624, "trips to 0 MW at ≥ DANGER or spill", { fill: AC.mute, "font-size": 8 });

  /* --- L0: safety zone field devices --- */
  mk("circle", { cx: 760, cy: 380, r: 10, fill: AC.box, stroke: AC.safe, "stroke-width": 1.5 }, SG);
  txt(SG, 760, 383, "LT", { "text-anchor": "middle", fill: AC.safe, "font-size": 7.5 });
  txt(SG, 744, 404, "SIS level sensor (S0)", { fill: AC.safe, "font-size": 8.5 });
  g = abox(SG, 740, 450, 196, 74, "Emergency relief", { stroke: AC.safe, titleFill: AC.safe,
    icon: "valve", iconColor: AC.safe,
    help: "SIS-driven final element shown as open only when the live SIS trip signal is active." });
  txt(g, 748, 478, "safety final element · SIS-driven");
  R.relief = lv(g, 748, 500, "relief", { "font-weight": 700 });
  txt(g, 748, 516, "discharges the reservoir on trip", { fill: AC.mute, "font-size": 8.5 });

  // GRAND DAM overlay: same plant, defenses not deployed
  R.absentLbl = mk("g", { visibility: "hidden" }, svg);
  mk("rect", { x: 744, y: 168, width: 180, height: 76, rx: 3, fill: "#272c31",
    stroke: AC.mute }, R.absentLbl);
  for (const [i, t] of ["Not deployed", "ON GRAND DAM", "no SIS · no relief", "no IDS · no Physics Detector"].entries())
    txt(R.absentLbl, 834, 190 + i * 16, t, { "text-anchor": "middle", fill: AC.ink,
      "font-size": i < 2 ? 12 : 9.5, "font-weight": i < 2 ? 700 : 400 });

  // the real incident marker (beside the reservoir)
  R.markReal = mk("g", { class: "arch-mark", visibility: "hidden" }, svg);
  txt(R.markReal, 256, 530, "Real incident ▶", { "text-anchor": "end", fill: AC.tgt,
    "font-size": 10, "font-weight": 700 });
  R.markRealVal = txt(R.markReal, 256, 544, "true level rising", { "text-anchor": "end",
    fill: AC.tgt, "font-size": 8.5 });
}

function updateArch(s) {
  const R = ARCH.refs;
  if (!R.lvl) return;
  const on = !!s && s.online !== false && s.true !== undefined;
  const has = v => on && v !== undefined && v !== null;
  const num = (v, d, u) => has(v) ? v.toFixed(d) + u : "—";
  const set = (el, t, fill) => { el.textContent = t; el.setAttribute("fill", fill || AC.ink); };

  set(R.status, on ? "● live" : "● HIGH DAM offline", on ? AC.ok : AC.tgt);

  const lvl = on ? s.true : 0;
  R.water.setAttribute("y", resY(lvl));
  R.water.setAttribute("height", Math.max(0, RES.y + RES.h - resY(lvl)));
  R.water.setAttribute("fill", on ? waterColor(lvl) : AC.box);
  set(R.lvl, num(s && s.true, 1, " %"));   // ink on the water; the fill colour carries the alarm
  set(R.elev, has(s && s.elev_m) ? s.elev_m.toFixed(1) + " m elev." : "—");

  // operator view: highlight when it disagrees with the true level (the T0832 effect)
  const lie = on && Math.abs(s.true - s.reported) >= 5;
  set(R.hmiRep, num(s && s.reported, 1, " %"), lie ? AC.warn : AC.ink);

  set(R.sp, on ? `low ${s.sp_low.toFixed(1)} %  high ${s.sp_high.toFixed(1)} %` : "—");
  set(R.out, on ? `pump ${s.pump ? "ON" : "off"} · gate ${s.gate} %` : "—");
  if (!on) set(R.trip, "—");
  else if (s.inhibit) set(R.trip, "INHIBITED", AC.tgt);
  else set(R.trip, "ARMED", AC.ok);

  if (!has(s && s.sis_trip)) { set(R.sis, "no data", AC.mute); set(R.relief, "—", AC.mute); }
  else if (s.sis_trip) { set(R.sis, "TRIPPED", AC.safe); set(R.relief, "OPEN — SIS trip", AC.safe); }
  else { set(R.sis, "ARMED", AC.ok); set(R.relief, "closed (standby)", AC.dim); }

  set(R.river, num(s && s.river, 1, " m³/s"));
  R.pumpC.setAttribute("fill", on && s.pump ? AC.safe : AC.box);
  set(R.pump, on ? (s.pump ? "ON" : "off") : "—", on && s.pump ? AC.safe : AC.dim);

  // spillway gate: slab lifts by the measured position feedback (reg 8)
  const pos = has(s && s.gate_fb) ? s.gate_fb : 0;
  R.slab.setAttribute("y", GATE.top - (pos / 100) * (GATE.h - 6));
  R.outWater.setAttribute("opacity", pos > 0 ? .6 : 0);
  set(R.gate, on ? `cmd ${s.gate} %  ·  pos ${has(s.gate_fb) ? s.gate_fb + " %" : "—"}` : "—");
  if (has(s && s.limits)) {
    const c = s.limits & 1, o = s.limits & 2;
    set(R.ls, `LS-CLOSED ${c ? "●" : "○"}   LS-OPEN ${o ? "●" : "○"}`, AC.ink);
  } else set(R.ls, "limit switches —", AC.mute);
  set(R.outflow, num(s && s.outflow, 1, " m³/s"));
  set(R.gen, on && has(s.turbine) ? `${s.turbine.toFixed(1)} m³/s · ${s.gen_mw.toFixed(1)} MW` : "—",
    on && has(s.gen_mw) && s.gen_mw === 0 ? AC.dim : AC.ink);
}

/* =====================================================================
   D4 — ATTACK-STATE LAYER. Everything below is derived from the snapshot:
   st.attack / st.history  <- the scenario runner's real FIRING/DONE lines
                              (+ the real detector alerts that fell inside them)
   st.<dam>.lie            <- real reg-0 vs reg-5 divergence episodes
   st.pd_last              <- the Physics Detector's real last alert
   ATK below is only a static description of WHICH registers each attack
   script writes (so we know what to highlight) — never a timeline.
   ===================================================================== */
const ATK = {
  "recon": { short: "RECON", label: "Recon — port/unit/register-map discovery + process-state reads (read-only)",
    targets: ["conduit", "plc"] },
  "attack1-unauthorized-write": { short: "A1", label: "Unauthorized Write — setpoints + actuators",
    targets: ["setpoints", "outputs", "gate", "conduit"] },
  "attack2-manipulation-of-view": { short: "A2", label: "Manipulation of View — falsified HMI level",
    targets: ["hmi", "outputs", "gate", "conduit"] },
  "attack3-stealth-drift": { short: "A3", label: "Stealth Drift — slow rise behind a frozen HMI",
    targets: ["hmi", "outputs", "gate", "conduit"] },
  "attack4-inhibit-safety": { short: "A4", label: "Modify Parameter (T0836) — PLC safety trip disabled → Loss of Protection",
    targets: ["trip", "outputs", "gate", "conduit"] },
  "attack5-alarm-suppression": { short: "A5", label: "Alarm Suppression (T0878) — danger alarm held dark while the level truly rises",
    targets: ["hmi", "outputs", "gate", "conduit"] },
};
const DAMNAME = { high: "HIGH DAM", grand: "GRAND DAM" };
const DET_ON = { high: ["Honeypot", "IDS", "Physics Detector", "SIS"], grand: [] };   // what is deployed
function atkInfo(name) {
  for (const k in ATK) if (name && name.startsWith(k)) return ATK[k];
  return { short: name || "?", label: name || "?", targets: [] };
}
const hms = t => new Date(t * 1000).toLocaleTimeString("en-GB", { hour12: false });
const RATE = { high: [], grand: [] };       // (t, true level) for the rise-rate estimate

function updateAttackLayer(st) {
  const now = st.t || Date.now() / 1000;
  for (const k of ["high", "grand"]) {
    const d = st[k];
    if (d && d.true !== undefined && d.online !== false) {
      RATE[k].push([now, d.true]);
      while (RATE[k].length && now - RATE[k][0][0] > 3) RATE[k].shift();
    }
  }
  updateStrip(st, now);
  updateOpsTargets(st);
  updateDeception(st, now);
  // architecture view follows the attacked dam; HIGH otherwise
  const a = st.attack;
  const dam = a && a.target === "grand" ? "grand" : "high";
  updateArch(st[dam]);
  updateArchAttack(st, dam);
  updateGrid(st, now);
  updateRedBlue(st, now);
}

function riseRate(k) {
  const b = RATE[k];
  if (b.length < 3) return null;
  const [t0, v0] = b[0], [t1, v1] = b[b.length - 1];
  return t1 - t0 > 0.5 ? (v1 - v0) / (t1 - t0) : null;
}

/* ---------- 1. status strip ---------- */
function detSummary(rec) {
  const deployed = DET_ON[rec.target] || [];
  if (!deployed.length) return `<span class="none">no detectors on ${DAMNAME[rec.target] || rec.target}</span> — unseen`;
  const parts = Object.entries(rec.alerts || {}).map(([src, n]) =>
    `<span class="ok">${src} ✓</span> ${n} · first @ +${rec.first_alert[src]}s`);
  if (parts.length) return parts.join("<br>");
  return rec.stopped ? `<span class="none">no detector alert</span> in window`
                     : `awaiting detection…`;
}

function updateStrip(st, now) {
  const strip = document.getElementById("atkStrip");
  const a = st.attack;
  const nameEl = document.getElementById("atkName"), techEl = document.getElementById("atkTechs");
  const meta = document.getElementById("atkMeta"), det = document.getElementById("atkDet");
  if (a) {
    const info = atkInfo(a.name);
    strip.className = "atk-live";
    document.getElementById("atkState").textContent = "ATTACK ACTIVE";
    nameEl.textContent = `${info.short} · ${info.label}`;
    techEl.innerHTML = (a.techniques || []).map(t => `<span class="atk-tid">${t}</span>`).join("");
    const seen = (a.observed_src || []).length
      ? ` <b>(seen by IDS: ${a.observed_src.join(", ")})</b>` : "";
    meta.innerHTML = `target <b>${DAMNAME[a.target] || a.target}</b> · source <b>${a.src || "?"}</b>${seen}`
      + ` · started <b>${a.started_hms}</b> · running <b>${Math.max(0, now - a.started).toFixed(0)} s</b>`;
    det.innerHTML = detSummary(a);
  } else {
    strip.className = "atk-idle";
    document.getElementById("atkState").textContent = "NO ACTIVE ATTACK";
    techEl.innerHTML = "";
    const last = (st.history || [])[0];
    if (last) {
      const info = atkInfo(last.name);
      nameEl.textContent = `last: ${info.short} · ${info.label}`;
      meta.innerHTML = `target <b>${DAMNAME[last.target] || last.target}</b> · source <b>${last.src || "?"}</b>`
        + ` · started <b>${last.started_hms}</b> · stopped <b>${last.stopped_hms}</b>`
        + ` (${(last.stopped - last.started).toFixed(1)} s)`
        + (st.restore ? ` · plant restored by EWS ${st.restore.by} at <b>${st.restore.hms}</b>` : "");
      det.innerHTML = detSummary(last);
    } else {
      nameEl.textContent = "no attack seen yet this session";
      meta.textContent = "";
      det.textContent = "";
    }
  }
  // timeline of real launches (newest first)
  const hist = document.getElementById("atkHist");
  hist.innerHTML = (st.history || []).slice(0, 7).map(r => {
    const i = atkInfo(r.name);
    const anyDet = Object.keys(r.alerts || {}).length > 0;
    const mark = (DET_ON[r.target] || []).length
      ? (anyDet ? `<span class="hd">✓</span>` : `<span class="hm">✗</span>`)
      : `<span class="hm">∅</span>`;
    return `<span class="hist-chip" title="${r.name} → ${r.target} ${r.started_hms}–${r.stopped_hms}">`
      + `${i.short}${r.target === "grand" ? "·G" : ""} ${r.started_hms}–${(r.stopped_hms || "").slice(3)} ${mark}</span>`;
  }).join("");
}

/* ---------- 2a. operations-view target highlighting ---------- */
function updateOpsTargets(st) {
  const a = st.attack;
  for (const k of ["high", "grand"]) {
    const p = panels[k]; if (!p) continue;
    const el = p.el;
    const hit = a && a.target === k;
    const tg = hit ? atkInfo(a.name).targets : [];
    el.classList.toggle("under-attack", !!hit);
    const chip = el.querySelector(".dam-atk");
    if (hit) {
      const info = atkInfo(a.name);
      const nAl = Object.values(a.alerts || {}).reduce((x, y) => x + y, 0);
      const det = !(DET_ON[k] || []).length ? "undetected (no IDS)"
        : (nAl ? `detected (${Object.keys(a.alerts).join(" + ")})` : "awaiting detection");
      chip.textContent = `UNDER ATTACK · ${info.short} ${(a.techniques || []).join("/")} · ${det}`;
    }
    chip.classList.toggle("hidden", !hit);
    const on = (sel, flag) => el.querySelectorAll(sel).forEach(n => n.classList.toggle("tgt-pulse", flag));
    on(".rep-v", tg.includes("hmi"));
    on(".act-pump", tg.includes("outputs"));
    on(".act-gate", tg.includes("outputs") || tg.includes("gate"));
    on(".act-sp", tg.includes("setpoints"));
    on(".act-safety", tg.includes("trip"));
    on(".mimic-panel", tg.includes("gate"));
  }
}

/* ---------- 2b. architecture-view target highlighting ---------- */
function updateArchAttack(st, dam) {
  const R = ARCH.refs, C = ARCH.comp;
  if (!R.lvl) return;
  const a = st.attack;
  const tg = a ? atkInfo(a.name).targets : [];
  for (const id of ["hmi", "setpoints", "outputs", "trip", "gate", "plc", "attacker"])
    if (C[id]) C[id].classList.toggle("arch-hot", tg.includes(id) || (id === "attacker" && !!a));
  C.conduit.classList.toggle("arch-hot-line", tg.includes("conduit"));
  C.atkLine.classList.toggle("arch-hot-line", !!a);
  R.atkSrc.textContent = a ? `ACTIVE: ${atkInfo(a.name).short} from ${a.src || "?"}` : "= attacker's reach";
  R.atkSrc.setAttribute("font-weight", a ? 700 : 400);
  // which dam is drawn; on GRAND the defenses simply aren't there
  const g = dam === "grand";
  R.srcLbl.textContent = g ? "Showing GRAND DAM (undefended twin)" : "Showing HIGH DAM (defended)";
  R.srcLbl.setAttribute("fill", g ? AC.tgt : AC.dim);
  for (const n of ARCH.absent) n.classList.toggle("arch-absent", g);
  R.absentLbl.setAttribute("visibility", g ? "visible" : "hidden");
  // misdirection markers from the real reg-0 / reg-5 episode
  const d = st[dam];
  const lie = d && d.lie && d.lie.active;
  R.markOp.setAttribute("visibility", lie ? "visible" : "hidden");
  R.markReal.setAttribute("visibility", lie ? "visible" : "hidden");
  if (lie) {
    R.markOpVal.textContent = `sees ${d.reported.toFixed(1)} % (benign)`;
    R.markRealVal.textContent = `true ${d.true.toFixed(1)} % — rising`;
  }
}

/* ---------- 3. deception / misdirection monitor ---------- */
function miniTank(svg, lvl, fill, showDanger) {
  svg.innerHTML = "";
  const y = v => 116 - (Math.max(0, Math.min(100, v)) / 100) * 112;
  mk("rect", { x: 8, y: y(TH.band_high), width: 44, height: y(TH.band_low) - y(TH.band_high),
    fill: "rgba(62,96,118,.09)" }, svg);
  mk("rect", { x: 9, y: y(lvl), width: 42, height: 116 - y(lvl), fill }, svg);
  mk("rect", { x: 8, y: 4, width: 44, height: 112, fill: "none", stroke: cssv("--line"), "stroke-width": 1.5 }, svg);
  if (showDanger) {
    mk("line", { x1: 4, y1: y(TH.danger), x2: 56, y2: y(TH.danger), stroke: AC.warn,
      "stroke-dasharray": "3 2", "stroke-width": 1.2 }, svg);
    mk("line", { x1: 4, y1: y(TH.spill), x2: 56, y2: y(TH.spill), stroke: AC.tgt, "stroke-width": 1.2 }, svg);
  }
}
function spark(svg, arr, color) {
  svg.innerHTML = "";
  const pts = arr.slice(-60);
  if (pts.length < 2) return;
  const yy = v => 40 - (Math.max(0, Math.min(100, v)) / 100) * 40;
  mk("line", { x1: 0, y1: yy(TH.danger), x2: 200, y2: yy(TH.danger), stroke: AC.warn,
    "stroke-dasharray": "3 3", "stroke-width": .8, opacity: .6 }, svg);
  mk("polyline", { points: pts.map((v, i) => `${(i / 59) * 200},${yy(v)}`).join(" "), fill: "none",
    stroke: color, "stroke-width": 1.8 }, svg);
}

function updateDeception(st, now) {
  const box = document.getElementById("decep");
  const body = document.getElementById("decepBody"), quiet = document.getElementById("decepQuiet");
  const chip = document.getElementById("decepState");
  const a = st.attack;
  // which dam: a live lie wins; else the dam a T0832 attack is firing at
  let k = ["high", "grand"].find(x => st[x] && st[x].lie && st[x].lie.active);
  const t0832 = a && (a.techniques || []).includes("T0832");
  if (!k && t0832) k = a.target;
  if (!k) {
    box.className = "decep quiet";
    body.classList.add("hidden"); quiet.classList.remove("hidden");
    chip.className = "chip chip-ok"; chip.textContent = "operator view = sensor";
    const gaps = ["high", "grand"].filter(x => st[x] && st[x].lie)
      .map(x => `${DAMNAME[x]} gap ${st[x].lie.gap.toFixed(1)} %`).join(" · ");
    let last = "";
    for (const x of ["high", "grand"]) {
      const ep = st[x] && st[x].lie;
      if (ep && ep.ended && (!last || ep.ended > last.ended)) last = Object.assign({ dam: x }, ep);
    }
    quiet.innerHTML = `No view manipulation: the HMI (reg 5) matches the physical sensor (reg 0) — ${gaps || "no data"}.`
      + (last ? ` &nbsp;<b>Last episode</b> on ${DAMNAME[last.dam]} at ${hms(last.started)}: operator was shown`
        + ` ${last.rep_start.toFixed(1)} % while the true level reached ${last.true_peak.toFixed(1)} %`
        + ` (peak lie ${last.gap_peak >= 0 ? "+" : ""}${last.gap_peak.toFixed(1)} %, ${(last.ended - last.started).toFixed(1)} s).` : "");
    return;
  }
  const d = st[k], ep = d.lie || {};
  box.className = "decep live";
  body.classList.remove("hidden"); quiet.classList.add("hidden");
  chip.className = "chip chip-crit";
  chip.textContent = ep.active ? `LIVE · ${DAMNAME[k]} operator is being deceived`
                               : `${atkInfo(a.name).short} firing on ${DAMNAME[k]} — watching reg 5 vs reg 0`;

  // operator side — what the HMI shows (looks benign)
  document.getElementById("dOpVal").textContent = d.reported.toFixed(1) + " %";
  const opSt = document.getElementById("dOpStat");
  const opBenign = d.reported < TH.band_high;
  opSt.textContent = opBenign ? "In band, looks normal" : "HIGH (per HMI)";
  opSt.style.color = opBenign ? "var(--normal)" : "var(--warn)";
  miniTank(document.getElementById("dTankOp"), d.reported, AC.water, false);
  spark(document.getElementById("dOpSpark"), panels[k].hist.rep, AC.ok);

  // reality side — the true level and where it is heading
  document.getElementById("dRealVal").textContent = d.true.toFixed(1) + " %";
  const r = riseRate(k);
  let stat;
  if (d.true >= TH.spill) stat = "SPILL — reservoir overtopped";
  else if (d.true >= TH.danger) stat = `ABOVE DANGER (${TH.danger} %)` + (k === "high" && d.sis_trip ? " · SIS tripped" : "");
  else if (r !== null && r > 0.05) stat = `rising ${r.toFixed(1)} %/s · DANGER in ~${((TH.danger - d.true) / r).toFixed(0)} s`;
  else stat = r !== null ? `${r >= 0 ? "+" : ""}${r.toFixed(1)} %/s` : "—";
  document.getElementById("dRealStat").textContent = stat;
  document.getElementById("dRealStat").style.color = "var(--crit)";
  miniTank(document.getElementById("dTankReal"), d.true, waterColor(d.true), true);
  spark(document.getElementById("dRealSpark"), panels[k].hist.tru, AC.tgt);

  // the lie itself + the evidence
  const gap = d.true - d.reported;
  document.getElementById("dGap").textContent = `${gap >= 0 ? "+" : ""}${gap.toFixed(1)} %`;
  const frozen = ep.active && Math.abs(d.reported - ep.rep_start) < 0.6;
  const peak = ep.active && ep.gap_peak !== undefined
    ? ` Peak lie this episode <b>${ep.gap_peak >= 0 ? "+" : ""}${ep.gap_peak.toFixed(1)} %</b>.` : "";
  const flicker = ep.active && Math.abs(gap) < 3
    ? ` <i>(this instant reg 5 = reg 0: the PLC re-mirrors reg 5 each scan, so the display flickers back between attacker writes)</i>` : "";
  document.getElementById("dMech").innerHTML = ep.active
    ? `Attacker writes to <b>reg 5</b> keep the HMI ${frozen ? `frozen at <b>${ep.rep_start.toFixed(1)} %</b>` : "falsified"}`
      + ` while reg 0 (true) climbs — for <b>${(now - ep.started).toFixed(1)} s</b> so far.${peak}${flicker}`
      + ` Operator attention is on a calm screen; the incident is in the reservoir.`
    : `Attack is firing; reg 5 still tracks reg 0 (gap ${gap.toFixed(1)} %).`;
  const pd = document.getElementById("dPd");
  if (!(DET_ON[k] || []).includes("Physics Detector")) {
    pd.className = "decep-ev blind";
    pd.innerHTML = `<b>No Physics Detector on ${DAMNAME[k]}</b> — nothing compares the HMI with physics; this lie goes unnoticed.`;
  } else {
    const p = st.pd_last;
    const since = ep.started || (a && a.started) || now;
    if (p && p.rx >= since - 1) {
      const lat = a && a.first_alert && a.first_alert["Physics Detector"];
      pd.className = "decep-ev hit";
      pd.innerHTML = `<b>Physics detector alert ${p.ts}</b>${lat !== undefined ? ` — first alert +${lat} s after the attack began` : ""}`
        + `<br>${escapeHtml(p.text)}`;
    } else {
      pd.className = "decep-ev";
      pd.innerHTML = `<b>Physics Detector</b>: watching — no divergence alert yet.`;
    }
  }
  const nIds = a && a.alerts ? (a.alerts.IDS || 0) : 0;
  document.getElementById("dIds").textContent = nIds
    ? `IDS: ${nIds} write-alert events — it sees writes (incl. reg 5) but not that the display is false.`
    : ((DET_ON[k] || []).includes("IDS") ? "IDS: no write alerts in this window (yet)." : "");
}

/* =====================================================================
   E — GRID IMPACT. Fictional SVG topology; live colors and labels are
   derived only from each dam's real aggregate SSE snapshot.
   ===================================================================== */
const GRID = { refs: {}, sel: null, lastSt: null, ready: false };
const RING_DELAY = [0, 2, 4, 6];
const GRID_DAMS = {
  high: {
    name: "HIGH DAM", territory: "UPPER TERRITORY",
    role: "defended · IDS + Physics Detector + independent SIS",
    wallY: 470, powerhouseX: 754,
    towns: ["Morrask", "Ilvane", "Tessering", "Corvalle", "Hethmoor", "Ynwick",
      "Pellavar", "Durnholt", "Sablecrof", "Wenlow", "Ostravel", "Kirrin"],
  },
  grand: {
    name: "GRAND DAM", territory: "LOWER TERRITORY",
    role: "undefended twin · no defenses",
    wallY: 820, powerhouseX: 754,
    towns: ["Varrow", "Kestelby", "Ombrin", "Talvane", "Drevik", "Saelmoor",
      "Quenlow", "Brisel", "Ardune", "Fennick", "Orrowby", "Caldeth"],
  },
};
const GRID_SERVICES = [
  { id: "high-west", dam: "high", name: "UPPER WEST SERVICE", territory: "UPPER TERRITORY",
    station: "Upper West Distribution Station", x: [260, 500], y: [280, 350, 420], cx: 370, cy: 335,
    bounds: "M112 140 C220 104 425 112 648 148 L636 540 C478 566 251 555 112 520 Z", townStart: 0 },
  { id: "high-east", dam: "high", name: "UPPER EAST SERVICE", territory: "UPPER TERRITORY",
    station: "Upper East Distribution Station", x: [900, 1140], y: [280, 350, 420], cx: 1030, cy: 335,
    bounds: "M752 148 C960 110 1178 108 1290 148 L1290 522 C1140 560 914 565 752 540 Z", townStart: 6 },
  { id: "grand-west", dam: "grand", name: "LOWER WEST SERVICE", territory: "LOWER TERRITORY",
    station: "Lower West Distribution Station", x: [260, 500], y: [930, 1000, 1070], cx: 370, cy: 1000,
    bounds: "M118 688 C250 650 456 658 646 693 L635 1140 C452 1172 250 1160 118 1128 Z", townStart: 0 },
  { id: "grand-east", dam: "grand", name: "LOWER EAST SERVICE", territory: "LOWER TERRITORY",
    station: "Lower East Distribution Station", x: [900, 1140], y: [930, 1000, 1070], cx: 1030, cy: 1000,
    bounds: "M754 693 C946 658 1154 653 1282 690 L1282 1128 C1142 1160 944 1170 754 1140 Z", townStart: 6 },
];
const GRID_CLUSTERS = [
  { id: "high-west-1", dam: "high", region: "high-west", name: "UPPER WEST · CLUSTER 01", count: 10, x: 250, y: 205 },
  { id: "high-west-2", dam: "high", region: "high-west", name: "UPPER WEST · CLUSTER 02", count: 10, x: 505, y: 205 },
  { id: "high-east-1", dam: "high", region: "high-east", name: "UPPER EAST · CLUSTER 03", count: 10, x: 895, y: 205 },
  { id: "high-east-2", dam: "high", region: "high-east", name: "UPPER EAST · CLUSTER 04", count: 10, x: 1150, y: 205 },
  { id: "grand-west-1", dam: "grand", region: "grand-west", name: "LOWER WEST · CLUSTER 05", count: 9, x: 250, y: 730 },
  { id: "grand-west-2", dam: "grand", region: "grand-west", name: "LOWER WEST · CLUSTER 06", count: 9, x: 505, y: 730 },
  { id: "grand-east-1", dam: "grand", region: "grand-east", name: "LOWER EAST · CLUSTER 07", count: 9, x: 895, y: 730 },
  { id: "grand-east-2", dam: "grand", region: "grand-east", name: "LOWER EAST · CLUSTER 08", count: 9, x: 1150, y: 730 },
];

function gridPointString(cx, cy, width, height, seed) {
  const points = [];
  for (let i = 0; i < 8; i++) {
    const angle = -Math.PI / 2 + i * Math.PI / 4;
    const radius = .9 + .08 * Math.sin((seed + 1) * 1.3 + i * 1.8);
    points.push((cx + Math.cos(angle) * width * .5 * radius).toFixed(1) + "," +
      (cy + Math.sin(angle) * height * .5 * radius).toFixed(1));
  }
  return points.join(" ");
}

function gridDistrictMarkup(service, name, localIndex, globalIndex) {
  const col = localIndex % 2, row = Math.floor(localIndex / 2);
  const x = service.x[col], y = service.y[row];
  const id = service.dam + ":" + globalIndex;
  const aria = name + ", " + service.name + " district; select for live impact details";
  return '<polygon class="grid-district grid-selectable" data-grid-select="district" data-grid-dam="' +
    service.dam + '" data-grid-id="' + id + '" data-grid-region="' + service.id +
    '" data-grid-ring="' + row + '" points="' + gridPointString(x, y, 208, 58, globalIndex) +
    '" tabindex="0" role="button" aria-label="' + escapeHtml(aria) + '"><title>' +
    escapeHtml(name + " · " + service.name + " · ring " + row + " (illustrative)") +
    "</title></polygon><text class=\"grid-district-label\" x=\"" + x + "\" y=\"" + (y + 4) +
    "\" pointer-events=\"none\">" + escapeHtml(name) + "</text>";
}

function gridClusterMarkup(cluster) {
  const x = cluster.x, y = cluster.y, startX = x - 47, startY = y - 2;
  let symbols = "";
  for (let i = 0; i < cluster.count; i++) {
    const gx = startX + (i % 5) * 19, gy = startY + Math.floor(i / 5) * 12;
    symbols += '<g class="grid-workstation-glyph" transform="translate(' + gx + " " + gy +
      ')"><rect x="0" y="0" width="10" height="7" rx="1"/><path d="M3 9h4M5 7v2"/></g>';
  }
  return '<g class="grid-cluster grid-selectable" data-grid-select="cluster" data-grid-dam="' +
    cluster.dam + '" data-grid-id="' + cluster.id + '" data-grid-region="' + cluster.region +
    '" tabindex="0" role="button" aria-label="' + escapeHtml(cluster.name + ", " + cluster.count +
      " static modeled workstations; individual telemetry is not available") + '">' +
    '<title>' + escapeHtml(cluster.name + " · " + cluster.count +
      " static workstation symbols · no individual telemetry") + '</title>' +
    '<rect class="grid-cluster-card" x="' + (x - 69) + '" y="' + (y - 24) +
      '" width="138" height="64" rx="9"/>' +
    '<text class="grid-cluster-name" x="' + x + '" y="' + (y - 10) + '">' +
      escapeHtml(cluster.name.replace(/^.*· /, "")) + ' · ' + cluster.count + '</text>' +
    symbols +
    '<text class="grid-cluster-live" data-grid-cluster-status="' + cluster.id +
      '" x="' + x + '" y="' + (y + 32) + '">DAM AGG · NO DATA</text></g>';
}

function gridDamMarkup(key) {
  const dam = GRID_DAMS[key], y = dam.wallY;
  const reservoir = '<g data-grid-layer="water" aria-hidden="true">' +
    '<path class="grid-reservoir" d="M648 ' + (y - 105) + ' C675 ' + (y - 128) +
    ' 727 ' + (y - 128) + ' 752 ' + (y - 105) + ' L752 ' + (y - 12) +
    ' C725 ' + (y - 1) + ' 674 ' + (y - 1) + ' 648 ' + (y - 12) + ' Z"/>' +
    '<text class="grid-water-label" x="700" y="' + (y - 79) + '">RESERVOIR</text></g>';
  const damGroup = '<g class="grid-dam grid-selectable" data-grid-layer="infrastructure" ' +
    'data-grid-select="dam" data-grid-dam="' + key + '" tabindex="0" role="button" ' +
    'aria-label="' + escapeHtml(dam.name + ", " + dam.territory + "; select for live status") + '">' +
    '<title>' + escapeHtml(dam.name + " · reservoir, spillway, powerhouse · select for live signals") + '</title>' +
    '<rect class="grid-dam-hit-area" x="606" y="' + (y - 152) +
      '" width="220" height="196" fill="transparent"/>' +
    '<text class="grid-dam-name" x="700" y="' + (y - 142) + '">' + dam.name + '</text>' +
    '<text class="grid-dam-role" x="700" y="' + (y - 126) + '">' +
      (key === "high" ? "DEFENDED PLANT" : "UNDEFENDED TWIN") + '</text>' +
    '<path class="grid-dam-wall-shadow" d="M638 ' + y + 'H762"/>' +
    '<path class="grid-dam-wall" d="M638 ' + y + 'H762"/>' +
    '<path class="grid-spillway" d="M660 ' + (y - 7) + 'v14m14-14v14m14-14v14m14-14v14m14-14v14m14-14v14"/>' +
    '<rect class="grid-powerhouse" x="' + dam.powerhouseX + '" y="' + (y - 12) +
      '" width="58" height="25" rx="3"/>' +
    '<path class="grid-powerhouse-roof" d="M' + (dam.powerhouseX - 2) + " " + (y - 12) +
      "l10-9h42l10 9Z\"/>" +
    '<circle class="grid-turbine" cx="' + (dam.powerhouseX + 18) + '" cy="' + y + '" r="6"/>' +
    '<circle class="grid-turbine" cx="' + (dam.powerhouseX + 39) + '" cy="' + y + '" r="6"/>' +
    '<text class="grid-engineering-label" x="700" y="' + (y + 26) + '">SPILLWAY · CONTROLLED RELEASE</text>' +
    '<text class="grid-engineering-label" x="' + (dam.powerhouseX + 29) + '" y="' + (y + 26) + '">POWERHOUSE</text>' +
    '<circle class="grid-dam-state" data-grid-dam-state="' + key + '" cx="700" cy="' + (y - 6) + '" r="4"/>' +
    '</g>';
  return reservoir + damGroup;
}

function gridNetworkMarkup(key) {
  const dam = GRID_DAMS[key], y = dam.wallY;
  const switchX = 860, switchY = y + 20, stationY = y + 44;
  const services = GRID_SERVICES.filter(service => service.dam === key);
  let markup = '<g class="grid-network" data-grid-layer="infrastructure" data-grid-network="' + key + '">' +
    '<path class="grid-transmission" d="M' + (dam.powerhouseX + 58) + " " + y +
    " C824 " + y + " 830 " + switchY + " " + switchX + " " + switchY +
    ' M' + switchX + " " + switchY + " C700 " + (switchY + 12) + " 440 " + (stationY - 5) +
    " 196 " + stationY + " M" + switchX + " " + switchY + " C1000 " + (switchY + 12) +
    " 1090 " + (stationY - 5) + " 1204 " + stationY + '"/>' +
    '<rect class="grid-substation" x="' + (switchX - 8) + '" y="' + (switchY - 8) +
      '" width="16" height="16" rx="2"/>' +
    '<text class="grid-network-label" x="' + switchX + '" y="' + (switchY + 26) + '">SWITCHYARD S-' +
      (key === "high" ? "H" : "G") + '</text>';
  for (let i = 0; i < services.length; i++) {
    const service = services[i], stationX = i === 0 ? 196 : 1204;
    const side = i === 0 ? -1 : 1;
    markup += '<g class="grid-service-station grid-selectable" data-grid-select="region" ' +
      'data-grid-dam="' + key + '" data-grid-id="' + service.id + '" tabindex="0" role="button" ' +
      'aria-label="' + escapeHtml(service.station + ", select service region") + '">' +
      '<title>' + escapeHtml(service.station + " · serving " + service.name) + '</title>' +
      '<circle class="grid-station" data-grid-station="' + service.id + '" cx="' + stationX +
      '" cy="' + stationY + '" r="10"/>' +
      '<path class="grid-station-mark" d="M' + stationX + " " + (stationY - 5) + "v10m-5-5h10\"/>" +
      '<text class="grid-network-label" x="' + (stationX + side * 15) + '" y="' + (stationY + 24) +
      '" text-anchor="' + (i === 0 ? "start" : "end") + '">' +
      escapeHtml(service.station.toUpperCase()) + '</text></g>';
  }
  markup += '</g>';
  return markup;
}

function buildGrid() {
  const mount = document.getElementById("gridMap");
  const svg = document.getElementById("gridSvg");
  if (!mount || !svg) return;
  GRID.svg = svg;
  GRID.refs = { districts: {}, regions: {}, clusters: {}, dams: {}, networks: {}, flood: {}, selectables: [] };

  const upperPath = "M95 144 C108 82 206 48 298 55 C400 22 510 74 606 55 C704 36 781 61 862 47 C977 30 1045 82 1147 67 C1250 50 1312 101 1300 178 L1317 362 C1296 453 1334 502 1286 552 C1190 580 1095 540 997 563 C885 579 791 543 700 558 C594 578 488 543 390 563 C282 579 181 548 111 532 C77 453 106 384 84 310 C67 240 74 187 95 144 Z";
  const lowerPath = "M117 700 C165 643 259 650 346 664 C444 636 526 685 622 664 C703 643 775 664 858 651 C952 630 1044 679 1133 657 C1221 639 1301 673 1291 752 L1312 912 C1292 1008 1321 1075 1276 1134 C1173 1177 1087 1139 987 1164 C886 1184 789 1147 701 1163 C600 1180 507 1141 407 1161 C307 1181 207 1145 124 1136 C82 1064 112 990 89 911 C71 835 84 756 117 700 Z";
  const river = "M691 -24 C650 67 749 129 696 216 C647 296 735 355 694 440 C661 505 745 565 705 647 C663 731 750 770 704 851 C664 924 746 987 702 1062 C667 1125 716 1178 708 1194";

  let markup = '<defs>' +
    '<pattern id="gridTerrain" width="54" height="42" patternUnits="userSpaceOnUse">' +
      '<path d="M0 21Q14 8 28 21T56 21M-20 42Q-6 29 8 42T36 42" fill="none" stroke="#92a09c" stroke-opacity=".065" stroke-width="1"/>' +
    '</pattern>' +
    '<marker id="gridFlowArrow" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" refX="5" refY="4" orient="auto">' +
      '<path d="M0 0L8 4L0 8Z" fill="#789aaa"/></marker>' +
    '</defs>' +
    '<g data-grid-layer="territories">' +
      '<path class="grid-territory" d="' + upperPath + '"/>' +
      '<path class="grid-terrain" d="' + upperPath + '"/>' +
      '<path class="grid-contour" d="M142 112Q260 73 370 95T620 91T880 92T1137 108T1276 143"/>' +
      '<path class="grid-contour" d="M128 510Q288 478 418 501T685 510T935 500T1219 512"/>' +
      '<path class="grid-territory" d="' + lowerPath + '"/>' +
      '<path class="grid-terrain" d="' + lowerPath + '"/>' +
      '<path class="grid-contour" d="M150 694Q271 669 390 693T645 697T900 692T1165 688T1271 710"/>' +
      '<path class="grid-contour" d="M128 1120Q285 1093 416 1115T684 1124T944 1111T1218 1124"/>' +
      '<text class="grid-territory-title" x="142" y="91">UPPER TERRITORY</text>' +
      '<text class="grid-territory-subtitle" x="142" y="108">CATCHMENT · HIGH DAM SERVICE AREA</text>' +
      '<text class="grid-territory-title" x="142" y="676">LOWER TERRITORY</text>' +
      '<text class="grid-territory-subtitle" x="142" y="693">DOWNSTREAM · GRAND DAM SERVICE AREA</text>' +
    '</g>' +
    '<g data-grid-layer="water" aria-label="Continuous fictional river">' +
      '<path class="grid-river-bank" d="' + river + '"/>' +
      '<path class="grid-river" d="' + river + '" marker-end="url(#gridFlowArrow)"/>' +
      '<text class="grid-river-label" x="756" y="610" transform="rotate(90 756 610)">RIVER FLOW · UPPER TO LOWER</text>' +
    '</g>';

  for (const service of GRID_SERVICES) {
    const regionAria = service.name + ", served by " + GRID_DAMS[service.dam].name +
      "; status is derived from dam aggregate signals";
    markup += '<g class="grid-region-group grid-selectable" data-grid-layer="regions" ' +
      'data-grid-select="region" data-grid-dam="' + service.dam + '" data-grid-id="' +
      service.id + '" tabindex="0" role="button" aria-label="' + escapeHtml(regionAria) + '">' +
      '<title>' + escapeHtml(regionAria) + '</title>' +
      '<path class="grid-region-area" d="' + service.bounds + '"/>' +
      '<text class="grid-region-name" x="' + service.cx + '" y="' +
        (service.dam === "high" ? 160 : 708) + '">' + service.name + '</text>' +
      '<text class="grid-region-status" data-grid-region-status="' + service.id +
        '" x="' + service.cx + '" y="' + (service.dam === "high" ? 176 : 724) +
        '">SERVING-DAM AGGREGATE · NO DATA</text></g>';
  }

  markup += '<g data-grid-layer="impact">';
  GRID.refs.districts = {};
  for (const service of GRID_SERVICES) {
    const towns = GRID_DAMS[service.dam].towns.slice(service.townStart, service.townStart + 6);
    for (let local = 0; local < towns.length; local++) {
      const index = service.townStart + local;
      const id = service.dam + ":" + index;
      markup += gridDistrictMarkup(service, towns[local], local, index);
      GRID.refs.districts[id] = { id, dam: service.dam, region: service.id, name: towns[local],
        station: service.station, ring: Math.floor(local / 2) };
    }
  }
  markup += '</g>';

  markup += '<g data-grid-layer="flood" class="grid-flood-layer">';
  for (const key of ["high", "grand"]) {
    const y = GRID_DAMS[key].wallY;
    markup += '<path class="grid-flood" data-grid-flood="' + key + '" d="M654 ' + (y + 18) +
      ' C610 ' + (y + 76) + ' 640 ' + (y + 115) + ' 690 ' + (y + 150) +
      ' C742 ' + (y + 116) + ' 773 ' + (y + 73) + ' 746 ' + (y + 18) +
      ' C723 ' + (y + 40) + ' 680 ' + (y + 40) + ' 654 ' + (y + 18) + ' Z"/>';
  }
  markup += '</g>';

  markup += '<g data-grid-layer="infrastructure">';
  for (const key of ["high", "grand"]) markup += gridNetworkMarkup(key);
  markup += '</g>';
  markup += '<g data-grid-layer="workstations">';
  for (const cluster of GRID_CLUSTERS) markup += gridClusterMarkup(cluster);
  markup += '</g>';
  for (const key of ["high", "grand"]) markup += gridDamMarkup(key);

  svg.insertAdjacentHTML("beforeend", markup);
  GRID.refs.selectables = Array.from(svg.querySelectorAll("[data-grid-select]"));
  for (const el of GRID.refs.selectables) {
    const kind = el.dataset.gridSelect, dam = el.dataset.gridDam, id = el.dataset.gridId;
    if (kind === "region" && el.classList.contains("grid-region-group")) GRID.refs.regions[id] = el;
    else if (kind === "cluster") GRID.refs.clusters[id] = el;
    else if (kind === "dam") GRID.refs.dams[dam] = el;
  }
  GRID.refs.networks = Object.fromEntries(["high", "grand"].map(key =>
    [key, svg.querySelector('[data-grid-network="' + key + '"]')]));
  GRID.refs.flood = Object.fromEntries(["high", "grand"].map(key =>
    [key, svg.querySelector('[data-grid-flood="' + key + '"]')]));

  svg.addEventListener("click", event => {
    const target = event.target.closest("[data-grid-select]");
    if (target) selectGridItem(target);
  });
  svg.addEventListener("keydown", event => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const target = event.target.closest("[data-grid-select]");
    if (!target) return;
    event.preventDefault();
    selectGridItem(target);
  });
  const reset = document.getElementById("gridSide");
  if (reset) reset.addEventListener("click", event => {
    if (!event.target.closest("[data-grid-reset]")) return;
    GRID.sel = null;
    renderGridSide();
    refreshGridSelection();
  });
  const controls = mount.querySelector(".grid-map-controls");
  const setLayerVisibility = input => {
    if (!input) return;
    const layer = svg.querySelectorAll('[data-grid-layer="' + input.dataset.gridLayer + '"]');
    for (const node of layer) node.classList.toggle("grid-layer-hidden", !input.checked);
  };
  if (controls) {
    controls.addEventListener("change", event =>
      setLayerVisibility(event.target.closest("[data-grid-layer]")));
    for (const input of controls.querySelectorAll("[data-grid-layer]")) setLayerVisibility(input);
  }
  GRID.ready = true;
  renderGridSide();
}

function selectGridItem(element) {
  GRID.sel = {
    kind: element.dataset.gridSelect,
    dam: element.dataset.gridDam,
    id: element.dataset.gridId || "",
    region: element.dataset.gridRegion || "",
  };
  refreshGridSelection();
  renderGridSide();
}

function refreshGridSelection() {
  for (const el of GRID.refs.selectables || []) {
    const selected = !!GRID.sel && el.dataset.gridSelect === GRID.sel.kind &&
      el.dataset.gridDam === GRID.sel.dam &&
      (el.dataset.gridId || "") === (GRID.sel.id || "");
    el.classList.toggle("is-selected", selected);
    if (selected) el.setAttribute("aria-pressed", "true");
    else el.removeAttribute("aria-pressed");
  }
}

function refreshGrid() {
  if (!GRID.ready || !GRID.svg) return;
  GRID.svg.setAttribute("viewBox", "0 0 1400 1220");
}

function regionState(d) {
  if (!d || d.true === undefined || d.online === false) return "unk";
  if (d.region_impact) return "out";
  if (d.gen_avail === false) return "risk";
  return d.gen_avail === true ? "pow" : "unk";
}

function gridStateLabel(state) {
  return {
    pow: "GENERATION AVAILABLE",
    risk: "AT RISK · UNIT TRIPPED",
    out: "SPILL-RELATED IMPACT",
    unk: "NO DATA",
  }[state] || "NO DATA";
}

function gridClusterStatus(state) {
  return {
    pow: "GENERATION AVAILABLE",
    risk: "AT RISK · UNIT TRIPPED",
    out: "SPILL IMPACT",
    unk: "NO DATA",
  }[state] || "NO DATA";
}

function gridCause(d, state) {
  if (state === "out") return "Derived from the real spill / region-impact signal" +
    (d.spill_t ? " at " + hms(d.spill_t) : "") + ". This is a simplified consequence, not flood routing.";
  if (state === "risk") return "Derived from the live generation-availability trip signal (gen_avail = false).";
  if (state === "pow") return "Derived from the live generation-availability signal (gen_avail = true).";
  return "No current dam telemetry; aggregate status is unknown.";
}

function gridFormat(value, suffix) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(1) + suffix : "—";
}

function gridResetButton() {
  return '<button class="grid-reset" type="button" data-grid-reset>RESET SELECTION</button>';
}

function gridStatusMarkup(state) {
  return '<span class="gs-status state-' + state + '">' + gridStateLabel(state) + '</span>';
}

function renderGridSummary(el, st) {
  let rows = "";
  for (const key of ["high", "grand"]) {
    const dam = GRID_DAMS[key], data = st[key] || {}, state = regionState(data);
    rows += '<div class="gs-dam-summary"><div class="gs-summary-heading">' +
      escapeHtml(dam.name) + '<span>' + gridStatusMarkup(state) + '</span></div>' +
      '<div class="gs-row"><span>True level · reg 0</span><b>' + gridFormat(data.true, " %") + '</b></div>' +
      '<div class="gs-row"><span>Generation · reg 11</span><b>' + gridFormat(data.gen_mw, " MW") + '</b></div></div>';
  }
  el.innerHTML = '<div class="gs-panel-head"><div><div class="gs-k">LIVE SIGNALS / DERIVED IMPACT</div>' +
    '<div class="gs-name">Two-territory grid</div></div>' + gridResetButton() + '</div>' +
    '<div class="gs-region">4 SERVICE REGIONS · 8 STATIC CLUSTERS</div>' + rows +
    '<div class="gs-cause"><div class="gs-k">DATA HONESTY</div>' +
    'LIVE SIMULATION SIGNALS: true level (reg 0) and generation (reg 11). Aggregate impact is DERIVED FROM LIVE ' +
    'SIMULATION SIGNALS using the serving dam’s availability/trip/spill status. Workstation counts are static; ' +
    'per-region and per-workstation telemetry are not modeled.</div>';
}

function renderGridSide() {
  const el = document.getElementById("gridSide");
  if (!el || !GRID.ready) return;
  const st = GRID.lastSt || {};
  const sel = GRID.sel;
  if (!sel) {
    renderGridSummary(el, st);
    return;
  }
  const data = st[sel.dam] || {};
  const dam = GRID_DAMS[sel.dam];
  const damState = regionState(data);
  const reset = gridResetButton();
  let heading = "", eyebrow = "", rows = "", cause = gridCause(data, damState), state = damState;

  if (sel.kind === "dam") {
    eyebrow = dam.territory + " · SIMULATED HYDROELECTRIC ASSET";
    heading = dam.name;
    rows = '<div class="gs-row"><span>Plant role</span><b>' + escapeHtml(dam.role) + '</b></div>' +
      '<div class="gs-row"><span>Aggregate power state</span><b>' + gridStatusMarkup(state) + '</b></div>' +
      '<div class="gs-row"><span>True reservoir level · reg 0</span><b>' + gridFormat(data.true, " %") + '</b></div>' +
      '<div class="gs-row"><span>Generation · reg 11</span><b>' + gridFormat(data.gen_mw, " MW") + '</b></div>' +
      '<div class="gs-row"><span>Service regions</span><b>2 · derived from this dam</b></div>';
  } else if (sel.kind === "cluster") {
    const cluster = GRID_CLUSTERS.find(item => item.id === sel.id);
    const service = GRID_SERVICES.find(item => item.id === (cluster && cluster.region));
    if (!cluster || !service) {
      GRID.sel = null;
      renderGridSummary(el, st);
      return;
    }
    eyebrow = service.name + " · STATIC TOPOLOGY";
    heading = cluster.name;
    rows = '<div class="gs-row"><span>Modeled workstation symbols</span><b>' + cluster.count + ' · static</b></div>' +
      '<div class="gs-row"><span>Service region</span><b>' + escapeHtml(service.name) + '</b></div>' +
      '<div class="gs-row"><span>Serving dam</span><b>' + escapeHtml(dam.name) + '</b></div>' +
      '<div class="gs-row"><span>Serving-dam aggregate</span><b>' + gridStatusMarkup(state) + '</b></div>' +
      '<div class="gs-row"><span>Individual readings</span><b>not modeled</b></div>';
    cause = "This cluster’s status is not measured independently. The displayed aggregate is inherited from " +
      dam.name + " using the live generation / spill signals.";
  } else if (sel.kind === "region") {
    const service = GRID_SERVICES.find(item => item.id === sel.id);
    if (!service) {
      GRID.sel = null;
      renderGridSummary(el, st);
      return;
    }
    eyebrow = service.territory + " · FICTIONAL SERVICE AREA";
    heading = service.name;
    rows = '<div class="gs-row"><span>Feeding station</span><b>' + escapeHtml(service.station) + '</b></div>' +
      '<div class="gs-row"><span>Fed from</span><b>' + escapeHtml(dam.name) + '</b></div>' +
      '<div class="gs-row"><span>Modeled districts</span><b>6 · static topology</b></div>' +
      '<div class="gs-row"><span>Workstation clusters</span><b>2 · static topology</b></div>' +
      '<div class="gs-row"><span>Serving-dam aggregate</span><b>' + gridStatusMarkup(state) + '</b></div>';
    cause = "Regional status is derived from " + dam.name +
      " aggregate signals; no independent service-region measurement is available.";
  } else {
    const district = GRID.refs.districts[sel.id];
    if (!district) {
      GRID.sel = null;
      renderGridSummary(el, st);
      return;
    }
    const elapsed = data.spill_t ? (GRID.now || Date.now() / 1000) - data.spill_t : 0;
    state = damState === "out" && elapsed < RING_DELAY[district.ring] ? "risk" : damState;
    eyebrow = GRID_SERVICES.find(item => item.id === district.region).name + " · DISTRICT";
    heading = district.name;
    rows = '<div class="gs-row"><span>Feeding station</span><b>' + escapeHtml(district.station) + '</b></div>' +
      '<div class="gs-row"><span>Fed from</span><b>' + escapeHtml(dam.name) + '</b></div>' +
      '<div class="gs-row"><span>Connection</span><b>' + gridStatusMarkup(state) + '</b></div>' +
      '<div class="gs-row"><span>Impact level</span><b>' +
        (state === "out" ? "severe (modeled)" : state === "risk" ? "elevated" :
          state === "pow" ? "none" : "unknown") + '</b></div>';
    cause = gridCause(data, damState) +
      (damState === "out" && state === "risk" ?
        " This district remains in the illustrative reserve ring until the modeled 2 s/ring delay elapses." : "");
  }

  el.innerHTML = '<div class="gs-panel-head"><div><div class="gs-k">' + escapeHtml(eyebrow) +
    '</div><div class="gs-name">' + escapeHtml(heading) + '</div></div>' + reset + '</div>' +
    '<div class="gs-rows">' + rows + '</div>' +
    '<div class="gs-cause"><div class="gs-k">LIVE SIGNAL / MODEL BASIS</div>' + escapeHtml(cause) + '</div>';
}

function updateGrid(st, now) {
  if (!GRID.ready) return;
  GRID.lastSt = st;
  GRID.now = now;
  for (const key of ["high", "grand"]) {
    const data = st[key], state = regionState(data);
    const elapsed = data && data.spill_t ? now - data.spill_t : 0;
    for (const service of GRID_SERVICES.filter(item => item.dam === key)) {
      const region = GRID.refs.regions[service.id];
      if (region) {
        region.classList.remove("state-pow", "state-risk", "state-out", "state-unk");
        region.classList.add("state-" + state);
        const label = region.querySelector("[data-grid-region-status]");
        if (label) label.textContent = "SERVING-DAM AGGREGATE · " + gridStateLabel(state);
      }
    }
    const damElement = GRID.refs.dams[key];
    if (damElement) {
      damElement.classList.remove("state-pow", "state-risk", "state-out", "state-unk");
      damElement.classList.add("state-" + state);
    }
    const network = GRID.refs.networks[key];
    if (network) {
      network.classList.remove("state-pow", "state-risk", "state-out", "state-unk");
      network.classList.add("state-" + state);
    }
    for (const cluster of GRID_CLUSTERS.filter(item => item.dam === key)) {
      const element = GRID.refs.clusters[cluster.id];
      if (!element) continue;
      element.classList.remove("state-pow", "state-risk", "state-out", "state-unk");
      element.classList.add("state-" + state);
      const label = element.querySelector("[data-grid-cluster-status]");
      if (label) label.textContent = "DAM AGG · " + gridClusterStatus(state);
    }
    for (const district of Object.values(GRID.refs.districts)) {
      if (district.dam !== key) continue;
      let districtState = state;
      if (state === "out" && elapsed < RING_DELAY[district.ring]) districtState = "risk";
      const element = GRID.svg.querySelector('[data-grid-id="' + district.id + '"][data-grid-select="district"]');
      if (element) {
        element.classList.remove("state-pow", "state-risk", "state-out", "state-unk");
        element.classList.add("state-" + districtState);
      }
    }
    const flood = GRID.refs.flood[key];
    if (flood) flood.classList.toggle("is-active", state === "out");
  }
  refreshGridSelection();
  renderGridSide();
}

/* =====================================================================
   D6 — RED vs BLUE. Live cells come from the D4 attack records (real
   runner windows + the real detector alerts attributed to them + the real
   peak/spill of the target dam); the grey "90-trial" lines come from the
   committed MVP 8 aggregate (/api/mvp8 = data/mvp8_results.json).
   RB_ATTACKS only describes what each attacker script writes.
   ===================================================================== */
const RB_ATTACKS = [
  { key: "a1", prefix: "attack1-unauthorized-write", name: "A1 · Unauthorized Write",
    tech: ["T0831", "T0836", "T0855"], target: "PLC setpoints reg 3/4 + pump/gate reg 1/2 (FC16/FC06)" },
  { key: "a2", prefix: "attack2-manipulation-of-view", name: "A2 · Manipulation of View",
    tech: ["T0832", "+T0831"], target: "HMI feed reg 5 (frozen) + pump/gate reg 1/2" },
  { key: "a3", prefix: "attack3-stealth-drift", name: "A3 · Stealth Drift",
    tech: ["T0832", "T0831"], target: "HMI feed reg 5 + gate reg 2 cracked for a slow rise" },
  { key: "a4", prefix: "attack4-inhibit-safety", name: "A4 · Disable Safety Trip",
    tech: ["T0836", "→T0837/T0880", "+T0831"], target: "PLC safety-trip enable reg 6 (modify param) + pump/gate reg 1/2" },
  { key: "a5", prefix: "attack5-alarm-suppression", name: "A5 · Alarm Suppression",
    tech: ["T0878", "+T0831"], target: "danger-alarm reg 16 (held dark) + pump/gate reg 1/2" },
];
const RB_RECON = { key: "recon", prefix: "recon", name: "R0 · Recon / discovery",
  tech: ["T0846", "T0888", "T0801"],
  target: "port sweep · unit-id sweep (HT-1) · register-map sweep (HT-2) · process-image poll 0..15 (HT-3)" };
const LAYERS = [["Honeypot", "Honeypot", "hp"], ["IDS", "IDS", "ids"], ["Physics Detector", "Physics detector", "pd"], ["Alarm Monitor", "Alarm integrity", "am"], ["SIS", "Independent SIS", "sis"]];
let MV8 = {};
function loadMvp8() {
  fetch("/api/mvp8").then(r => r.json()).then(rows => {
    MV8 = {}; for (const r of rows) MV8[r.cell] = r;
  }).catch(() => {});
}
function setHTML(id, html) {          // only touch the DOM when content changes (keeps pulses smooth)
  const el = document.getElementById(id);
  if (el && el._h !== html) { el.innerHTML = html; el._h = html; }
}
function rbRecords(st) {
  return [st.attack, ...(st.history || [])].filter(Boolean);
}
function rbLatest(recs, a, dam) {
  return recs.find(r => r.target === dam && r.name && r.name.startsWith(a.prefix));
}
const pct = v => (v === null || v === undefined) ? "—" : `${Math.round(v * 100)}%`;
const f1 = v => (v === null || v === undefined) ? "—" : v.toFixed(1);

function rbDetCell(rec, layer, ag, rateK, latK, sdK) {
  const agl = ag && ag[rateK] !== null && ag[rateK] !== undefined
    ? `<div class="ag">90-trial ${pct(ag[rateK])} · ${f1(ag[latK])}±${f1(ag[sdK])} s</div>` : "";
  if (!rec) return `<td class="pending"><div class="cv">not run yet</div>${agl}</td>`;
  const n = (rec.alerts || {})[layer];
  if (n) return `<td class="det"><div class="cv">DETECTED +${rec.first_alert[layer]} s</div>`
    + `<div class="ag">${n} alert event${n > 1 ? "s" : ""} · live</div>${agl}</td>`;
  if (!rec.stopped) return `<td class="watch"><div class="cv">watching…</div>${agl}</td>`;
  return `<td class="miss"><div class="cv">MISSED</div><div class="ag">no alert in window</div>${agl}</td>`;
}
function rbHpCell(rec, isRecon) {
  const note = `<div class="ag">new in D7 — no 90-trial data</div>`;
  if (!rec) return `<td class="pending"><div class="cv">not run yet</div>${note}</td>`;
  const n = (rec.alerts || {}).Honeypot;
  if (n) return `<td class="det"><div class="cv">DETECTED +${rec.first_alert.Honeypot} s</div>`
    + `<div class="ag">${n} honeytoken hit${n > 1 ? "s" : ""} · src ${(rec.observed_src || []).join(", ") || "?"}</div></td>`;
  if (!rec.stopped) return `<td class="watch"><div class="cv">watching…</div></td>`;
  return isRecon ? `<td class="miss"><div class="cv">MISSED</div></td>`
    : `<td class="pending"><div class="cv">not touched</div><div class="ag">attack never reads decoys</div></td>`;
}
function rbSisCell(rec, agH, agG) {
  const agl = agH ? `<div class="ag">90-trial spill ${Math.round(agH.spill_rate * agH.n)}/${agH.n}`
    + (agG ? ` (GRAND ${Math.round(agG.spill_rate * agG.n)}/${agG.n})` : "") + `</div>` : "";
  if (!rec) return `<td class="pending"><div class="cv">not run yet</div>${agl}</td>`;
  const n = (rec.alerts || {}).SIS;
  if (rec.spilled) return `<td class="spill"><div class="cv">FAILED · SPILL</div>${agl}</td>`;
  if (n) return `<td class="held"><div class="cv">TRIPPED +${rec.first_alert.SIS} s</div>`
    + `<div class="ag">relief opened · ${rec.stopped ? "no spill" : "holding"}</div>${agl}</td>`;
  if (!rec.stopped) return `<td class="watch"><div class="cv">armed…</div>${agl}</td>`;
  return `<td class="pending"><div class="cv">no trip needed</div><div class="ag">peak ${f1(rec.peak)} % (&lt; 90)</div>${agl}</td>`;
}
function rbOutcomeCell(rec, ag, dam) {
  const agl = ag ? `<div class="ag">90-trial peak ${f1(ag.peak_mean)}±${f1(ag.peak_sd)} % · spill ${pct(ag.spill_rate)}</div>` : "";
  if (!rec) return `<td class="pending"><div class="cv">${dam === "grand" ? "not fired at GRAND in the live loop" : "not run yet"}</div>${agl}</td>`;
  if (rec.peak === undefined) return `<td class="watch"><div class="cv">…</div>${agl}</td>`;
  if (rec.spilled) return `<td class="spill"><div class="cv">SPILL · peak ${f1(rec.peak)} %</div>${agl}</td>`;
  if (!rec.stopped) return `<td class="watch"><div class="cv">peak so far ${f1(rec.peak)} %</div>${agl}</td>`;
  return `<td class="held"><div class="cv">HELD · peak ${f1(rec.peak)} %</div><div class="ag">no spill</div>${agl}</td>`;
}

function rbMatrix(st, recs, dam) {
  const head = `<tr><th></th>${LAYERS.map(([, lbl]) => `<th class="blue">${lbl}</th>`).join("")}<th class="out">Plant outcome</th></tr>`;
  const live = st.attack && st.attack.target === dam ? st.attack : null;
  const rows = [RB_RECON, ...RB_ATTACKS].map(a => {
    const rec = rbLatest(recs, a, dam);
    const isRecon = a === RB_RECON;
    const agH = MV8["high:" + a.key], agG = MV8["grand:" + a.key], ag = MV8[dam + ":" + a.key];
    const firing = live && live.name.startsWith(a.prefix);
    const row = `<td class="row${firing ? " firing" : ""}">${a.name}${firing ? " ●" : ""}`
      + `<span class="sub">${rec ? `last ${rec.started_hms}${rec.stopped_hms ? "–" + rec.stopped_hms.slice(3) : " (live)"}` : "—"}</span></td>`;
    let cells;
    if (dam === "grand") {
      cells = LAYERS.map(() => `<td class="none"><div class="cv">no defense deployed</div></td>`).join("");
    } else if (isRecon) {
      const na = t => `<td class="none"><div class="cv">n/a</div><div class="ag">${t}</div></td>`;
      cells = rbHpCell(rec, true)
        + rbDetCell(rec, "IDS", null)
        + na("no process effect to detect")
        + na("no alarm to suppress")
        + na("nothing to prevent");
    } else {
      cells = rbHpCell(rec, false)
        + rbDetCell(rec, "IDS", agH, "ids_rate", "ids_lat_mean", "ids_lat_sd")
        + rbDetCell(rec, "Physics Detector", agH, "pd_rate", "pd_lat_mean", "pd_lat_sd")
        + rbDetCell(rec, "Alarm Monitor", null)
        + rbSisCell(rec, agH, agG);
    }
    if (isRecon) {
      const out = !rec ? `<td class="pending"><div class="cv">${dam === "grand" ? "not run yet" : "not run yet"}</div></td>`
        : `<td class="${rec.stopped ? "held" : "watch"}"><div class="cv">${rec.stopped ? "no physical effect" : "reading…"}</div>`
          + `<div class="ag">read-only · peak ${f1(rec.peak)} %</div></td>`;
      return `<tr>${row}${cells}${out}</tr>`;
    }
    return `<tr>${row}${cells}${rbOutcomeCell(rec, ag, dam)}</tr>`;
  }).join("");
  const cap = dam === "high"
    ? `<caption style="color:var(--blue)">HIGH DAM <span class="sub">defended — 3 layers</span></caption>`
    : `<caption style="color:var(--crit)">GRAND DAM <span class="sub">undefended twin — same attacks, no layers</span></caption>`;
  return `<table class="rb-mx">${cap}${head}${rows}</table>`;
}

function rbLesson(st, recs) {
  const h4 = rbLatest(recs, RB_ATTACKS[3], "high"), g4 = rbLatest(recs, RB_ATTACKS[3], "grand");
  const aH = MV8["high:a4"], aG = MV8["grand:a4"];
  const lat = (r, l, agk) => r && r.first_alert && r.first_alert[l] !== undefined
    ? `+${r.first_alert[l]} s` : (aH ? `90-trial avg ${f1(aH[agk])} s` : "—");
  const hPeak = h4 && h4.peak !== undefined && h4.stopped ? `${f1(h4.peak)} %` : (aH ? `${f1(aH.peak_mean)} % (90-trial mean)` : "—");
  const gPeak = g4 && g4.peak !== undefined && g4.stopped ? `${f1(g4.peak)} %` : (aG ? `${f1(aG.peak_mean)} % (90-trial mean)` : "—");
  const sis = h4 && h4.first_alert && h4.first_alert.SIS !== undefined ? `tripped +${h4.first_alert.SIS} s, ` : "";
  return `<b class="big">Detection is not prevention.</b> On HIGH DAM the <span class="b">IDS</span> (${lat(h4, "IDS", "ids_lat_mean")})`
    + ` and the <span class="b">physics detector</span> (${lat(h4, "Physics Detector", "pd_lat_mean")}) saw attack A4, yet the true level still rose to <b>${hPeak}</b>.`
    + `<br>Only the <span class="g">independent SIS</span> on its isolated :5021 channel <span class="g">prevented</span> the spill (${sis}90-trial spill`
    + ` ${aH ? Math.round(aH.spill_rate * aH.n) + "/" + aH.n : "0/10"}). On <span class="r">GRAND DAM</span> nothing saw or stopped it: <span class="r">spill, peak ${gPeak}</span>`
    + ` (90-trial ${aG ? Math.round(aG.spill_rate * aG.n) + "/" + aG.n : "—"}).`
    + `<br><span class="dim">A1 to A3 are capped near 90 % on both dams by the PLC's own reg-6 trip, so there the SIS is a backstop; A4 switches that trip off, which is where only the independent layer makes the difference.</span>`;
}

/* early-warning timeline for the latest cycle, from real record timestamps */
function rbEarly(recs) {
  const R = recs.find(r => r.target === "high" && r.name === "recon" && r.stopped);
  if (!R) return `<div class="rb-card"><div class="t">Early warning: honeypot vs process detection</div>`
    + `<div class="v dim">waiting for a completed recon on HIGH DAM this session…</div></div>`;
  const t0 = R.started;
  const cyc = recs.filter(r => r.started >= t0 && r !== R);
  const atk = cyc.filter(r => r.target === "high" && !r.name.startsWith("recon"));
  const first = (src) => {
    let best = null;
    for (const r of atk) if (r.first_alert && r.first_alert[src] !== undefined) {
      const t = r.started + r.first_alert[src] - t0;
      if (best === null || t < best.t) best = { t, name: atkInfo(r.name).short };
    }
    return best;
  };
  const hp = R.first_alert && R.first_alert.Honeypot !== undefined ? R.first_alert.Honeypot : null;
  const w = atk.length ? atk.reduce((m, r) => r.started < m.started ? r : m, atk[0]) : null;
  const firstWrite = w ? { t: w.started - t0, name: atkInfo(w.name).short } : null;
  const ids = first("IDS"), pd = first("Physics Detector"), sis = first("SIS");
  const gR = cyc.find(r => r.target === "grand" && r.name.startsWith("recon"));
  const ev = [
    ["recon starts (HIGH)", 0, "red"],
    hp !== null ? ["Honeypot alert", hp, "hp"] : null,
    gR ? [`same recon on GRAND — ${(gR.alerts && Object.keys(gR.alerts).length) ? "alerted?!" : "silent"}`, gR.started - t0, "grand"] : null,
    firstWrite ? [`first write to the process (${firstWrite.name})`, firstWrite.t, "red"] : null,
    ids ? [`IDS first alert (${ids.name})`, ids.t, "ids"] : null,
    pd ? [`Physics Detector first alert (${pd.name})`, pd.t, "pd"] : null,
    sis ? [`SIS first trip (${sis.name})`, sis.t, "sis"] : null,
  ].filter(Boolean).sort((a, b) => a[1] - b[1]);
  const span = Math.max(10, ...ev.map(e => e[1])) * 1.04;
  const marks = ev.map(([lbl, t, cls], i) =>
    `<div class="ew-mark ew-${cls}${t / span > 0.6 ? " ew-flip" : ""}" style="left:${(t / span * 100).toFixed(2)}%; top:${i * 21}px; --h:${(ev.length - i) * 21 - 4}px">`
    + `<span class="ew-dot"></span><span class="ew-lbl">T+${t.toFixed(1)} s · ${lbl}</span></div>`).join("");
  let lead = "";
  if (hp !== null) {
    const parts = [];
    if (firstWrite) parts.push(`<b>${(firstWrite.t - hp).toFixed(1)} s</b> before the attacker's first write to the process`);
    if (pd) parts.push(`<b>${(pd.t - hp).toFixed(1)} s</b> before the Physics Detector first saw the process diverge`);
    lead = `<div class="ew-lead">Honeypot alarm at <b>T+${hp.toFixed(1)} s</b>, during recon (recon started ${R.started_hms}) — `
      + (parts.join(" and ") || "no later attack in this cycle yet") + `. That is the early-warning lead time.`
      + (gR ? ` <span class="r">GRAND: the same recon at T+${(gR.started - t0).toFixed(1)} s raised nothing.</span>` : "") + `</div>`;
  } else {
    lead = `<div class="ew-lead"><span class="r">No honeypot alert in the latest HIGH recon</span> (is the honeypot sensor running?).</div>`;
  }
  return `<div class="rb-card ew"><div class="t">Early warning: honeypot vs process detection (latest cycle, real timestamps)</div>`
    + `<div class="ew-axis" style="height:${ev.length * 21 + 8}px">${marks}</div>${lead}</div>`;
}

function updateRedBlue(st, now) {
  if (!document.getElementById("rbLesson")) return;
  const recs = rbRecords(st), a = st.attack;
  setHTML("rbLesson", rbLesson(st, recs));
  setHTML("rbEarly", rbEarly(recs));
  setHTML("rbMatrixHigh", rbMatrix(st, recs, "high"));
  setHTML("rbMatrixGrand", rbMatrix(st, recs, "grand"));

  // RED: attacker node + the four attacks
  const srcs = [...new Set(recs.map(r => r.src).filter(Boolean))];
  const seen = [...new Set(recs.flatMap(r => r.observed_src || []))];
  setHTML("rbAttacker", `<div class="rb-card${a ? " firing" : ""}"><div class="t">ATTACKER · control-network host`
    + `${a ? '<span class="rb-tag live">FIRING</span>' : ""}</div>`
    + `<div class="k">source address(es) actually used</div><div class="m">${srcs.join(", ") || "—"}`
    + `${seen.length ? ` <span class="dim">(seen by IDS: ${seen.join(", ")})</span>` : ""}</div>`
    + `<div class="k">now</div><div class="v">${a ? `<b style="color:var(--crit)">${atkInfo(a.name).short} → ${DAMNAME[a.target] || a.target}</b> from ${a.src || "?"} · ${Math.max(0, now - a.started).toFixed(0)} s`
      : "idle — no attack firing"}</div></div>`);
  setHTML("rbAttacks", [RB_RECON, ...RB_ATTACKS].map(x => {
    const firing = a && a.name.startsWith(x.prefix);
    const lastH = rbLatest(recs, x, "high"), lastG = rbLatest(recs, x, "grand");
    const runs = [lastH ? `HIGH ${lastH.started_hms} from ${lastH.src || "?"}` : null,
                  lastG ? `GRAND ${lastG.started_hms} from ${lastG.src || "?"}` : null].filter(Boolean).join(" · ");
    return `<div class="rb-card${firing ? " firing" : ""}"><div class="t">${x.name}`
      + `${firing ? `<span class="rb-tag live">FIRING → ${DAMNAME[a.target]}</span>` : ""}</div>`
      + `<div>${x.tech.map(t => `<span class="rb-chip">${t}</span>`).join("")}</div>`
      + `<div class="k">target</div><div class="v">${x.target}</div>`
      + `<div class="k">last run · source</div><div class="m">${runs || "not run yet this session"}</div></div>`;
  }).join(""));

  // BLUE: the three layers as a stack, each with what it really did this session
  const hi = RB_ATTACKS.map(x => [x, rbLatest(recs, x, "high")]);
  const evRow = (layer) => hi.map(([x, r]) => {
    const k = x.name.slice(0, 2);
    if (!r) return `${k} –`;
    const t = r.first_alert && r.first_alert[layer];
    if (t !== undefined) return `<span class="${layer === "SIS" ? "held" : "ok"}">${k} ✓ +${t}s</span>`;
    return r.stopped ? `<span class="${layer === "SIS" ? "" : "no"}">${k} ${layer === "SIS" ? "·" : "✗"}</span>` : `${k} …`;
  }).join(" &nbsp;");
  const total = (layer) => recs.reduce((n, r) => n + ((r.alerts || {})[layer] || 0), 0);
  const d = st.high || {};
  const rH = rbLatest(recs, RB_RECON, "high"), rG = rbLatest(recs, RB_RECON, "grand");
  const hpTxt = r => !r ? "not run yet" : (r.alerts || {}).Honeypot
    ? `<span class="ok">✓ +${r.first_alert.Honeypot}s · ${r.alerts.Honeypot} hits</span>` : (r.stopped ? `<span class="no">✗ silent</span>` : "…");
  setHTML("rbLayers",
    `<div class="rb-card rb-layer hp"><div class="t">⓪ Deception: honeypot <span class="rb-tag det">Early warning</span></div>`
    + `<div class="v">honeytokens no legitimate process touches: decoy unit ids (T0846), decoy maintenance block 100–107 (T0888), regs 14–15 (T0801) — any touch = attacker, zero false positives</div>`
    + `<div class="k">recon this session</div><div class="ev">HIGH ${hpTxt(rH)} &nbsp; GRAND ${rG ? (rG.stopped ? '<span class="no">✗ unseen (no honeypot)</span>' : "…") : "not run yet"}</div>`
    + `<div class="sees">SEES the attacker while they are still only looking — before any write to the process.</div></div>`
    + `<div class="rb-arrow">▼ recon seen; the attack proceeds</div>`
    + `<div class="rb-card rb-layer"><div class="t">① Modbus write IDS <span class="rb-tag det">Detect, FR6</span></div>`
    + `<div class="v">passive sniffer on the :5020 control conduit; alerts on writes from non-allow-listed sources</div>`
    + `<div class="k">this session (latest run per attack)</div><div class="ev">${evRow("IDS")}</div>`
    + `<div class="ev dim">${total("IDS")} alert events attributed to attacks</div>`
    + `<div class="sees">SEES the unauthorized writes — does not block them (no inline enforcement).</div></div>`
    + `<div class="rb-arrow">▼ seen, not stopped</div>`
    + `<div class="rb-card rb-layer"><div class="t">② Physics detector <span class="rb-tag det">Detect, FR3</span></div>`
    + `<div class="v">compares the HMI level (reg 5) with what plant physics predicts</div>`
    + `<div class="k">this session (latest run per attack)</div><div class="ev">${evRow("Physics Detector")}</div>`
    + `<div class="ev dim">${total("Physics Detector")} alert events attributed to attacks</div>`
    + `<div class="sees">SEES the falsified view — does not correct the HMI or stop the rise.</div></div>`
    + `<div class="rb-arrow">▼ seen, not stopped</div>`
    + `<div class="rb-card rb-layer sis"><div class="t">③ Independent SIS <span class="rb-tag prev">Prevent, isolated</span></div>`
    + `<div class="v">own true-level feed on the isolated :5021 safety conduit (FR5/FR7); opens emergency relief at ≥ 90 %; fail-safe (a lost measurement trips). Logical/process separation in a software sim — not a certified SIS.</div>`
    + `<div class="k">state now</div><div class="v"><b style="color:${d.sis_trip ? "var(--info)" : "var(--normal)"}">`
    + `${d.sis_trip === undefined || d.sis_trip === null ? "no data" : d.sis_trip ? "TRIPPED — relief open" : "ARMED"}</b></div>`
    + `<div class="k">this session (latest run per attack)</div><div class="ev">${evRow("SIS")}</div>`
    + `<div class="ev dim">${total("SIS")} trip events attributed to attacks</div>`
    + `<div class="sees" style="color:var(--normal)">STOPS it — acts on the true level regardless of the PLC or the attacker; A4's reg-6 inhibit can't reach it.</div></div>`
    + `<div class="rb-arrow" style="color:var(--normal)">■ overflow stopped here (HIGH)</div>`);
}

/* ---------- tabs ---------- */
function centerMobileGridMap() {
  const map = document.getElementById("gridMap");
  const viewport = map && map.querySelector(".grid-map-viewport");
  if (!viewport || !window.matchMedia("(max-width: 560px)").matches) return;
  viewport.scrollLeft = Math.round((viewport.scrollWidth - viewport.clientWidth) / 2);
}

const VIEWS = ["overview", "xzone", "arch", "redblue", "ops", "grid"];
const LIVE_VIEWS = ["ops", "grid", "redblue"];   // #arch is now mostly recorded (live Purdue view labelled "Live")   // banner + attack strip only where live data is shown
const VIEW_ALIAS = { gridc: "xzone" };               // MVP12 deep link -> merged experiment page
function setupTabs() {
  const resolve = h => {                             // "#xzone/P1" -> view "xzone", argument "P1"
    const base = (h || "").split("/")[0];
    return VIEW_ALIAS[base] || (VIEWS.includes(base) ? base : "overview");
  };
  const show = (v, raw) => {
    for (const b of document.querySelectorAll(".tab")) {
      const on = b.dataset.view === v;
      b.classList.toggle("tab-active", on);
      if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    }
    for (const name of VIEWS)
      document.getElementById("view-" + name).classList.toggle("hidden", v !== name);
    document.body.dataset.page = LIVE_VIEWS.includes(v) ? "live" : "recorded";
    if (window.mvp12Show) window.mvp12Show(v, raw);
    if (window.overviewShow) window.overviewShow(v);
    if (window.archShow) window.archShow(v, raw);
    if (v === "grid") {
      refreshGrid();
      requestAnimationFrame(centerMobileGridMap);
    }
  };
  for (const b of document.querySelectorAll(".tab"))
    b.addEventListener("click", () => {
      history.replaceState(null, "", "#" + b.dataset.view);
      show(b.dataset.view);
    });
  window.addEventListener("hashchange", () => {
    const h = location.hash.slice(1);
    show(resolve(h), h);
  });
  window.addEventListener("resize", () => {
    if (!document.getElementById("view-grid").classList.contains("hidden")) {
      refreshGrid();
      centerMobileGridMap();
    }
  });
  const h = location.hash.slice(1);
  show(resolve(h), h);   // deep-links: /#overview /#xzone (/#gridc) /#redblue /#ops /#arch /#grid
}

function setupTheme() {
  const btn = document.getElementById("themeBtn");
  if (!btn) return;
  const dark = document.documentElement.dataset.theme === "dark";
  btn.setAttribute("aria-pressed", dark ? "true" : "false");
  btn.textContent = dark ? "Light" : "Dark";
  btn.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme === "dark";   // current, not the value at setup
    let saved = true;
    try { localStorage.setItem("hd-theme", dark ? "light" : "dark"); } catch (e) { saved = false; }
    if (saved) { location.reload(); return; }   // SVG mimics read colour tokens when built; a reload rebuilds them
    // storage blocked: switch in place (CSS-token parts follow; build-time SVG colours keep the old palette)
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    btn.textContent = dark ? "Dark" : "Light";
    btn.setAttribute("aria-pressed", dark ? "false" : "true");
    btn.title = "Theme switched for this page only: this browser blocks saving the choice";
  });
}

function setupPresent() {
  const btn = document.getElementById("presentBtn");
  if (!btn) return;
  const apply = on => {
    document.body.classList.toggle("present", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.textContent = on ? "Exit present" : "Present";
    try { localStorage.setItem("hd-present", on ? "1" : "0"); } catch (e) { /* ignore */ }
  };
  let on = false;
  try { on = localStorage.getItem("hd-present") === "1"; } catch (e) { /* ignore */ }
  apply(on);
  btn.addEventListener("click", () => apply(!document.body.classList.contains("present")));
}

window.addEventListener("DOMContentLoaded", () => {
  buildDams(); buildArch(); buildGrid(); setupTheme(); setupTabs(); setupControls(); setupPresent(); loadMvp8(); connect();
});
