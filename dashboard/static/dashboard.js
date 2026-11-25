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
  };
}

window.addEventListener("DOMContentLoaded", () => { buildDams(); connect(); });
