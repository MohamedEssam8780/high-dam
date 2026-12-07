/* MVP13 — the site drawing: one fictional site as an engineer would draw it.
   Zones (IEC 62443 envelopes), the third-party cyber path (violet), the energy path as an
   electrical single-line diagram (aqua), and the Lowmarsh fuel-processing facility as a P&ID mimic.

   drawSite(svg, st) — st is built ONLY from real data:
     st.mode       "overview" (topology, no recorded state) | "experiment" (a recorded run at one step)
     st.dam        { name, sub, genMW|null, note }                       (experiment: from the run)
     st.hops       { vnd, ctrl, probe } -> null | "PENDING"|"ALLOW"|"DENY"|"BLOCK"|"NO_PATH"
     st.reached    Set of asset ids granted to the vendor identity so far
     st.grid       { gen, avail, loads: {id: deliveredMW | undefined (off-grid)} } | null
     st.consumer   { state: "NORMAL"|"PROTECTIVE_SHUTDOWN"|"RESTART_PENDING", gridDependent } | null
     st.live       { high:{true,gen_mw,sis_trip,spill}, grand:{...} } (overview chips) | null
   Nothing here is telemetry by itself: every state drawn is passed in by the caller. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const LOADS = {
    "LD-KESTREL": { name: "Kestrel Ward", kind: "critical", pri: "Critical", demand: 8, x: 150 },
    "LD-FENNICK": { name: "Fennick", kind: "homes", pri: "Standard", demand: 9, x: 390 },
    "LD-ASHGROVE": { name: "Ashgrove", kind: "homes", pri: "Standard", demand: 8, x: 1080 },
  };
  const LOW = { pri: "High", demand: 9 };

  function el(tag, a, p) {
    const n = document.createElementNS(NS, tag);
    if (a) for (const k in a) n.setAttribute(k, a[k]);
    if (p) p.appendChild(n);
    return n;
  }
  function t(p, x, y, s, cls, anchor) {
    const n = el("text", { x, y, class: cls || "", "text-anchor": anchor || "start" }, p);
    n.textContent = s; return n;
  }
  const f1 = v => (v == null ? "—" : (Math.round(v * 10) / 10).toFixed(1));

  /* ---------- symbols ---------- */
  function zone(svg, x, y, w, h, title, sub, cls, id) {
    const g = el("g", Object.assign({ class: "sz " + (cls || "") }, id ? { "data-zone": id } : {}), svg);
    el("rect", { x, y, width: w, height: h, rx: 4, class: "sz-box" }, g);
    t(g, x + 10, y + 18, title, "sz-t");
    if (sub) t(g, x + 10, y + 33, sub, "sz-s");
    return g;
  }
  // Access state of an asset in a run: "reached" (granted), "avail" (the policy would allow it but
  // the campaign never requested it), "denied", "blocked", or "" (no state / not in scope).
  const STATE_TXT = { reached: "access granted", avail: "allowed, not attempted", denied: "request denied", blocked: "blocked" };
  const STATE_CLS = { reached: " eq-on", avail: " eq-avail", denied: " eq-den", blocked: " eq-den" };
  function workstation(p, x, y, label, id, state) {
    const g = el("g", { class: "eq" + (STATE_CLS[state] || ""), "data-asset": id }, p);
    el("rect", { x, y, width: 44, height: 30, rx: 2, class: "eq-b" }, g);
    el("rect", { x: x + 4, y: y + 4, width: 36, height: 20, class: "eq-screen" }, g);
    el("path", { d: `M${x + 14},${y + 36} h16 M${x + 22},${y + 30} v6`, class: "eq-l" }, g);
    t(g, x, y + 54, label, "eq-t");
    t(g, x, y + 68, STATE_TXT[state] || id, state ? "eq-st eq-st-" + state : "eq-id");
    return { x, y, cx: x + 22, cy: y + 15, r: x + 44 };
  }
  function plc(p, x, y, state) {
    const g = el("g", { class: "eq" + (STATE_CLS[state] || ""), "data-asset": "PLC-01" }, p);
    el("rect", { x, y, width: 44, height: 34, rx: 2, class: "eq-b" }, g);
    for (let i = 0; i < 4; i++) el("rect", { x: x + 5 + i * 9, y: y + 6, width: 6, height: 22, class: "eq-l2" }, g);
    t(g, x + 54, y + 14, "Dam PLC", "eq-t");
    t(g, x + 54, y + 28, STATE_TXT[state] || "PLC-01, Modbus", state ? "eq-st eq-st-" + state : "eq-id");
    return { x, y, cx: x + 22, cy: y + 17 };
  }
  function generator(p, cx, cy, live) {
    const g = el("g", { class: "sym" + (live ? " sym-live" : ""), "data-node": "G1" }, p);
    el("circle", { cx, cy, r: 16, class: "sym-b" }, g);
    el("path", { d: `M${cx - 9},${cy} q4.5,-8 9,0 t9,0`, class: "sym-l" }, g);
    return g;
  }
  function transformer(p, cx, cy, live) {
    const g = el("g", { class: "sym" + (live ? " sym-live" : "") }, p);
    el("circle", { cx: cx - 6, cy, r: 10, class: "sym-b" }, g);
    el("circle", { cx: cx + 6, cy, r: 10, class: "sym-b" }, g);
    return g;
  }
  function tower(p, x, y) {
    el("path", { d: `M${x - 7},${y + 18} L${x},${y - 14} L${x + 7},${y + 18} M${x - 9},${y - 6} h18 M${x - 6},${y + 2} h12`, class: "tower" }, p);
  }
  function breaker(p, cx, cy, closed) {
    el("rect", { x: cx - 5, y: cy - 5, width: 10, height: 10, class: closed ? "brk brk-c" : "brk" }, p);
  }
  // A line segment of the energy system: double line when energised, grey dashed when not.
  function energy(p, d, on, offLabel) {
    if (on) {
      el("path", { d, class: "en" }, p);
      el("path", { d, class: "en-core" }, p);
    } else {
      el("path", { d, class: "en-off" }, p);
    }
  }
  function district(p, cx, y, id, delivered, mode) {
    const L = LOADS[id];
    const g = el("g", { class: "dst", "data-node": id }, p);
    let state = "neutral";
    if (mode === "experiment") {
      if (delivered === undefined) state = "neutral";
      else if (delivered >= L.demand - 1e-6) state = "pow";
      else if (delivered > 1e-6) state = "part";
      else state = "out";
    }
    g.classList.add("dst-" + state);
    if (L.kind === "critical") {
      el("rect", { x: cx - 30, y: y, width: 60, height: 40, class: "bld" }, g);
      el("path", { d: `M${cx},${y + 8} v18 M${cx - 9},${y + 17} h18`, class: "bld-mark" }, g);
      for (const dx of [-22, 14]) el("rect", { x: cx + dx, y: y + 26, width: 8, height: 8, class: "win" }, g);
    } else {
      for (const dx of [-34, -6, 22]) {
        el("path", { d: `M${cx + dx},${y + 16} l12,-12 l12,12 v24 h-24 z`, class: "bld" }, g);
        el("rect", { x: cx + dx + 8, y: y + 22, width: 8, height: 8, class: "win" }, g);
      }
    }
    t(g, cx, y + 56, L.name, "dst-t", "middle");
    const sub = mode === "experiment"
      ? (state === "pow" ? "Powered " : state === "part" ? "Partly shed " : "No supply ") + f1(delivered) + " of " + L.demand + " MW"
      : L.pri + " priority, " + L.demand + " MW";
    t(g, cx, y + 70, sub, "dst-s", "middle");
    return state;
  }

  /* ---------- the Lowmarsh fuel-processing facility (P&ID mimic) ---------- */
  // opts.illustration (MVP14.2, used by the Architecture cyber view): draw the same plant but WITHOUT the
  // process-controller bubble and its signal line, because there the controller is drawn as the cyber asset.
  function facility(svg, st, opts) {
    const ill = !!(opts && opts.illustration);
    const x0 = 834, y0 = 40;
    const shut = st.consumer && st.consumer.state === "PROTECTIVE_SHUTDOWN";
    const pend = st.consumer && st.consumer.state === "RESTART_PENDING";
    const g = el("g", { class: "fac" + (shut ? " fac-shut" : pend ? " fac-pend" : ""), "data-node": "CON-LOWMARSH" }, svg);
    if (!ill) {
      // controller bubble (ISA: circle with a line = shared display/control in a control room)
      const pcs = el("g", { "data-asset": "LOW-PCS-01" }, g);
      el("circle", { cx: x0 + 46, cy: y0 + 86, r: 20, class: "isa" }, pcs);
      el("line", { x1: x0 + 26, x2: x0 + 66, y1: y0 + 86, y2: y0 + 86, class: "isa-l" }, pcs);
      t(pcs, x0 + 46, y0 + 82, "PCS", "isa-t", "middle");
      t(pcs, x0 + 46, y0 + 98, "101", "isa-t", "middle");
      t(pcs, x0 + 72, y0 + 78, "Process controller", "eq-t");
      t(pcs, x0 + 72, y0 + 92, "LOW-PCS-01, 0 network conduits", "eq-id");
    }
    // storage tanks
    const tank = (x, label) => {
      el("path", { d: `M${x},${y0 + 140} q0,-14 28,-14 q28,0 28,14 v108 h-56 z`, class: "tank" }, g);
      el("path", { d: `M${x},${y0 + 150} h56`, class: "tank-l" }, g);
      t(g, x + 28, y0 + 196, label, "tag", "middle");
      t(g, x + 28, y0 + 212, "fuel", "eq-id", "middle");
    };
    tank(x0 + 28, "TK-101");
    tank(x0 + 106, "TK-102");
    // processing column with trays
    const cx = x0 + 248;
    el("rect", { x: cx - 16, y: y0 + 104, width: 32, height: 150, rx: 14, class: "tank" }, g);
    for (let i = 0; i < 6; i++) el("line", { x1: cx - 16, x2: cx + 16, y1: y0 + 128 + i * 20, y2: y0 + 128 + i * 20, class: "tank-l" }, g);
    t(g, cx + 22, y0 + 238, "C-101", "tag");
    t(g, cx + 22, y0 + 252, "processing", "eq-id");
    // heater / product line out
    el("path", { d: `M${cx + 16},${y0 + 120} h40 v60`, class: "pipe" }, g);
    el("path", { d: `M${cx + 50},${y0 + 174} l6,10 l6,-10`, class: "pipe" }, g);
    t(g, cx + 56, y0 + 198, "product", "eq-id", "middle");
    // pump P-101 (centrifugal symbol) and process piping
    const px = x0 + 196, py = y0 + 296;
    el("path", { d: `M${x0 + 56},${y0 + 248} v20 h${px - x0 - 56 - 16} M${x0 + 134},${y0 + 248} v20`, class: "pipe" }, g);
    el("path", { d: `M${px + 16},${py} h${cx - px - 16} v-42`, class: "pipe" }, g);
    el("path", { d: `M${px - 16},${y0 + 268} v${py - y0 - 268}`, class: "pipe" }, g);
    el("circle", { cx: px, cy: py, r: 16, class: "pump" }, g);
    el("path", { d: `M${px - 9},${py + 9} L${px + 12},${py} L${px - 9},${py - 9}`, class: "pump-l" }, g);
    t(g, px, py + 30, "P-101 pump", "tag", "middle");
    // control signal (dashed, ISA electric signal) from PCS to pump
    if (!ill) el("path", { d: `M${x0 + 46},${y0 + 106} V${y0 + 112} H${x0 + 186} V${py - 16}`, class: "sig" }, g);
    // state plate
    const label = !st.consumer ? "Fuel processing (configured topology)"
      : shut ? "Simulated protective shutdown" : pend ? "Restart pending" : "Running";
    const sub = !st.consumer ? "No process telemetry is modeled; only its supply state"
      : !st.consumer.gridDependent ? "Own on-site supply (negative control)"
      : shut ? "Supply below 90 % of 9 MW: pumps tripped" : "Supplied from SS-W2, High priority 9 MW";
    const pl = el("g", { class: "plate" + (shut ? " plate-crit" : pend ? " plate-warn" : "") }, g);
    el("rect", { x: x0 + 12, y: y0 + 332, width: 330, height: 46, rx: 3 }, pl);
    t(pl, x0 + 24, y0 + 352, label, "plate-t");
    t(pl, x0 + 24, y0 + 369, sub, "plate-s");
    return { feedX: x0 + 120, feedY: y0 + 380 };
  }

  /* ---------- the dam (physical plant, schematic) ---------- */
  function dam(svg, st) {
    const x0 = 560, y0 = 250;
    const g = el("g", { class: "damx" }, svg);
    el("path", { d: `M${x0},${y0 + 20} L${x0 + 20},${y0 + 110} L${x0 + 140},${y0 + 110} L${x0 + 140},${y0 + 20}`, class: "res" }, g);
    el("path", { d: `M${x0 + 4},${y0 + 46} L${x0 + 20},${y0 + 108} L${x0 + 138},${y0 + 108} L${x0 + 138},${y0 + 46} Z`, class: "water" }, g);
    el("path", { d: `M${x0 + 140},${y0 + 10} L${x0 + 160},${y0 + 10} L${x0 + 196},${y0 + 110} L${x0 + 140},${y0 + 110} Z`, class: "wall" }, g);
    el("path", { d: `M${x0 + 150},${y0 + 96} L${x0 + 214},${y0 + 120}`, class: "pipe" }, g);
    t(g, x0 - 8, y0 - 6, st.dam.name, "eq-t");
    t(g, x0 - 8, y0 + 8, st.dam.sub, "eq-id");
    t(g, x0 + 66, y0 + 84, st.dam.note || "reservoir (schematic)", "water-t", "middle");
    return { gx: x0 + 216, gy: y0 + 124 };
  }

  /* ---------- cyber hop marker ---------- */
  function hopMark(p, x, y, dec) {
    if (!dec) return;
    const g = el("g", { class: "hop hop-" + dec.toLowerCase() }, p);
    if (dec === "BLOCK") {
      el("path", { d: `M${x - 7},${y - 7} l14,14 M${x + 7},${y - 7} l-14,14`, class: "hop-x" }, g);
      t(g, x, y + 50, "Blocked by", "hop-t", "middle");
      t(g, x, y + 64, "segmentation", "hop-t", "middle");
    } else if (dec === "DENY") {
      el("circle", { cx: x, cy: y, r: 6, class: "hop-c" }, g);
      el("path", { d: `M${x - 4},${y + 4} l8,-8`, class: "hop-x2" }, g);
    } else if (dec === "ALLOW") {
      el("circle", { cx: x, cy: y, r: 5, class: "hop-ok" }, g);
    }
  }

  function drawSite(svg, st) {
    svg.innerHTML = "";
    svg.setAttribute("viewBox", "0 0 1200 724");
    const root = svg;
    svg = el("g", { transform: "translate(0,24)" }, root);
    const exp = st.mode === "experiment";
    const hops = st.hops || {};
    const reached = st.reached || new Set();

    // ---- zones ----
    zone(svg, 16, 40, 176, 190, "Corvane (vendor)", "Third party, external", "sz-ext", "Z-VENDOR");
    zone(svg, 206, 40, 176, 190, "Remote-access DMZ", "Meridian, Purdue 3.5", "", "Z-DMZ");
    zone(svg, 396, 40, 420, 190, "Dam control zone", "Purdue 0 to 2, Modbus/TCP", "", "Z-DAM-CTRL");
    const sis = st.sis || null;   // {present, trips} in experiment mode; null = topology only
    zone(svg, 396, 244, 150, 150, "Safety zone", sis && !sis.present ? "HIGH DAM only" : "Independent SIS-01",
      sis && !sis.present ? "sz-absent" : "", "Z-DAM-SAFETY");
    zone(svg, 830, 40, 354, 390, "Lowmarsh Fuel Processing Facility", "Separate owner, network isolated", "sz-iso", "Z-CONSUMER");
    zone(svg, 16, 444, 1168, 244, "REGION WEST grid", "Energy only: no network, no conduit", "sz-grid", "Z-GRID");

    // ---- cyber assets ----
    const as = st.assetState || {};
    const sOf = id => as[id] || (reached.has(id) ? "reached" : "");
    const ws = workstation(svg, 40, 80, "Support workstation", "VND-WS-01", "");
    const gw = workstation(svg, 236, 80, "Jump host", "GW-RA-01", sOf("GW-RA-01"));
    const ews = workstation(svg, 430, 80, "Engineering WS", "EWS-01", sOf("EWS-01"));
    const his = workstation(svg, 560, 80, "Historian", "HIS-01", sOf("HIS-01"));
    workstation(svg, 690, 80, "Operator HMI", "HMI-01", sOf("HMI-01"));
    const pl = plc(svg, 430, 166, sOf("PLC-01"));
    // SIS-01 (no conduit). In a recorded run its state follows the selected dam:
    // GRAND DAM has no SIS; HIGH DAM's SIS is active and its recorded trip count is shown.
    const sg = el("g", { class: "eq sis" + (sis ? (sis.present ? " sis-on" : " sis-absent") : ""), "data-asset": "SIS-01" }, svg);
    el("rect", { x: 410, y: 290, width: 44, height: 34, rx: 2, class: "eq-b" }, sg);
    t(sg, 432, 312, "SIS", "eq-t", "middle");
    if (sis && !sis.present) {
      t(sg, 462, 302, "Not present", "eq-t");
      t(sg, 462, 316, "on GRAND DAM", "eq-id");
      t(sg, 410, 345, "HIGH DAM's safety system;", "eq-id"); t(sg, 410, 359, "this run has none", "eq-id");
    } else if (sis && sis.present) {
      t(sg, 462, 302, "Active", "eq-t sis-act");
      t(sg, 462, 316, "on HIGH DAM", "eq-id");
      t(sg, 410, 345, "Own sensor, isolated;", "eq-id");
      t(sg, 410, 359, sis.trips == null ? "trip count not recorded" : "tripped " + sis.trips + (sis.trips === 1 ? " time" : " times") + " this run", "eq-id");
    } else {
      t(sg, 410, 345, "SIS-01: own sensor,", "eq-id"); t(sg, 410, 359, "no network path in", "eq-id");
    }

    // ---- cyber path (violet) ----
    const cy = 95;
    const cyCls = st.mode === "overview" ? "cy" : (hops.vnd ? "cy" : "cy cy-idle");
    el("path", { d: `M${ws.r},${cy} H${gw.x}`, class: cyCls + (hops.vnd === "DENY" ? " cy-cut" : ""), "data-conduit": "C-VND-DMZ" }, svg);
    hopMark(svg, 199, cy, hops.vnd);
    const ctrlOn = st.mode === "overview" || (hops.ctrl && hops.ctrl !== "PENDING");
    el("path", { d: `M${gw.r},${cy} H${ews.x - 6}`, class: (ctrlOn ? "cy" : "cy cy-idle") + (hops.ctrl === "BLOCK" ? " cy-cut" : ""), "data-conduit": "C-DMZ-CTRL" }, svg);
    hopMark(svg, 389, cy, hops.ctrl);
    // the branch to the PLC follows the PLC write decision itself (least privilege can allow a
    // historian read into the zone while denying the PLC write)
    const plcOn = st.mode === "overview" || hops.plc === "ALLOW";
    el("path", { d: `M412,${cy} V${pl.cy} H${pl.x - 6}`, class: plcOn ? "cy" : "cy cy-idle", "data-conduit": "C-DMZ-CTRL", "data-branch": "PLC-01" }, svg);
    if (hops.plc === "DENY") {
      hopMark(svg, 418, pl.cy, "DENY");
      t(svg, 494, pl.cy + 44, "PLC write denied", "hop-d");
    }
    // shared-vendor probe toward Lowmarsh: no conduit exists, the line stops at the envelope
    el("path", { d: `M258,80 V6 H824`, class: "cy cy-probe" + (exp && !hops.probe ? " cy-idle" : ""), "data-kind": "probe" }, svg);
    el("path", { d: `M826,-4 v20`, class: "nopath" }, svg);
    t(svg, 270, -6, exp && hops.probe ? "Probe toward Lowmarsh: no path (no conduit exists)" : "Any attempt toward Lowmarsh ends here: no conduit exists", "cy-t");
    // business tie (vendor of record): a business dependency, never access
    el("path", { d: `M104,40 V26 H1000 V40`, class: "biz" }, svg);
    t(svg, 836, 20, "Business tie only: same vendor, no access", "biz-t");
    t(svg, 30, 216, st.mode === "overview" ? "Vendor access RA-CORVANE-DAM" : "Cyber path this run", "cy-t");

    // ---- dam + generator ----
    const d = dam(svg, st);
    const gen = st.grid ? st.grid.gen : null;
    const genOn = st.mode === "overview" ? true : gen > 0.05;
    generator(svg, d.gx, d.gy, genOn);
    t(svg, d.gx - 22, d.gy + 4, "G1 " + (exp ? "" : "hydro generator"), "eq-t", "end");
    if (exp) t(svg, d.gx - 22, d.gy + 20, f1(gen) + " MW available", "mw", "end");

    // ---- single-line diagram (energy, aqua) ----
    const busY = 520;
    transformer(svg, d.gx, 470, genOn);
    energy(svg, `M${d.gx},${d.gy + 16} V460`, genOn);
    energy(svg, `M${d.gx},480 V${busY}`, genOn);
    // transmission line TL-W1 running both ways on the backbone
    const left = 120, right = 1080;
    // The model is an aggregate balance (no per-line flows), so the backbone is drawn energised
    // whenever any supply is available; only the generator stub and each feeder follow the numbers.
    const busOn = st.mode === "overview" || (st.grid && st.grid.avail > 0.05);
    energy(el("g", { "data-node": "TL-W1" }, svg), `M${left},${busY} H${right}`, busOn);
    for (const x of [420, 520, 620, 860]) tower(svg, x, busY - 22);
    t(svg, 450, busY - 40, "TL-W1 to the substations, capacity 70 MW (configured)", "en-t");
    // tie line import
    energy(el("g", { "data-node": "TL-W2" }, svg), `M24,${busY} H${left}`, true);
    t(svg, 26, busY - 10, "TL-W2 import 8 MW", "en-t");
    t(svg, 26, busY + 18, "(configured reserve)", "eq-id");
    // substations
    const sub = (x, name) => {
      const sg2 = el("g", { "data-node": name }, svg);
      breaker(sg2, x, busY, true);
      el("rect", { x: x - 30, y: busY + 22, width: 60, height: 22, rx: 2, class: "ss" }, sg2);
      t(sg2, x, busY + 37, name, "eq-t", "middle");
      el("path", { d: `M${x},${busY + 5} V${busY + 22}`, class: "en-thin" }, sg2);
    };
    sub(270, "SS-W1"); sub(954, "SS-W2");
    const loads = st.grid ? st.grid.loads : {};
    const feeder = (fromX, toX, id) => {
      const v = loads[id];
      const on = st.mode === "overview" || (v !== undefined && v > 1e-6);
      energy(el("g", { "data-node": id + "-feeder" }, svg), `M${fromX},${busY + 44} V${busY + 62} H${toX} V${busY + 74}`, on);
      return district(svg, toX, busY + 76, id, v, st.mode);
    };
    feeder(270, LOADS["LD-KESTREL"].x, "LD-KESTREL");
    feeder(270, LOADS["LD-FENNICK"].x, "LD-FENNICK");
    feeder(954, LOADS["LD-ASHGROVE"].x, "LD-ASHGROVE");
    // feeder up into the facility (physical dependency PHY-WEST-LOWMARSH)
    const lowV = loads["CON-LOWMARSH"];
    const lowOn = st.mode === "overview" || (lowV !== undefined && lowV > 1e-6);
    const fac = facility(svg, st);
    if (!st.consumer || st.consumer.gridDependent) {
      energy(el("g", { "data-node": "CON-LOWMARSH-feeder" }, svg), `M954,${busY - 5} V${fac.feedY + 2}`, lowOn);
      t(svg, 964, 472, exp ? "Feeder " + f1(lowV) + " of 9 MW" : "Feeder, High priority 9 MW", "en-t");
      t(svg, 964, 486, "electricity only", "eq-id");
    } else {
      el("path", { d: `M954,${busY - 5} V${fac.feedY + 2}`, class: "en-off", "data-node": "CON-LOWMARSH-feeder" }, svg);
      t(svg, 962, 470, "Disconnected: own supply", "en-t");
    }
    // provenance
    t(svg, 1184, 696, st.provenance || "", "prov", "end");
  }

  window.drawSite = drawSite;
  window.drawFacility = facility;   // MVP14.2: the same fuel-plant component, reused by the Architecture tab
})();
