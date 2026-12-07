/* MVP14 — Architecture & attack visibility (merged into the #arch tab).
   Draws ONLY what the data contains:
     * zones, assets, conduits, dependencies  -> /api/topology (generated from crosszone/model.py)
     * every request edge, decision, time     -> recorded campaign events of the selected run (/api/mvp12)
     * generation, delivered and unserved MW  -> recorded grid steps of the selected run
   Layout coordinates are the only thing defined here. No edge is drawn that has no recorded event,
   and no conduit is drawn that the model does not contain. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const GROUPS = [
    ["Vendor campaign under", [["S1", "Permissive"], ["S4", "Least privilege"], ["S2", "Segmented"],
      ["S5", "Monitored"], ["S3", "Segmented and monitored"]]],
    ["No cyber path", [["P1", "Physical only"], ["P2", "Physical only, SIS dam"], ["N1", "Negative control"]]],
  ];
  const NAME = Object.fromEntries(GROUPS.flatMap(g => g[1]));
  const A4 = "A4 (unauthorized PLC parameter write, T0836)";
  const STATE_TXT = { NORMAL: "Running", PROTECTIVE_SHUTDOWN: "Simulated protective shutdown", RESTART_PENDING: "Restart pending" };
  const DEC = { ALLOW: "allowed", DENY: "denied", BLOCK: "blocked", NO_PATH: "no path" };
  // presentation only: where each zone and asset sits in the drawing
  const ZPOS = {
    "Z-VENDOR": { x: 16, y: 40, w: 190, h: 220 }, "Z-DMZ": { x: 236, y: 40, w: 190, h: 220 },
    "Z-DAM-CTRL": { x: 456, y: 40, w: 440, h: 220 }, "Z-DAM-SAFETY": { x: 456, y: 290, w: 220, h: 110 },
    "Z-CONSUMER": { x: 910, y: 40, w: 284, h: 530 },
  };
  const APOS = {
    "VND-WS-01": [50, 100], "GW-RA-01": [270, 100], "EWS-01": [520, 84], "HIS-01": [650, 84], "HMI-01": [780, 84],
    "PLC-01": [520, 176], "SIS-01": [490, 326], "LOW-PCS-01": [940, 100],
  };
  // short display names (presentation only; the model ID is always shown next to them)
  const SHORT = { "VND-WS-01": "Vendor workstation", "GW-RA-01": "Jump host", "EWS-01": "Engineering WS", "HIS-01": "Historian",
    "HMI-01": "Operator HMI", "PLC-01": "Dam PLC", "SIS-01": "Independent SIS", "LOW-PCS-01": "Process controller" };
  const ZSHORT = { "Z-VENDOR": "Corvane (vendor)", "Z-DMZ": "Remote-access DMZ", "Z-DAM-CTRL": "Dam control zone",
    "Z-DAM-SAFETY": "Dam safety zone", "Z-CONSUMER": "Lowmarsh OT, separate owner" };
  let TOPO = null, DATA = null, loading = null, built = false, timer = null;
  const sel = { sid: "S1", seed: 0, step: 0, pick: null };

  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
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
  const run = () => DATA.runs[sel.sid].find(r => r.seed === sel.seed);
  const zoneOf = id => TOPO.zones.find(z => z.id === id);
  const assetOf = id => TOPO.assets.find(a => a.id === id);
  const conduitBetween = (za, zb) => TOPO.conduits.find(c => c.zones.includes(za) && c.zones.includes(zb));
  const cyberEvents = r => (r.events || []).filter(e => e.type !== "MONITOR_ALERT");

  function load() {
    if (!loading) loading = Promise.all([fetch("/api/topology").then(r => r.json()), fetch("/api/mvp12").then(r => r.json())])
      .then(([tp, d]) => { if (d.error) throw new Error(d.error); TOPO = tp; DATA = d; });
    return loading;
  }

  /* ---------------- controls ---------------- */
  function buildControls() {
    const box = document.getElementById("avScen");
    for (const [label, items] of GROUPS) {
      const g = document.createElement("div");
      g.className = "grp"; g.setAttribute("role", "group"); g.setAttribute("aria-label", label);
      const k = document.createElement("span"); k.className = "grp-k"; k.textContent = label; g.appendChild(k);
      for (const [sid, name] of items) {
        const b = document.createElement("button");
        b.type = "button"; b.dataset.sid = sid; b.setAttribute("role", "radio"); b.textContent = name;
        b.addEventListener("click", () => { sel.sid = sid; history.replaceState(null, "", "#arch/" + sid); renderAll(); });
        g.appendChild(b);
      }
      box.appendChild(g);
    }
    const seed = document.getElementById("avSeed");
    seed.innerHTML = DATA.runs[sel.sid].map(r => '<option value="' + r.seed + '">' + r.seed + "</option>").join("");
    seed.addEventListener("change", () => { sel.seed = +seed.value; renderAll(); });
    const rng = document.getElementById("avStep");
    rng.addEventListener("input", () => { stop(); sel.step = +rng.value; renderStep(); });
    document.getElementById("avPlay").addEventListener("click", () => (timer ? stop() : play()));
    document.getElementById("avBack").addEventListener("click", () => { stop(); sel.step = Math.max(0, sel.step - 1); renderStep(); });
    document.getElementById("avFwd").addEventListener("click", () => { stop(); sel.step = Math.min(run().steps.length - 1, sel.step + 1); renderStep(); });
    document.getElementById("avPage").addEventListener("click", ev => {
      const n = ev.target.closest("[data-pick]");
      if (n) { sel.pick = n.getAttribute("data-pick"); renderDetail(); }
    });
    document.getElementById("avPage").addEventListener("keydown", ev => {
      const n = ev.target.closest("[data-pick]");
      if (n && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); sel.pick = n.getAttribute("data-pick"); renderDetail(); }
    });
    document.getElementById("avWalk").addEventListener("click", ev => {
      const li = ev.target.closest("[data-t]");
      if (!li || li.dataset.t === "") return;
      const S = run().steps, tt = +li.dataset.t;
      let i = S.findIndex(s => s.t >= tt); if (i < 0) i = S.length - 1;
      stop(); sel.step = i; renderStep();
    });
  }
  function play() {
    if (sel.step >= run().steps.length - 1) sel.step = 0;
    const b = document.getElementById("avPlay"); b.textContent = "Pause"; b.setAttribute("aria-pressed", "true");
    timer = setInterval(() => { if (sel.step >= run().steps.length - 1) { stop(); return; } sel.step++; renderStep(); }, 450);
  }
  function stop() {
    if (timer) clearInterval(timer);
    timer = null;
    const b = document.getElementById("avPlay");
    if (b) { b.textContent = "Play"; b.setAttribute("aria-pressed", "false"); }
  }
  const pickAttrs = (id, label) => ({ "data-pick": id, tabindex: 0, role: "button", "aria-label": label + ": show details" });

  /* Fuel-plant shapes shared by both diagrams: two storage tanks + a processing column (+ pump in the cyber view).
     In the cyber view it is an ILLUSTRATION of the facility type only: no data-asset, not clickable, no lines into it. */
  function fuelPlant(p, lx, busY, pump, cls) {
    for (const dx of [-30, -6]) el("path", { d: `M${lx + dx},${busY + 128} q0,-8 10,-8 q10,0 10,8 v32 h-20 z`, class: cls }, p);
    el("rect", { x: lx + 20, y: busY + 112, width: 10, height: 48, rx: 4, class: cls }, p);
    if (pump) {
      el("path", { d: `M${lx - 20},${busY + 160} v6 h${44} v-6`, class: "av-pipe" }, p);
      el("circle", { cx: lx + 2, cy: busY + 174, r: 6, class: cls }, p);
      el("path", { d: `M${lx - 1},${busY + 177} l6,-3 l-6,-3`, class: "av-pipe" }, p);
    }
  }

  /* ---------------- A. cyber access architecture ---------------- */
  function drawCyber(r, T) {
    const svg = document.getElementById("avCyber");
    svg.innerHTML = "";
    svg.setAttribute("viewBox", "0 0 1200 612");
    const root = el("g", { transform: "translate(0,10)" }, svg);
    const evs = cyberEvents(r);
    const past = evs.filter(e => e.t <= T);
    const cfgId = DATA.scenarios[sel.sid].config;
    const cfg = cfgId ? TOPO.configs[cfgId] : null;
    // zones (from the model)
    for (const z of TOPO.zones) {
      const p = ZPOS[z.id];
      if (!p) continue;   // Z-GRID carries energy only: it belongs to diagram B
      const iso = z.id === "Z-CONSUMER";
      const absent = z.id === "Z-DAM-SAFETY" && DATA.scenarios[sel.sid].dam !== "HIGH";
      const g = el("g", Object.assign({ class: "sz" + (iso ? " sz-iso" : "") + (z.id === "Z-VENDOR" ? " sz-ext" : "") + (absent ? " sz-absent" : ""), "data-zone": z.id }, pickAttrs("zone:" + z.id, z.name)), root);
      el("rect", { x: p.x, y: p.y, width: p.w, height: p.h, rx: 4, class: "sz-box" }, g);
      t(g, p.x + 10, p.y + 18, ZSHORT[z.id] || z.name, "sz-t");
      t(g, p.x + 10, p.y + 33, (z.purdue === "external" ? "External" : "Purdue " + z.purdue) + (absent ? ", not on GRAND DAM" : ""), "sz-s");
    }
    // assets (from the model) with their state in this run at time T
    const state = {};
    for (const e of past) {
      if (e.decision === "ALLOW") state[e.dst_asset] = "reached";
      else if (state[e.dst_asset] !== "reached" && (e.decision === "DENY" || e.decision === "BLOCK")) state[e.dst_asset] = e.decision === "DENY" ? "denied" : "blocked";
    }
    if (cfg && evs.length) {
      const requested = new Set(evs.map(e => e.dst_asset));
      const ctrlBlocked = cfg.blocked_conduits.includes("C-DMZ-CTRL");
      for (const a of cfg.relationship.allowed_targets)
        if (!requested.has(a) && !state[a] && !(a !== "GW-RA-01" && ctrlBlocked)) state[a] = "avail";
    }
    const ST = { reached: "reached", avail: "allowed, not attempted", denied: "request denied", blocked: "blocked" };
    for (const a of TOPO.assets) {
      const pos = APOS[a.id];
      if (!pos) continue;
      const [x, y] = pos;
      const s = state[a.id] || "";
      const g = el("g", Object.assign({ class: "eq av-node" + ({ reached: " eq-on", avail: " eq-avail", denied: " eq-den", blocked: " eq-den" }[s] || ""), "data-asset": a.id }, pickAttrs("asset:" + a.id, a.name)), root);
      if (a.id === "SIS-01" && DATA.scenarios[sel.sid].dam !== "HIGH") g.classList.add("sis-absent");
      el("rect", { x, y, width: 44, height: 32, rx: 2, class: "eq-b" }, g);
      t(g, x + 22, y + 20, a.id.split("-")[0], "av-tag", "middle");
      t(g, x, y + 48, SHORT[a.id] || a.name, "eq-t");
      t(g, x, y + 62, ST[s] || a.id, s ? "eq-st eq-st-" + s : "eq-id");
    }
    // conduits (from the model): the only places a cyber path can cross a zone boundary
    const mid = (za, zb) => {
      const a = ZPOS[za], b = ZPOS[zb];
      return a.x < b.x ? (a.x + a.w + b.x) / 2 : (b.x + b.w + a.x) / 2;
    };
    const cy = 116;
    for (const c of TOPO.conduits) {
      const [za, zb] = c.zones, x = mid(za, zb);
      const crossing = past.filter(e => e.src_zone !== e.dst_zone && (conduitBetween(e.src_zone, e.dst_zone) || {}).id === c.id);
      const blocked = cfg && cfg.blocked_conduits.includes(c.id);
      const used = crossing.some(e => e.decision === "ALLOW");
      const g = el("g", Object.assign({ class: "av-conduit", "data-conduit": c.id }, pickAttrs("conduit:" + c.id, "Conduit " + c.id)), root);
      el("rect", { x: x - 8, y: cy - 14, width: 16, height: 28, rx: 2, class: "av-gate" + (blocked ? " av-gate-blk" : used ? " av-gate-on" : "") }, g);
      if (blocked) el("path", { d: `M${x - 7},${cy - 7} l14,14 M${x + 7},${cy - 7} l-14,14`, class: "hop-x" }, g);
      t(g, x, 226, c.id, "av-cid", "middle");
      t(g, x, 240, blocked ? "blocked" : "boundary", blocked ? "hop-t" : "eq-id", "middle");
    }
    // request edges: one per recorded event (none for a run without a campaign)
    const ctr = id => { const p = APOS[id]; return p ? [p[0] + 22, p[1] + 16] : null; };
    const busX = ZPOS["Z-DAM-CTRL"].x + 20;
    for (const e of evs) {
      const later = e.t > T;
      const cls = "av-edge av-" + e.decision.toLowerCase() + (later ? " av-later" : "");
      const s = ctr(e.src_asset), d = ctr(e.dst_asset);
      if (!s || !d) continue;
      let path;
      if (e.dst_zone === "Z-CONSUMER") {
        // no conduit exists: the attempt is drawn as a stub that ends at the Lowmarsh boundary
        const edge = ZPOS["Z-CONSUMER"].x - 4;
        path = `M${s[0]},${s[1] - 16} V20 H${edge}`;
        el("path", { d: path, class: cls + " av-probe", "data-edge": e.src_asset + ">" + e.dst_asset, "data-kind": "probe" }, root);
        el("path", { d: `M${edge + 2},10 v22`, class: "nopath" }, root);
        t(root, 480, 14, "Recorded attempt toward Lowmarsh at t " + fmt(e.t) + " s: no path, no conduit exists", "cy-t" + (later ? " av-later" : ""));
        continue;
      }
      if (e.src_zone === e.dst_zone) path = `M${s[0] + 22},${s[1]} H${d[0] - 22}`;
      else if (e.dst_zone === "Z-DAM-CTRL") path = `M${s[0] + 22},${cy} H${busX} V${d[1]} H${d[0] - 22}`;
      else path = `M${s[0] + 22},${cy} H${d[0] - 22}`;
      el("path", { d: path, class: cls, "data-edge": e.src_asset + ">" + e.dst_asset, "data-conduit": (conduitBetween(e.src_zone, e.dst_zone) || {}).id || "" }, root);
      if (!later && e.decision === "DENY") {
        el("circle", { cx: d[0] - 30, cy: d[1], r: 6, class: "hop-c" }, root);
        el("path", { d: `M${d[0] - 34},${d[1] + 4} l8,-8`, class: "hop-x2" }, root);
      }
    }
    if (!evs.length) t(root, 30, 286, "No vendor campaign in this run: the conduits exist in the model but carry no request.", "eq-id");
    // Lowmarsh: separate OT environment, its electrical feed, and the not-modeled concept
    const Z = ZPOS["Z-CONSUMER"];
    // MVP14.2: the SAME fuel-plant component as the Propagation experiment (site.js facility()), in
    // illustration mode (no controller bubble, no signal line), scaled into the Lowmarsh zone. Inert:
    // aria-hidden, no pointer events, no data-asset/data-pick, and no line is drawn into it.
    const ill = el("g", { class: "av-illus", "aria-hidden": "true", "data-illustration": "fuel-plant",
      transform: `translate(${Z.x + 14 - 846 * 0.78},${Z.y + 172 - 144 * 0.78}) scale(0.78)` }, root);
    if (window.drawFacility) window.drawFacility(ill, { consumer: { state: r.consumer_states[sel.step], gridDependent: r.consumer_grid_dependent } }, { illustration: true });
    t(root, Z.x + 12, Z.y + 158, "Fuel plant: illustration only, not cyber assets", "eq-id");
    t(root, Z.x + 12, Z.y + 410, "No configured cyber path to Lowmarsh", "av-nopath");
    t(root, Z.x + 12, Z.y + 428, "0 conduits in the model. Only its process", "eq-id");
    t(root, Z.x + 12, Z.y + 442, "controller is modeled; no engineering", "eq-id");
    t(root, Z.x + 12, Z.y + 456, "or programming host exists in the model.", "eq-id");
    const nm = el("g", Object.assign({ class: "av-notmod" }, pickAttrs("concept:lowmarsh-vendor", "Not modeled concept")), root);
    el("rect", { x: Z.x + 10, y: Z.y + 470, width: Z.w - 20, height: 64, rx: 3 }, nm);
    t(nm, Z.x + 20, Z.y + 490, "Not modeled (proposed only)", "av-nm-t");
    t(nm, Z.x + 20, Z.y + 506, "A vendor remote-access relationship to", "eq-id");
    t(nm, Z.x + 20, Z.y + 520, "Lowmarsh would need its own boundary.", "eq-id");
    el("path", { d: `M${Z.x + 120},${Z.y + Z.h} v22`, class: "en-thin" }, root);
    t(root, Z.x + 112, Z.y + Z.h + 18, "power feed from SS-W2 (physical, not a network)", "en-t", "end");
  }

  function weakness(r) {
    const cfgId = DATA.scenarios[sel.sid].config;
    if (!cfgId) return "No vendor campaign in this run. The dam event (the effect of " + A4 + ") is applied inside the dam zone, so the cyber architecture carries no request.";
    const c = TOPO.configs[cfgId], rel = c.relationship, least = TOPO.configs["B-LEAST-PRIV"].relationship;
    const ctrl = rel.allowed_targets.filter(a => (assetOf(a) || {}).zone === "Z-DAM-CTRL");
    return "Modeled weakness (a simulated policy assumption, not a software vulnerability or CVE): under " + c.name.toLowerCase() +
      ", relationship " + rel.id + " lets the vendor identity " + rel.service_identity + " reach " + ctrl.length + " control-zone asset" + (ctrl.length === 1 ? "" : "s") +
      " (" + ctrl.join(", ") + ") with " + rel.allowed_actions.join(", ").replace(/_/g, " ") + "; session approval: " + rel.session_approval.replace("_", " ") + "." +
      (c.blocked_conduits.length ? " Segmentation blocks conduit " + c.blocked_conduits.join(", ") + "." : "") +
      " The minimum maintenance scope in this model is the least-privilege configuration: " + least.allowed_actions.join(", ").replace(/_/g, " ") +
      " on " + least.allowed_targets.join(", ") + ". The campaign assumes the vendor session is abused with its own valid account (T0859).";
  }

  /* ---------------- B. energy and physical dependency ---------------- */
  function drawEnergy(r) {
    const svg = document.getElementById("avEnergy");
    svg.innerHTML = "";
    svg.setAttribute("viewBox", "0 0 1200 372");
    const s = r.steps[sel.step];
    const G = TOPO.grid;
    const busY = 110;
    const genOn = s.gen > 0.05;
    const line = (d, on, id, label) => {
      const g = el("g", Object.assign({ class: "av-line", "data-node": id }, pickAttrs("energy:" + id, label)), svg);
      if (on) {
        el("path", { d, class: "en" }, g); el("path", { d, class: "en-core" }, g);
        el("path", { d, class: "en-flow" }, g);   // moving dashes: only where the run delivers power
      } else el("path", { d, class: "en-off" }, g);
      return g;
    };
    // generator
    const gx = 90;
    const gg = el("g", Object.assign({ class: "sym" + (genOn ? " sym-live" : ""), "data-node": "G1" }, pickAttrs("energy:G1", "Generator G1")), svg);
    el("circle", { cx: gx, cy: busY - 50, r: 18, class: "sym-b" }, gg);
    el("path", { d: `M${gx - 10},${busY - 50} q5,-9 10,0 t10,0`, class: "sym-l" }, gg);
    t(svg, gx, busY - 80, "G1, " + (DATA.scenarios[sel.sid].dam === "HIGH" ? "HIGH" : "GRAND") + " DAM", "eq-t", "middle");
    t(svg, gx + 26, busY - 46, fmt(s.gen) + " MW", "mw");
    line(`M${gx},${busY - 32} V${busY}`, genOn, "TL-W1-stub", "Generator connection");
    const su = el("g", { class: "av-illus", "aria-hidden": "true", "data-illustration": "step-up" }, svg);
    el("circle", { cx: gx, cy: busY - 20, r: 7, class: "av-xfmr" }, su);
    el("circle", { cx: gx, cy: busY - 10, r: 7, class: "av-xfmr" }, su);
    // backbone: available to the region (aggregate)
    const right = 1110;
    line(`M50,${busY} H${right}`, s.avail > 0.05, G.dam_line.id, "Transmission line " + G.dam_line.id);
    t(svg, 300, busY - 14, G.dam_line.id + ": dam power available " + fmt(Math.min(s.gen, G.dam_line.cap_mw)) + " of " + G.dam_line.cap_mw + " MW capacity", "en-t");
    // import tie
    line(`M20,${busY + 40} H50 V${busY}`, G.reserve_line.import_mw > 0, G.reserve_line.id, "Import tie " + G.reserve_line.id);
    t(svg, 20, busY + 58, G.reserve_line.id + " import " + G.reserve_line.import_mw + " MW", "en-t");
    // substations and loads (from the model)
    const subs = [...new Set(G.loads.map(l => l.substation))].sort();
    const sx = { [subs[0]]: 380, [subs[1]]: 820 };
    for (const ss of subs) {
      const x = sx[ss];
      el("path", { d: `M${x},${busY + 5} V${busY + 22}`, class: "en-thin" }, svg);
      const mine = G.loads.filter(l => l.substation === ss);
      mine.forEach((l, i) => {
        const lx = x - 120 + i * 240 / Math.max(1, mine.length - 1 || 1) * (mine.length > 1 ? 1 : 0) + (mine.length === 1 ? 120 : 0);
        const got = s.loads[l.id];
        const on = got !== undefined && got > 1e-6;
        line(`M${x},${busY + 46} V${busY + 92} H${lx} V${busY + 112}`, on, l.id + "-feeder", "Feeder to " + l.name);
        const lg = el("g", Object.assign({ class: "av-load", "data-node": l.id }, pickAttrs("energy:" + l.id, l.name)), svg);
        const state = got === undefined ? "off" : got >= l.demand_mw - 1e-6 ? "pow" : got > 1e-6 ? "part" : "out";
        lg.classList.add("dst-" + state);
        if (l.id === "CON-LOWMARSH") {
          fuelPlant(lg, lx, busY, false, "bld");
          t(lg, lx, busY + 176, "Lowmarsh petroleum facility", "dst-t", "middle");
        } else {
          el("rect", { x: lx - 24, y: busY + 118, width: 48, height: 40, class: "bld" }, lg);
          if (l.priority === "CRITICAL") el("path", { d: `M${lx},${busY + 126} v22 M${lx - 11},${busY + 137} h22`, class: "bld-mark" }, lg);
          t(lg, lx, busY + 176, l.name.split(" ")[0] + (l.priority === "CRITICAL" ? " (critical)" : ""), "dst-t", "middle");
        }
        t(lg, lx, busY + 192, got === undefined ? "own supply, off the grid" : fmt(got) + " of " + l.demand_mw + " MW delivered", "dst-s", "middle");
        if (got !== undefined && l.demand_mw - got > 1e-6) t(lg, lx, busY + 207, fmt(l.demand_mw - got) + " MW unavailable", "dst-s av-unserved", "middle");
        if (l.id === "CON-LOWMARSH") {
          const cs = r.consumer_states[sel.step];
          t(lg, lx, busY + 224, STATE_TXT[cs], cs === "PROTECTIVE_SHUTDOWN" ? "av-shut" : "eq-id", "middle");
        }
      });
      const gbox = el("g", Object.assign({ class: "av-ss", "data-node": ss }, pickAttrs("energy:" + ss, "Substation " + ss)), svg);
      el("rect", { x: x - 5, y: busY - 5, width: 10, height: 10, class: "brk brk-c" }, gbox);
      // substation yard (visual only): fence, busbar and a transformer symbol. No new value or line.
      el("rect", { x: x - 40, y: busY + 14, width: 80, height: 42, rx: 2, class: "av-yard" }, gbox);
      el("path", { d: `M${x - 28},${busY + 22} H${x + 28}`, class: "av-busbar" }, gbox);
      el("circle", { cx: x - 6, cy: busY + 36, r: 9, class: "av-xfmr" }, gbox);
      el("circle", { cx: x + 6, cy: busY + 36, r: 9, class: "av-xfmr" }, gbox);
      t(gbox, x - 46, busY + 40, ss, "eq-t", "end");
      t(svg, x + 46, busY + 40, G.substation_caps && G.substation_caps[ss] != null ? "limit " + G.substation_caps[ss] + " MW" : "no limit configured", "eq-id");
    }
    t(svg, 1190, 364, "Physical and electrical dependency only: no network link is drawn here.", "prov", "end");
  }

  /* ---------------- walkthrough (9 steps) ---------------- */
  function steps(r) {
    const evs = cyberEvents(r), by = ty => evs.find(e => e.type === ty);
    const ini = by("INITIAL_ACCESS"), ses = by("SESSION"), rd = by("READ"), w = by("WRITE_PARAMETER");
    const S = r.steps, ev = r.dam_event.applied ? r.dam_event.t_s : null;
    const zero = ev == null ? null : S.find(s => s.t > ev && s.gen < 0.05);
    const shedMax = S.reduce((m, s) => (s.unserved > m.unserved ? s : m), S[0]);
    const lowShort = r.consumer_grid_dependent ? S.find(s => (s.loads["CON-LOWMARSH"] ?? 9) < 9 - 1e-6) : null;
    const shut = r.consumer_audit.find(a => a.to === "PROTECTIVE_SHUTDOWN");
    const back = r.consumer_audit.find(a => a.to === "NORMAL");
    const rel = DATA.scenarios[sel.sid].config ? TOPO.configs[DATA.scenarios[sel.sid].config].relationship : null;
    const none = "No vendor campaign in this run";
    const ctrlEvs = evs.filter(e => e.dst_zone === "Z-DAM-CTRL" && e.type !== "WRITE_PARAMETER");
    return [
      { k: "cy", t: ini && ini.t, what: "Simulated vendor access attempt", asset: ini ? "VND-WS-01 to GW-RA-01" : "—",
        why: ini ? "Logon with the vendor's own valid account (simulated assumption, T0859) through external remote access (T0822)" : none, val: ini ? "t " + fmt(ini.t) + " s" : "" },
      { k: "cy", t: ini && ini.t, what: "Remote-access policy decision", asset: rel ? rel.id : "—",
        why: ini ? DEC[ini.decision] + ": " + ini.reason : none, val: ini ? DEC[ini.decision] : "", stop: ini && ini.decision !== "ALLOW" },
      { k: "cy", t: ses && ses.t, what: "DMZ / jump-host transition into the dam control zone", asset: "GW-RA-01 via C-DMZ-CTRL",
        why: ses ? DEC[ses.decision] + ": " + ses.reason : none, val: ses ? DEC[ses.decision] + " (session to " + ses.dst_asset + ")" : "" },
      { k: "cy", t: rd && rd.t, what: "Access to permitted dam assets", asset: ctrlEvs.map(e => e.dst_asset).join(", ") || "—",
        why: ctrlEvs.length ? ctrlEvs.map(e => e.dst_asset + " " + DEC[e.decision]).join("; ") : none,
        val: ctrlEvs.length ? r.cyber.assets_reached.filter(a => (assetOf(a) || {}).zone === "Z-DAM-CTRL").length + " control-zone assets reached" : "" },
      { k: "cy", t: w && w.t, what: "PLC action: " + A4, asset: "PLC-01",
        why: w ? DEC[w.decision] + ": " + w.reason : (ev != null ? "No campaign: the same effect is applied inside the dam zone at t " + fmt(ev) + " s" : none),
        val: w ? DEC[w.decision] + " at t " + fmt(w.t) + " s" : ev != null ? "applied in-zone" : "", stop: w && w.decision !== "ALLOW" },
      { k: "en", t: zero && zero.t, what: "Generator output changes", asset: "G1",
        why: zero ? "Gate held shut, turbine flow stops (30 s mean of reg 11)" : "No dam event reached the generator",
        val: zero ? "0 MW from t " + fmt(zero.t, 0) + " s" : "lowest " + fmt(Math.min(...S.map(x => x.gen))) + " MW", stop: !zero },
      { k: "en", t: shedMax.unserved > 1e-6 ? shedMax.t : null, what: "Grid allocation and load shedding", asset: "REGION WEST",
        why: "Supply allocated Critical, then High, then Standard", val: shedMax.unserved > 1e-6 ? "up to " + fmt(shedMax.unserved) + " MW shed" : "nothing shed", stop: shedMax.unserved <= 1e-6 },
      { k: "en", t: lowShort && lowShort.t, what: "Lowmarsh loses electrical supply", asset: "CON-LOWMARSH via SS-W2",
        why: r.consumer_grid_dependent ? "High priority, but supply ran out after the critical load" : "Own on-site supply in this run",
        val: lowShort ? "from t " + fmt(lowShort.t, 0) + " s" : r.consumer_grid_dependent ? "kept 9 of 9 MW" : "not on the grid", stop: !lowShort },
      { k: "out", t: shut && shut.t, what: "Lowmarsh protective-shutdown state", asset: "LOW-PCS-01 (no cyber path)",
        why: shut ? "Supply below 90 % of 9 MW; cause recorded as " + shut.cause_type.toLowerCase().replace("_", " ") : "Supply never fell below the trip point",
        val: shut ? "shutdown at t " + fmt(shut.t, 0) + " s" + (back ? ", restart at t " + fmt(back.t, 0) + " s" : "") : "did not trip", stop: !shut },
    ];
  }
  function drawWalk(r, T) {
    let stopped = false;
    document.getElementById("avWalk").innerHTML = steps(r).map((s, i) => {
      const noRun = !s.val && s.t == null;
      const st = stopped || noRun ? "na" : s.t != null && s.t > T ? "later" : s.stop ? "stop" : "done";
      if (s.stop) stopped = true;
      return '<li class="av-st av-' + s.k + " ch-" + st + '" data-t="' + (s.t == null ? "" : s.t) + '" tabindex="0">' +
        '<span class="av-n">' + (i + 1) + "</span><div><b>" + esc(s.what) + "</b>" +
        '<span class="av-meta">' + esc(s.asset) + (s.t != null ? ", t " + fmt(s.t) + " s" : "") + "</span>" +
        '<span class="av-why">' + esc(s.why) + "</span>" + (s.val ? '<span class="av-val">' + esc(s.val) + "</span>" : "") + "</div></li>";
    }).join("");
  }

  /* ---------------- transitions table ---------------- */
  function drawTrans(r, T) {
    const evs = cyberEvents(r);
    const host = document.getElementById("avTrans");
    if (!evs.length) { host.innerHTML = '<p class="sec-lede" style="font-size:13px">No cyber transitions in this run: there was no vendor campaign.</p>'; return; }
    host.innerHTML = "<table><thead><tr><th scope=\"col\">#</th><th class=\"n\" scope=\"col\">t s</th><th scope=\"col\">From</th><th scope=\"col\">To</th><th scope=\"col\">Trust boundary crossed</th><th scope=\"col\">Decision</th><th scope=\"col\">Reached</th><th scope=\"col\">Why</th><th scope=\"col\">ATT&amp;CK for ICS</th></tr></thead><tbody>" +
      evs.map(e => {
        const c = e.src_zone === e.dst_zone ? null : conduitBetween(e.src_zone, e.dst_zone);
        const zs = zoneOf(e.src_zone), zd = zoneOf(e.dst_zone);
        const boundary = e.src_zone === e.dst_zone ? "none (same zone)" : c ? c.id + ": " + zs.name.split(" (")[0] + " to " + zd.name.split(" (")[0] : "none exists: no conduit into " + zd.name.split(",")[0];
        return '<tr class="' + (e.t > T ? "av-later" : "") + '"><td>' + esc(e.seq) + '</td><td class="n">' + fmt(e.t) + "</td><td>" + esc(e.src_asset) + "</td><td>" + esc(e.dst_asset) + "</td><td>" + esc(boundary) +
          "</td><td>" + esc(DEC[e.decision]) + "</td><td>" + (e.decision === "ALLOW" ? "yes" : "no") + "</td><td>" + esc(e.reason) + "</td><td>" +
          esc((e.attack || []).map(a => a.id + " " + a.name + (a.status === "attempted" ? " (attempted)" : "")).join("; ") || "none mapped") + "</td></tr>";
      }).join("") + "</tbody></table>";
  }

  /* ---------------- six answers ---------------- */
  function answers(r) {
    const evs = cyberEvents(r), ini = evs.find(e => e.type === "INITIAL_ACCESS"), w = evs.find(e => e.type === "WRITE_PARAMETER");
    const cfgId = DATA.scenarios[sel.sid].config, cfg = cfgId ? TOPO.configs[cfgId] : null;
    const shut = r.consumer_audit.find(a => a.to === "PROTECTIVE_SHUTDOWN");
    const S = r.steps, ev = r.dam_event.applied ? r.dam_event.t_s : null, zero = ev == null ? null : S.find(s => s.t > ev && s.gen < 0.05);
    const lowPath = TOPO.conduits.some(c => c.zones.includes("Z-CONSUMER"));
    const qa = [
      ["Where does vendor access begin?", ini ? "At the Corvane support workstation (VND-WS-01, external), through conduit C-VND-DMZ, at t " + fmt(ini.t) + " s." : "Nowhere in this run: no vendor campaign ran."],
      ["Which boundary allows or blocks it?", !cfg ? "Not exercised in this run." : cfg.blocked_conduits.length ? "C-DMZ-CTRL blocks it (segmentation); C-VND-DMZ allowed the logon." : w && w.decision === "DENY" ? "Both conduits are open; the vendor policy (least privilege) denies out-of-scope requests." : "Both conduits allowed it: C-VND-DMZ and C-DMZ-CTRL."],
      ["Which dam assets were actually reached?", r.cyber.assets_reached.length ? r.cyber.assets_reached.join(", ") + " (" + r.cyber.cyber_reach_count + " assets)" : "None."],
      ["How did the dam's generation affect the grid?", zero ? "Generation fell to 0 MW from t " + fmt(zero.t, 0) + " s; the grid shed up to " + fmt(r.physical.peak_shed_mw) + " MW by priority." : "Generation continued; nothing was shed."],
      ["Why can Lowmarsh shut down with zero cyber reach?", shut ? "It did, at t " + fmt(shut.t, 0) + " s, with " + r.cyber_transitions_to_consumer_allowed + " cyber transitions into its zone: its only link to the dam is electricity (" + shut.dependency_id + ")." : r.consumer_grid_dependent ? "It did not shut down in this run: its supply never fell below the trip point." : "It ran on its own supply in this run, so losing grid power could not reach it."],
      ["Does a petroleum cyber path exist in the current model?", lowPath ? "Yes." : "No. The model has 0 conduits into the Lowmarsh zone; a vendor relationship to Lowmarsh is not modeled."],
    ];
    document.getElementById("avAnswers").innerHTML = qa.map(([q, a]) => "<div><dt>" + esc(q) + "</dt><dd>" + esc(a) + "</dd></div>").join("");
  }

  /* ---------------- selected element detail ---------------- */
  function renderDetail() {
    const host = document.getElementById("avDetail");
    if (!sel.pick || !DATA) return;
    const r = run(), T = r.steps[sel.step].t, [kind, id] = sel.pick.split(/:(.+)/);
    const evs = cyberEvents(r).filter(e => e.dst_asset === id || e.src_asset === id || (kind === "zone" && (e.dst_zone === id || e.src_zone === id)));
    const evList = evs.length ? "<ul class=\"av-evs\">" + evs.map(e => "<li>t " + fmt(e.t) + " s: " + esc(e.type.replace(/_/g, " ").toLowerCase()) + " " + esc(e.src_asset) + " to " + esc(e.dst_asset) + ", " + esc(DEC[e.decision]) + (e.t > T ? " (later)" : "") + "</li>").join("") + "</ul>" : "<p class=\"av-none\">No recorded events in this run.</p>";
    let html = "";
    if (kind === "asset") {
      const a = assetOf(id), z = zoneOf(a.zone);
      const conds = TOPO.conduits.filter(c => c.zones.includes(a.zone)).map(c => c.id);
      html = "<h3>" + esc(a.name) + "</h3><dl class=\"gc-facts\"><dt>ID</dt><dd>" + esc(a.id) + "</dd><dt>Zone</dt><dd>" + esc(z.name) + " (" + esc(z.purdue) + ", owner " + esc(z.owner) + ")</dd>" +
        "<dt>Conduits</dt><dd>" + (conds.length ? esc(conds.join(", ")) : "none: no network path into this zone") + "</dd></dl><h4>Recorded events</h4>" + evList;
    } else if (kind === "zone") {
      const z = zoneOf(id), conds = TOPO.conduits.filter(c => c.zones.includes(id)).map(c => c.id);
      const assets = TOPO.assets.filter(a => a.zone === id).map(a => a.id);
      html = "<h3>" + esc(z.name) + "</h3><dl class=\"gc-facts\"><dt>Purdue</dt><dd>" + esc(z.purdue) + "</dd><dt>Owner</dt><dd>" + esc(z.owner) + "</dd><dt>Assets</dt><dd>" + esc(assets.join(", ") || "none") + "</dd><dt>Conduits</dt><dd>" + esc(conds.join(", ") || "none") + "</dd></dl><h4>Recorded events</h4>" + evList;
    } else if (kind === "conduit") {
      const c = TOPO.conduits.find(x => x.id === id), dep = TOPO.cyber_dependencies.find(d => d.conduit_id === id);
      const cfgId = DATA.scenarios[sel.sid].config;
      html = "<h3>Conduit " + esc(id) + "</h3><dl class=\"gc-facts\"><dt>Connects</dt><dd>" + esc(c.zones.join(" and ")) + "</dd><dt>Relationship</dt><dd>" + esc(dep ? dep.relationship_id : "—") + "</dd>" +
        "<dt>In this run</dt><dd>" + (cfgId ? (TOPO.configs[cfgId].blocked_conduits.includes(id) ? "blocked by segmentation" : "open") : "no campaign") + "</dd></dl><h4>Recorded events</h4>" + evList;
    } else if (kind === "concept") {
      html = "<h3>Not modeled (proposed only)</h3><p class=\"av-none\">The model has one trust relationship (RA-CORVANE-DAM) and no conduit into Lowmarsh. Corvane being Lowmarsh's vendor of record is a business dependency (BIZ-VENDOR-LOWMARSH) and grants no access. A vendor path to Lowmarsh would be a new, separate relationship with its own boundary and policy; it is not part of any recorded run.</p>";
    } else if (kind === "energy") {
      const s = r.steps[sel.step], l = TOPO.grid.loads.find(x => x.id === id);
      const phys = TOPO.physical_dependencies.filter(p => p.consumer === id || p.via === id || p.supplier.includes(id));
      html = "<h3>" + esc(l ? l.name : id) + "</h3><dl class=\"gc-facts\">" +
        (l ? "<dt>Priority</dt><dd>" + esc(l.priority.toLowerCase()) + "</dd><dt>Substation</dt><dd>" + esc(l.substation) + "</dd><dt>At t " + s.t + " s</dt><dd>" + (s.loads[id] === undefined ? "off the grid (own supply)" : fmt(s.loads[id]) + " of " + l.demand_mw + " MW") + "</dd>"
          : id === "G1" ? "<dt>At t " + s.t + " s</dt><dd>" + fmt(s.gen) + " MW available (30 s mean of reg 11)</dd>"
          : "<dt>At t " + s.t + " s</dt><dd>" + fmt(s.avail) + " MW available to the region</dd>") +
        "<dt>Dependency</dt><dd>" + esc(phys.map(p => p.id).join(", ") || "part of the REGION WEST energy path") + ": electricity only, never network access</dd></dl>";
    }
    host.innerHTML = html;
  }

  /* ---------------- orchestration ---------------- */
  function renderStep() {
    const r = run(), T = r.steps[sel.step].t;
    document.getElementById("avStep").value = String(sel.step);
    document.getElementById("avT").textContent = "t " + T + " s of " + r.steps[r.steps.length - 1].t + " s";
    drawCyber(r, T); drawEnergy(r); drawWalk(r, T); drawTrans(r, T); renderDetail();
  }
  function renderAll() {
    stop();
    if (!DATA.runs[sel.sid].some(r => r.seed === sel.seed)) sel.seed = DATA.runs[sel.sid][0].seed;
    for (const b of document.querySelectorAll("#avScen button")) b.setAttribute("aria-checked", b.dataset.sid === sel.sid ? "true" : "false");
    document.getElementById("avSeed").value = String(sel.seed);
    const r = run();
    document.getElementById("avDesc").textContent = DATA.scenarios[sel.sid].label + ". Recorded seed " + r.seed + ".";
    document.getElementById("avStep").max = String(r.steps.length - 1);
    const ev = r.dam_event.applied ? r.dam_event.t_s : null;
    const i = ev == null ? r.steps.length - 1 : r.steps.findIndex(s => s.t >= ev + 30);
    sel.step = i < 0 ? r.steps.length - 1 : i;
    document.getElementById("avWeak").textContent = weakness(r);
    answers(r);
    renderStep();
  }
  window.archShow = function (v, raw) {
    if (v !== "arch") { stop(); return; }
    const arg = (raw || "").split("/")[1];
    if (arg && NAME[arg]) sel.sid = arg;
    load().then(() => {
      if (!built) { buildControls(); built = true; }
      renderAll();
    }).catch(err => {
      built = false;
      const n = document.getElementById("avWalk");
      if (n) n.textContent = "Recorded runs or topology not available (" + err.message + "). Run venv/bin/python crosszone/experiments.py and reload.";
    });
  };
})();
