/* HIGH DAM live dashboard — renders real state pushed over SSE.
   No value here is invented; everything comes from the /stream payload. */
"use strict";

const SVGNS = "http://www.w3.org/2000/svg";
const DAMS = [
  { key: "high",  name: "HIGH DAM",  role: "defended · IDS + Physics Detector + independent SIS" },
  { key: "grand", name: "GRAND DAM", role: "undefended twin · no defenses" },
];
const MAXPTS = 160;
let TH = { band_low: 30, band_high: 80, danger: 90, spill: 99 };
const panels = {};      // key -> { el, hist:{true:[],rep:[]}, svg refs }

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
    buildGauge(node.querySelector(".gauge"));
    panels[d.key] = { el: node, hist: { tru: [], rep: [] } };
  }
}

function mk(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}

/* ---------- process mimic (tank + pump + gate + relief + pipes) ---------- */
const TANK = { x: 150, y: 20, w: 82, h: 150, bottom: 170 };
function yOf(level) { return TANK.bottom - (level / 100) * TANK.h; }

function buildMimic(svg) {
  svg.innerHTML = "";
  // safe band shading (30–80 %)
  mk("rect", { x: TANK.x, y: yOf(TH.band_high), width: TANK.w,
    height: yOf(TH.band_low) - yOf(TH.band_high), fill: "rgba(90,160,106,.10)" }, svg);
  // inflow pipe + pump (top-left -> tank top)
  mk("path", { d: `M20 60 H ${TANK.x + 20} V ${TANK.y}`, class: "pipe", fill: "none",
    stroke: "#454d55", "stroke-width": 7 }, svg);
  const inflow = mk("path", { d: `M20 60 H ${TANK.x + 20} V ${TANK.y}`, class: "flow flow-in",
    fill: "none", stroke: "#5a7d8c", "stroke-width": 3, "stroke-dasharray": "6 8",
    opacity: 0 }, svg);
  const pump = mk("circle", { cx: 20, cy: 60, r: 11, fill: "#2d333a",
    stroke: "#5c656d", "stroke-width": 2 }, svg);
  mk("text", { x: 20, y: 85, "text-anchor": "middle", fill: "#8b949c",
    "font-size": 9 }, svg).textContent = "PUMP";
  // tank outline
  mk("rect", { x: TANK.x, y: TANK.y, width: TANK.w, height: TANK.h, fill: "none",
    stroke: "#6b747c", "stroke-width": 2, rx: 2 }, svg);
  // water fill (updated live)
  const water = mk("rect", { x: TANK.x + 1, y: yOf(0), width: TANK.w - 2, height: 0,
    fill: "#5a7d8c" }, svg);
  // danger + spill lines
  mk("line", { x1: TANK.x - 4, y1: yOf(TH.danger), x2: TANK.x + TANK.w + 4, y2: yOf(TH.danger),
    stroke: "#e0a233", "stroke-width": 1.2, "stroke-dasharray": "3 3" }, svg);
  mk("text", { x: TANK.x + TANK.w + 7, y: yOf(TH.danger) + 3, fill: "#e0a233",
    "font-size": 8 }, svg).textContent = "DANGER";
  mk("line", { x1: TANK.x - 4, y1: yOf(TH.spill), x2: TANK.x + TANK.w + 4, y2: yOf(TH.spill),
    stroke: "#d9484a", "stroke-width": 1.4 }, svg);
  mk("text", { x: TANK.x + TANK.w + 7, y: yOf(TH.spill) + 3, fill: "#d9484a",
    "font-size": 8 }, svg).textContent = "SPILL";
  // outflow pipe + gate (tank bottom -> bottom-right)
  mk("path", { d: `M ${TANK.x + TANK.w} 160 H 250`, fill: "none", stroke: "#454d55",
    "stroke-width": 7 }, svg);
  const outflow = mk("path", { d: `M ${TANK.x + TANK.w} 160 H 250`, class: "flow",
    fill: "none", stroke: "#5a7d8c", "stroke-width": 3, "stroke-dasharray": "6 8", opacity: 0 }, svg);
  const gate = mk("rect", { x: 238, y: 150, width: 16, height: 16, fill: "#2d333a",
    stroke: "#5c656d", "stroke-width": 2, transform: "rotate(45 246 158)" }, svg);
  mk("text", { x: 246, y: 183, "text-anchor": "middle", fill: "#8b949c",
    "font-size": 9 }, svg).textContent = "GATE";
  // emergency relief / spillway (top-right), lights when engaged
  mk("path", { d: `M ${TANK.x + TANK.w} 40 H 250 V 10`, fill: "none", stroke: "#3a424a",
    "stroke-width": 5 }, svg);
  const relief = mk("path", { d: `M ${TANK.x + TANK.w} 40 H 250 V 10`, fill: "none",
    stroke: "#3fb0c4", "stroke-width": 3, "stroke-dasharray": "5 6", opacity: 0 }, svg);
  mk("text", { x: 250, y: 8, "text-anchor": "end", fill: "#5c656d",
    "font-size": 8 }, svg).textContent = "RELIEF";

  svg._refs = { water, pump, gate, inflow, outflow, relief };
  animateFlow(svg);
}

function animateFlow(svg) {
  let off = 0;
  setInterval(() => {
    off = (off + 1.4) % 14;
    for (const f of [svg._refs.inflow, svg._refs.outflow, svg._refs.relief]) {
      if (+f.getAttribute("opacity") > 0) f.setAttribute("stroke-dashoffset", -off);
    }
  }, 60);
}

function waterColor(level) {
  if (level >= TH.spill) return "#d9484a";
  if (level >= TH.danger) return "#d9484a";
  if (level >= TH.band_high) return "#c98a2e";
  return "#5a7d8c";
}

function updateMimic(svg, s) {
  const r = svg._refs; if (!r) return;
  const lvl = s.true || 0;
  r.water.setAttribute("y", yOf(lvl));
  r.water.setAttribute("height", Math.max(0, TANK.bottom - yOf(lvl)));
  r.water.setAttribute("fill", waterColor(lvl));
  r.pump.setAttribute("fill", s.pump ? "#3fb0c4" : "#2d333a");
  r.pump.setAttribute("stroke", s.pump ? "#3fb0c4" : "#5c656d");
  r.inflow.setAttribute("opacity", s.pump ? 0.9 : 0);
  r.gate.setAttribute("fill", s.gate > 0 ? "#3fb0c4" : "#2d333a");
  r.gate.setAttribute("stroke", s.gate > 0 ? "#3fb0c4" : "#5c656d");
  r.outflow.setAttribute("opacity", s.gate > 0 ? 0.9 : 0);
  // relief engaged: SIS tripped, or (undefended) level in the danger zone falling
  const relief = s.sis_trip === true || (lvl >= TH.danger);
  r.relief.setAttribute("opacity", relief ? 0.95 : 0);
}

/* ---------- analog gauge ---------- */
const G = { cx: 100, cy: 110, r: 80 };
function polar(cx, cy, r, deg) {
  const a = (deg - 180) * Math.PI / 180;    // 0%..100% -> 180°..360°
  return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
}
function arc(cx, cy, r, startPct, endPct) {
  const [x1, y1] = polar(cx, cy, r, 180 * startPct / 100);
  const [x2, y2] = polar(cx, cy, r, 180 * endPct / 100);
  return `M ${x1} ${y1} A ${r} ${r} 0 0 1 ${x2} ${y2}`;
}
function buildGauge(svg) {
  svg.innerHTML = "";
  const zones = [
    [0, TH.band_low, "#4a525a"], [TH.band_low, TH.band_high, "#5aa06a"],
    [TH.band_high, TH.danger, "#e0a233"], [TH.danger, 100, "#d9484a"],
  ];
  for (const [a, b, c] of zones)
    mk("path", { d: arc(G.cx, G.cy, G.r, a, b), fill: "none", stroke: c,
      "stroke-width": 11, "stroke-linecap": "butt" }, svg);
  // DANGER tick
  const [dx1, dy1] = polar(G.cx, G.cy, G.r - 9, 180 * TH.danger / 100);
  const [dx2, dy2] = polar(G.cx, G.cy, G.r + 7, 180 * TH.danger / 100);
  mk("line", { x1: dx1, y1: dy1, x2: dx2, y2: dy2, stroke: "#d9484a", "stroke-width": 2 }, svg);
  const needle = mk("line", { x1: G.cx, y1: G.cy, x2: G.cx, y2: G.cy - G.r + 14,
    stroke: "#ccd2d8", "stroke-width": 2.5, "stroke-linecap": "round" }, svg);
  mk("circle", { cx: G.cx, cy: G.cy, r: 5, fill: "#6b747c" }, svg);
  const val = mk("text", { x: G.cx, y: G.cy - 24, "text-anchor": "middle",
    fill: "#ccd2d8", "font-size": 26, "font-weight": 600,
    "font-family": "var(--mono)" }, svg);
  val.textContent = "--";
  svg._refs = { needle, val };
}
function updateGauge(svg, s) {
  const r = svg._refs; if (!r) return;
  const lvl = Math.max(0, Math.min(100, s.true || 0));
  const [nx, ny] = polar(G.cx, G.cy, G.r - 14, 180 * lvl / 100);
  r.needle.setAttribute("x2", nx); r.needle.setAttribute("y2", ny);
  r.val.textContent = lvl.toFixed(1);
  r.val.setAttribute("fill", lvl >= TH.danger ? "#d9484a" : (lvl >= TH.band_high ? "#e0a233" : "#ccd2d8"));
}

/* ---------- trend ---------- */
function updateTrend(svg, hist) {
  svg.innerHTML = "";
  const W = 400, H = 120;
  const yy = v => H - (Math.max(0, Math.min(100, v)) / 100) * H;
  // danger + band lines
  mk("line", { x1: 0, y1: yy(TH.danger), x2: W, y2: yy(TH.danger), stroke: "#e0a233",
    "stroke-width": 1, "stroke-dasharray": "4 4", opacity: .6 }, svg);
  mk("line", { x1: 0, y1: yy(TH.spill), x2: W, y2: yy(TH.spill), stroke: "#d9484a",
    "stroke-width": 1, opacity: .6 }, svg);
  const line = (arr, color, dash) => {
    if (arr.length < 2) return;
    const n = arr.length;
    const pts = arr.map((v, i) => `${(i / (MAXPTS - 1)) * W},${yy(v)}`).join(" ");
    mk("polyline", { points: pts, fill: "none", stroke: color, "stroke-width": 1.8,
      "stroke-dasharray": dash || "", "stroke-linejoin": "round" }, svg);
  };
  line(hist.rep, "#e0a233", "5 4");   // reported (amber, dashed)
  line(hist.tru, "#3fb0c4", "");      // true (cyan)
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
  updateGauge(el.querySelector(".gauge"), s);

  // true vs reported
  const tv = el.querySelector(".true-v"), rv = el.querySelector(".rep-v");
  tv.textContent = s.true.toFixed(1) + "%";
  rv.textContent = s.reported.toFixed(1) + "%";
  tv.className = "view-v mono true-v " + (s.true >= TH.danger ? "crit" : (s.true >= TH.band_high ? "warn" : ""));
  const lie = Math.abs(s.true - s.reported) >= 5;
  rv.className = "view-v mono rep-v " + (lie ? "warn" : "");
  el.querySelector(".view-flag").classList.toggle("hidden", !lie);

  // actuators
  const ap = el.querySelector(".act-pump"), ag = el.querySelector(".act-gate"),
        asf = el.querySelector(".act-safety");
  ap.textContent = "PUMP " + (s.pump ? "ON" : "off");
  ap.className = "act-pump " + (s.pump ? "on" : "");
  ag.textContent = "GATE " + (s.gate ?? 0) + "%";
  if (key === "high") {
    if (s.inhibit) { asf.textContent = "SAFETY INHIBITED"; asf.className = "act-safety inhib"; }
    else if (s.sis_trip) { asf.textContent = "SIS TRIPPED"; asf.className = "act-safety trip"; }
    else { asf.textContent = "SAFETY armed"; asf.className = "act-safety safe"; }
  } else {
    asf.textContent = s.inhibit ? "SAFETY INHIBITED" : "no independent SIS";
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
      + `<span class="tstat">${t.status}</span>`;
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
    updateDam("high", st.high);
    updateDam("grand", st.grand);
    updateCoverage(st.coverage || []);
    updateFeed(st.alerts || []);
    updateArch(st.high);
  };
}

/* =====================================================================
   ARCHITECTURE VIEW (D3) — cyber-physical diagram of HIGH DAM by Purdue
   level. Static structure (from MODEL.md §3 / STANDARDS.md §3) + live
   values from the same /stream payload. Attack targets carry their
   ATT&CK-for-ICS ids (STANDARDS.md §1). No value is invented: a field
   with no data shows "—".
   ===================================================================== */
const AC = {
  box: "#2d333a", ink: "#ccd2d8", dim: "#8b949c", mute: "#5c656d", line: "#454d55",
  ctrl: "#8b949c", safe: "#3fb0c4", tgt: "#d9484a", warn: "#e0a233", ok: "#5aa06a",
  water: "#5a7d8c",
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
    mk("rect", { x, y, width: w, height: 14, rx: 2, fill: "rgba(217,72,74,.14)",
      stroke: AC.tgt, "stroke-width": 1 }, g);
    txt(g, x + w / 2, y + 10.5, ids[i], { fill: AC.tgt, "font-size": 9.5,
      "text-anchor": "middle", class: "mono", "font-weight": 700 });
    x -= 4;
  }
}

function abox(svg, x, y, w, h, title, opt) {
  opt = opt || {};
  const g = mk("g", {}, svg);
  mk("rect", { x, y, width: w, height: h, rx: 3, fill: opt.fill || AC.box,
    stroke: opt.target ? AC.tgt : (opt.stroke || AC.mute),
    "stroke-width": opt.target ? 1.6 : 1,
    "stroke-dasharray": opt.target ? "5 3" : (opt.dash || "") }, g);
  if (title) txt(g, x + 8, y + 15, title, { fill: opt.titleFill || AC.ink, "font-size": 10,
    "font-weight": 700, "letter-spacing": ".05em" });
  if (opt.tags) attackTags(g, x + w - 5, y + 4, opt.tags);
  return g;
}

function buildArch() {
  const svg = document.getElementById("archSvg");
  if (!svg) return;
  svg.innerHTML = "";
  const R = ARCH.refs = {};
  const lv = (p, x, y, key, o) => (R[key] = txt(p, x, y, "—",
    Object.assign({ fill: AC.ink, "font-size": 10.5, class: "mono" }, o || {})));
  const line = (pts, o) => mk("polyline", Object.assign({ points: pts, fill: "none",
    stroke: AC.mute, "stroke-width": 1.2 }, o || {}), svg);

  const defs = mk("defs", {}, svg);
  const mkr = mk("marker", { id: "arrW", viewBox: "0 0 8 8", refX: 7, refY: 4,
    markerWidth: 7, markerHeight: 7, orient: "auto" }, defs);
  mk("path", { d: "M0 0 L8 4 L0 8 z", fill: AC.water }, mkr);

  /* --- Purdue bands --- */
  const bands = [["L3", "MONITORING / SOC", 8, 78], ["L2", "SUPERVISORY", 86, 186],
                 ["L1", "CONTROL", 214, 308], ["L0", "FIELD / PROCESS", 322, 634]];
  for (const [lvl, name, y0, y1] of bands) {
    mk("rect", { x: 4, y: y0, width: 952, height: y1 - y0, fill: "rgba(255,255,255,.018)",
      stroke: "#30373e" }, svg);
    txt(svg, 14, y0 + 22, lvl, { fill: AC.ink, "font-size": 16, "font-weight": 700 });
    txt(svg, 14, y0 + 36, name, { fill: AC.mute, "font-size": 8, "letter-spacing": ".06em" });
  }

  /* --- IEC 62443 zones --- */
  mk("rect", { x: 104, y: 84, width: 600, height: 552, fill: "none", stroke: "#4a525a",
    "stroke-dasharray": "2 4" }, svg);
  txt(svg, 110, 96, "CONTROL ZONE (L0–L2)", { fill: AC.mute, "font-size": 8,
    "letter-spacing": ".1em" });
  mk("rect", { x: 716, y: 84, width: 236, height: 552, fill: "rgba(63,176,196,.035)",
    stroke: AC.safe, "stroke-dasharray": "6 4", opacity: .8 }, svg);
  txt(svg, 724, 96, "SAFETY ZONE · ISOLATED", { fill: AC.safe, "font-size": 8,
    "letter-spacing": ".1em" });

  /* --- live source / status (L3, right) --- */
  txt(svg, 944, 30, "SOURCE: HIGH DAM (defended)", { "text-anchor": "end", "font-size": 9,
    "letter-spacing": ".06em" });
  R.status = txt(svg, 944, 46, "● waiting for stream", { "text-anchor": "end",
    "font-size": 9.5, fill: AC.mute });
  txt(svg, 944, 62, "regs 0–13 @ :5020 · S1 @ :5021", { "text-anchor": "end",
    "font-size": 8.5, fill: AC.mute, class: "mono" });

  /* --- L3: monitoring (taps the control conduit) --- */
  let g = abox(svg, 120, 16, 180, 54, "MODBUS WRITE IDS");
  txt(g, 128, 47, "passive sniff of :5020 writes");
  txt(g, 128, 61, "detect & alert (FR6) · not a barrier", { fill: AC.mute, "font-size": 8.5 });
  g = abox(svg, 320, 16, 180, 54, "PHYSICS DETECTOR");
  txt(g, 328, 47, "plant model vs reported level");
  txt(g, 328, 61, "flags a falsified view (FR3)", { fill: AC.mute, "font-size": 8.5 });
  g = abox(svg, 520, 16, 170, 54, "SOC DASHBOARD");
  txt(g, 528, 47, "this page · polls :5020/:5021");
  txt(g, 528, 61, "+ tails detector logs", { fill: AC.mute, "font-size": 8.5 });
  const tap = { stroke: AC.mute, "stroke-dasharray": "3 3" };
  for (const x of [210, 410, 605]) line(`${x},70 ${x},80`, tap);
  line("210,80 605,80", tap);
  line("415,80 415,200", tap);
  txt(svg, 421, 140, "passive tap / reads", { fill: AC.mute, "font-size": 8.5 });

  /* --- L2: supervisory --- */
  g = abox(svg, 120, 104, 210, 74, "HMI / SCADA", { target: true, tags: ["T0832"] });
  txt(g, 128, 132, "operator view = reg 5 (reported level)");
  txt(g, 128, 156, "displays:", { fill: AC.mute });
  R.hmiRep = lv(g, 174, 157, "hmiRep", { "font-size": 15, "font-weight": 700 });
  txt(g, 128, 172, "not the sensor — reg 5 is writable", { fill: AC.mute, "font-size": 8.5 });
  line("310,178 310,200", { stroke: AC.ctrl, "stroke-width": 2 });

  g = abox(svg, 500, 106, 190, 70, "CONTROL-NET HOST", { dash: "4 3" });
  txt(g, 508, 132, "any host can read/write :5020");
  txt(g, 508, 147, "no authentication (FR1/FR2 gap)", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 508, 165, "= attacker's reach", { fill: AC.tgt, "font-size": 9 });
  line("595,176 595,200", { stroke: AC.tgt, "stroke-width": 1.4, "stroke-dasharray": "4 3" });

  /* --- control conduit (Modbus/TCP :5020) --- */
  mk("line", { x1: 112, y1: 200, x2: 700, y2: 200, stroke: AC.ctrl, "stroke-width": 3.5 }, svg);
  txt(svg, 160, 211, "CONTROL CONDUIT — Modbus/TCP :5020 · unauthenticated · cleartext · flat",
    { fill: AC.dim, "font-size": 8.5, "letter-spacing": ".04em" });
  // isolation point: no route from the control conduit to the safety zone
  mk("path", { d: "M705 195 L715 205 M715 195 L705 205", stroke: AC.tgt, "stroke-width": 2 }, svg);
  txt(svg, 700, 194, "no route", { fill: AC.tgt, "font-size": 8, "text-anchor": "end" });

  /* --- L1: PLC (BPCS) --- */
  abox(svg, 120, 220, 570, 82, "PLC — BPCS level control (hysteresis)");
  line("140,200 140,220", { stroke: AC.ctrl, "stroke-width": 2 });
  g = abox(svg, 132, 240, 190, 56, "SETPOINTS", { target: true, tags: ["T0831", "T0836"] });
  txt(g, 140, 271, "reg 3 low · reg 4 high (band)");
  R.sp = lv(g, 140, 289, "sp");
  g = abox(svg, 332, 240, 170, 56, "OUTPUTS", { target: true, tags: ["T0831", "T0836"] });
  txt(g, 340, 271, "reg 1 pump · reg 2 gate cmd");
  R.out = lv(g, 340, 289, "out");
  g = abox(svg, 512, 240, 170, 56, "SAFETY TRIP reg 6", { target: true, tags: ["T0878"] });
  txt(g, 520, 271, "BPCS interlock · defeatable");
  R.trip = lv(g, 520, 289, "trip", { "font-weight": 700 });

  /* --- independent SIS (L1–L2, safety zone) --- */
  g = abox(svg, 730, 104, 208, 198, "INDEPENDENT SIS", { stroke: AC.safe, titleFill: AC.safe });
  txt(g, 738, 134, "defense/sis.py · spans L1–L2");
  txt(g, 738, 152, "own true-level feed (S0)");
  txt(g, 738, 168, "trips relief at ≥ 90 % (S1)");
  txt(g, 738, 190, "state:", { fill: AC.mute });
  R.sis = lv(g, 772, 191, "sis", { "font-weight": 700, "font-size": 12 });
  txt(g, 738, 222, "unreachable from :5020 (FR5)", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 738, 236, "so reg-6 inhibit (T0878) can't", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 738, 250, "disable it — BPCS ≠ SIS", { fill: AC.mute, "font-size": 8.5 });
  txt(g, 738, 264, "(IEC 61511 / ISA 84)", { fill: AC.mute, "font-size": 8.5 });

  /* --- safety conduit (:5021) --- */
  mk("polyline", { points: "834,302 834,450", fill: "none", stroke: AC.safe, "stroke-width": 3 }, svg);
  mk("polyline", { points: "770,380 834,380", fill: "none", stroke: AC.safe, "stroke-width": 3 }, svg);
  txt(svg, 842, 410, "SAFETY CONDUIT", { fill: AC.safe, "font-size": 8.5, "letter-spacing": ".06em" });
  txt(svg, 842, 422, ":5021 · isolated", { fill: AC.safe, "font-size": 8.5 });
  txt(svg, 842, 434, "loopback", { fill: AC.safe, "font-size": 8.5 });

  /* --- L0: field / process (control zone) --- */
  // river intake
  g = abox(svg, 120, 440, 124, 62, "RIVER INTAKE");
  txt(g, 128, 470, "catchment · reg 7", { fill: AC.mute, "font-size": 8.5 });
  R.river = lv(g, 128, 490, "river");
  line(`244,470 ${RES.x - 2},470`, { stroke: AC.water, "stroke-width": 3, "marker-end": "url(#arrW)" });
  // auxiliary pump
  mk("circle", { cx: 190, cy: 380, r: 10, fill: AC.box, stroke: AC.mute, "stroke-width": 1.5 }, svg);
  R.pumpC = svg.lastChild;
  txt(svg, 190, 403, "AUX PUMP · reg 1", { "text-anchor": "middle", "font-size": 8.5 });
  R.pump = lv(svg, 190, 416, "pump", { "text-anchor": "middle", "font-size": 9.5 });
  line(`200,380 ${RES.x - 2},380`, { stroke: AC.water, "stroke-width": 2, "marker-end": "url(#arrW)" });
  line("190,370 190,302", {});               // field wiring to PLC

  // reservoir
  mk("rect", { x: RES.x, y: resY(TH.band_high), width: RES.w,
    height: resY(TH.band_low) - resY(TH.band_high), fill: "rgba(90,160,106,.08)" }, svg);
  R.water = mk("rect", { x: RES.x + 1, y: resY(0), width: RES.w - 2, height: 0, fill: AC.water }, svg);
  mk("rect", { x: RES.x, y: RES.y, width: RES.w, height: RES.h, fill: "none", stroke: "#6b747c",
    "stroke-width": 2 }, svg);
  for (const [lvl, col, lab, dash] of [[TH.danger, AC.warn, "DANGER " + TH.danger, "3 3"],
                                       [TH.spill, AC.tgt, "SPILL " + TH.spill, ""]]) {
    mk("line", { x1: RES.x, y1: resY(lvl), x2: RES.x + RES.w, y2: resY(lvl), stroke: col,
      "stroke-width": 1.2, "stroke-dasharray": dash }, svg);
    txt(svg, RES.x + RES.w - 4, resY(lvl) + 9, lab, { fill: col, "font-size": 7.5,
      "text-anchor": "end" });
  }
  txt(svg, RES.x + RES.w / 2, RES.y + 50, "RESERVOIR", { "text-anchor": "middle",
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
  g = abox(svg, 452, 362, 196, 74, "SPILLWAY GATE", { target: true, tags: ["T0831", "T0836"] });
  txt(g, 460, 392, "cmd reg 2 · position reg 8 · limits reg 9", { "font-size": 8.5 });
  R.gate = lv(g, 460, 408, "gate");
  R.ls = lv(g, 460, 426, "ls", { "font-size": 9 });
  line("560,362 560,302", {});               // field wiring to PLC
  // downstream
  line(`560,528 690,528`, { stroke: AC.water, "stroke-width": 3, "marker-end": "url(#arrW)" });
  txt(svg, 625, 518, "DOWNSTREAM", { "text-anchor": "middle", "font-size": 8.5,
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
  txt(svg, 496, 594, "TURBINE + GENERATOR · reg 10 / 11", { "font-size": 8.5 });
  R.gen = lv(svg, 496, 610, "gen");
  txt(svg, 496, 624, "trips to 0 MW at ≥ DANGER or spill", { fill: AC.mute, "font-size": 8 });

  /* --- L0: safety zone field devices --- */
  mk("circle", { cx: 760, cy: 380, r: 10, fill: AC.box, stroke: AC.safe, "stroke-width": 1.5 }, svg);
  txt(svg, 760, 383, "LT", { "text-anchor": "middle", fill: AC.safe, "font-size": 7.5 });
  txt(svg, 744, 404, "SIS level sensor (S0)", { fill: AC.safe, "font-size": 8.5 });
  g = abox(svg, 740, 450, 196, 74, "EMERGENCY RELIEF", { stroke: AC.safe, titleFill: AC.safe });
  txt(g, 748, 478, "safety final element · SIS-driven");
  R.relief = lv(g, 748, 500, "relief", { "font-weight": 700 });
  txt(g, 748, 516, "discharges the reservoir on trip", { fill: AC.mute, "font-size": 8.5 });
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

/* ---------- tabs ---------- */
function setupTabs() {
  const show = v => {
    for (const b of document.querySelectorAll(".tab"))
      b.classList.toggle("tab-active", b.dataset.view === v);
    document.getElementById("view-ops").classList.toggle("hidden", v !== "ops");
    document.getElementById("view-arch").classList.toggle("hidden", v !== "arch");
  };
  for (const b of document.querySelectorAll(".tab"))
    b.addEventListener("click", () => {
      history.replaceState(null, "", "#" + b.dataset.view);
      show(b.dataset.view);
    });
  show(location.hash === "#arch" ? "arch" : "ops");     // deep-link: /#arch
}

window.addEventListener("DOMContentLoaded", () => {
  buildDams(); buildArch(); setupTabs(); connect();
});
