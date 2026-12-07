/* MVP13 — Propagation experiment page (merges the MVP12 Cross-zone + Grid consequence tabs).
   Reads ONLY the recorded runs served by /api/mvp12 (evidence/MVP12/dashboard_summary.json).
   The scrubber selects one 10 s grid step; the site drawing, the event list, the chart cursor
   and the load table all show the run as it was at that step. Nothing is interpolated or invented. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const GROUPS = [
    ["Vendor campaign under", [["S1", "Permissive"], ["S4", "Least privilege"], ["S2", "Segmented"],
      ["S5", "Monitored"], ["S3", "Segmented and monitored"]]],
    ["No cyber path", [["P1", "Physical only"], ["P2", "Physical only, SIS dam"], ["N1", "Negative control"]]],
  ];
  const ORDER = ["S1", "S5", "S4", "S2", "S3", "P1", "P2", "N1"];
  const NAME = Object.fromEntries(GROUPS.flatMap(g => g[1]));
  const DESC = {
    S1: "Permissive: the vendor identity may reach every control-zone asset with any action, without approval.",
    S4: "Least privilege: the vendor identity may only read the historian, inside an approved session.",
    S2: "Segmented: the conduit from the DMZ into the dam control zone is blocked.",
    S5: "Monitored: permissive access, plus a monitor that records alerts but blocks nothing.",
    S3: "Segmented and monitored: the conduit is blocked and a monitor records the attempts.",
    P1: "Physical only: no vendor campaign. The A4 effect (safety trip off, gate shut) is applied inside the dam zone of GRAND DAM.",
    P2: "Physical only on HIGH DAM, whose independent SIS acts on its own isolated channel.",
    N1: "Negative control: the same dam event as Physical only, but Lowmarsh runs on its own on-site supply.",
  };
  const STATE_TXT = { NORMAL: "Running", PROTECTIVE_SHUTDOWN: "Simulated protective shutdown",
    RESTART_PENDING: "Restart pending" };
  const DEC_TXT = { ALLOW: "Allowed", DENY: "Denied", BLOCK: "Blocked", NO_PATH: "No path" };
  const sel = { sid: "S1", seed: 0, step: 0 };
  let DATA = null, loading = null, built = false, timer = null;

  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
  const el = (tag, attrs = {}, parent) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  };
  const txt = (parent, x, y, s, cls, anchor) => {
    const t = el("text", { x, y, class: cls || "", "text-anchor": anchor || "start" }, parent);
    t.textContent = s; return t;
  };
  const run = () => DATA && DATA.runs[sel.sid] && DATA.runs[sel.sid].find(r => r.seed === sel.seed);
  const stepT = r => r.steps[sel.step].t;

  function load() {
    if (!loading) loading = fetch("/api/mvp12").then(r => r.json()).then(d => {
      if (d.error) throw new Error(d.error);
      DATA = d; return d;
    });
    return loading;
  }

  /* ---------------- controls ---------------- */
  function buildSelectors() {
    const box = document.querySelector("#view-xzone .mz-scen");
    box.innerHTML = "";
    for (const [label, items] of GROUPS) {
      const g = document.createElement("div");
      g.className = "grp"; g.setAttribute("role", "group"); g.setAttribute("aria-label", label);
      const k = document.createElement("span"); k.className = "grp-k"; k.textContent = label; g.appendChild(k);
      for (const [sid, name] of items) {
        const b = document.createElement("button");
        b.type = "button"; b.dataset.sid = sid; b.setAttribute("role", "radio"); b.textContent = name;
        b.addEventListener("click", () => select(sid));
        g.appendChild(b);
      }
      box.appendChild(g);
    }
    const seedSel = document.getElementById("gcSeed");
    seedSel.innerHTML = DATA.runs[sel.sid].map(r => '<option value="' + r.seed + '">' + r.seed + "</option>").join("");
    seedSel.addEventListener("change", () => { sel.seed = +seedSel.value; renderAll(); });
    const rng = document.getElementById("xpStep");
    rng.addEventListener("input", () => { stop(); sel.step = +rng.value; renderStep(); });
    document.getElementById("xpPlay").addEventListener("click", () => (timer ? stop() : play()));
    const tb = document.querySelector(".mz-tablebtn");
    tb.addEventListener("click", () => {
      const t = document.getElementById("mzReachTable");
      const show = t.classList.contains("hidden");
      t.classList.toggle("hidden", !show);
      tb.setAttribute("aria-pressed", show ? "true" : "false");
      tb.textContent = show ? "Hide table" : "Show table";
    });
    let rt; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if (built) renderAll(true); }, 150); });
  }
  function select(sid) {
    sel.sid = sid;
    history.replaceState(null, "", "#xzone/" + sid);
    renderAll();
  }
  function play() {
    const r = run();
    if (sel.step >= r.steps.length - 1) sel.step = 0;
    const b = document.getElementById("xpPlay");
    b.textContent = "Pause"; b.setAttribute("aria-pressed", "true");
    timer = setInterval(() => {
      if (sel.step >= run().steps.length - 1) { stop(); return; }
      sel.step++; renderStep();
    }, 450);
  }
  function stop() {
    if (timer) clearInterval(timer);
    timer = null;
    const b = document.getElementById("xpPlay");
    if (b) { b.textContent = "Play"; b.setAttribute("aria-pressed", "false"); }
  }

  function tipFor() {
    const tip = document.querySelector("#view-xzone .mz-tip");
    return {
      show(html, ev) {
        tip.innerHTML = html; tip.classList.remove("hidden");
        const x = Math.min(ev.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
        tip.style.left = x + "px"; tip.style.top = (ev.clientY + 14) + "px";
      },
      hide() { tip.classList.add("hidden"); },
    };
  }

  /* ---------------- the site drawing at the selected step ---------------- */
  function stateAt(r) {
    const T = stepT(r);
    const evs = (r.events || []).filter(e => e.type !== "MONITOR_ALERT");
    const past = evs.filter(e => e.t <= T);
    const camp = evs.length > 0;
    const by = type => past.find(e => e.type === type);
    const ctrlEv = past.filter(e => ["SESSION", "READ", "WRITE_PARAMETER"].includes(e.type));
    let ctrl = camp ? "PENDING" : null;
    if (ctrlEv.some(e => e.decision === "BLOCK")) ctrl = "BLOCK";
    else if (ctrlEv.some(e => e.decision === "ALLOW")) ctrl = "ALLOW";
    else if (ctrlEv.length) ctrl = "DENY";
    const ini = by("INITIAL_ACCESS");
    const probe = by("SESSION_SHARED_VENDOR_PROBE");
    const reached = new Set(past.filter(e => e.decision === "ALLOW").map(e => e.dst_asset));
    const s = r.steps[sel.step];
    const evT = r.dam_event.applied ? r.dam_event.t_s : null;
    const isHigh = DATA.scenarios[sel.sid].dam === "HIGH";
    const damSub = evT == null ? "No dam event: the PLC write was stopped"
      : T < evT ? "Normal operation; A4 effect arrives at t " + fmt(evT) + " s"
      : "A4 effect applied at t " + fmt(evT) + " s" + (r.dam_result.spilled ? "; run ends spilled" : "; SIS held, no spill");
    return {
      mode: "experiment",
      dam: { name: isHigh ? "HIGH DAM, with independent SIS" : "GRAND DAM, no SIS", sub: damSub },
      hops: { vnd: ini ? ini.decision : (camp ? "PENDING" : null), ctrl, probe: probe ? "NO_PATH" : null,
        plc: by("WRITE_PARAMETER") ? by("WRITE_PARAMETER").decision : null },
      reached,
      grid: { gen: s.gen, avail: s.avail, loads: s.loads },
      consumer: { state: r.consumer_states[sel.step], gridDependent: r.consumer_grid_dependent },
      provenance: "Recorded run " + sel.sid + ", seed " + r.seed + ", step at t " + s.t + " s. Generation: measured from the dam engine.",
      _evs: evs, _T: T, _reachedN: reached.size,
    };
  }

  function renderStep() {
    const r = run();
    if (!r) return;
    const st = stateAt(r);
    window.drawSite(document.getElementById("xpSite"), st);
    document.getElementById("xpStep").value = String(sel.step);
    const s = r.steps[sel.step];
    document.getElementById("xpT").textContent = "t " + s.t + " s of " + r.steps[r.steps.length - 1].t + " s";
    const cstate = r.consumer_states[sel.step];
    document.getElementById("xpNow").innerHTML =
      `<div class="cy"><dt>Cyber reach so far</dt><dd>${st._reachedN} <small>assets</small></dd></div>` +
      `<div class="en"><dt>Dam generation available</dt><dd>${fmt(s.gen)} <small>MW</small></dd></div>` +
      `<div class="en"><dt>Delivered of demand</dt><dd>${fmt(s.delivered)} <small>of ${fmt(s.demand)} MW</small></dd></div>` +
      `<div><dt>Lowmarsh</dt><dd class="${cstate === "PROTECTIVE_SHUTDOWN" ? "crit" : ""}" style="font-size:16px">${esc(STATE_TXT[cstate])}</dd></div>`;
    document.getElementById("xpNowText").textContent = "At t " + s.t + " s: cyber reach " + st._reachedN +
      " assets, dam generation " + fmt(s.gen) + " MW, delivered " + fmt(s.delivered) + " of " + fmt(s.demand) +
      " MW, Lowmarsh " + STATE_TXT[cstate] + ".";
    drawEvents(r, st._T);
    drawCursor(r);
    drawLoads(r, sel.step);
  }

  /* ---------------- events (synced to the step) ---------------- */
  function drawEvents(r, T) {
    const ol = document.getElementById("mzEvents");
    const evs = (r.events || []).slice().sort((a, b) => a.t - b.t || a.seq - b.seq);
    if (!evs.length) {
      ol.innerHTML = '<li class="mz-ev"><div class="mz-ev-name">No cyber events in this run</div>' +
        '<div class="mz-ev-why">There is no vendor campaign here. Whatever happens at Lowmarsh arrives through the ' +
        "power supply, not the network.</div></li>";
      return;
    }
    let lastPast = -1;
    evs.forEach((e, i) => { if (e.t <= T) lastPast = i; });
    ol.innerHTML = evs.map((e, i) => {
      const when = e.t <= T ? (i === lastPast ? " now" : "") : " future";
      if (e.type === "MONITOR_ALERT")
        return '<li class="mz-ev mon' + when + '"><div class="mz-ev-top"><span class="mz-ev-t">t ' + fmt(e.t) + ' s</span>' +
          '<span class="mz-dec mon">Monitor alert</span><span class="mz-ev-name">' + fmt(e.latency_s, 2) + " s after step " + esc(e.ref_seq) + "</span></div>" +
          '<div class="mz-ev-why">' + esc(e.reason) + ". Recorded only; it did not block anything.</div></li>";
      const cls = { ALLOW: "allow", DENY: "deny", BLOCK: "block", NO_PATH: "nopath" }[e.decision];
      const att = (e.attack || []).map(a => '<a class="' + (a.status === "attempted" ? "attempted" : "achieved") + '" href="' +
        esc(/^https:\/\/attack\.mitre\.org\//.test(a.ref) ? a.ref : "#") + '" target="_blank" rel="noopener" title="' +
        esc(a.name + " (" + a.status + "). " + a.rationale + (a.verified_v20_1 ? "" : " ID not re-verified this run.") +
          (a.analogue ? " Real-world analogue: " + a.analogue + "." : "")) + '">' +
        esc(a.id + " " + a.name) + (a.status === "attempted" ? ", attempted" : "") + "</a>").join("");
      return '<li class="mz-ev ' + cls + when + '"><div class="mz-ev-top"><span class="mz-ev-t">t ' + fmt(e.t) + " s</span>" +
        '<span class="mz-ev-name">' + esc(e.seq) + ". " + esc(e.type.replace(/_/g, " ").toLowerCase()) + "</span>" +
        '<span class="mz-dec ' + cls + '">' + DEC_TXT[e.decision] + "</span></div>" +
        '<div class="mz-ev-path">' + esc(e.src_asset + " to " + e.dst_asset + ", " + e.action.replace(/_/g, " ")) + "</div>" +
        '<div class="mz-ev-why">' + esc(e.reason) + "</div>" + (att ? '<div class="mz-att">' + att + "</div>" : "") + "</li>";
    }).join("");
  }

  /* ---------------- reach x defense (grouped bars, one count axis) ---------------- */
  function drawReach() {
    const host = document.getElementById("mzReach");
    const rows = ORDER.map(sid => DATA.metrics.find(m => m.scenario_id === sid)).filter(Boolean);
    const W = Math.max(360, host.clientWidth || 940), rowH = 34, top = 8, left = Math.min(200, W * 0.42), right = 40,
      H = top + rows.length * rowH + 30;
    const max = Math.max(4, ...rows.map(m => Math.max(m.cyber_reach_mean, m.physical_reach_mean)));
    const xs = v => left + (W - left - right) * v / max;
    host.innerHTML = "";
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": "Grouped bars: cyber reach and physical reach per defense setup. Full values in the table view." }, host);
    for (let v = 0; v <= max; v++) {
      el("line", { x1: xs(v), x2: xs(v), y1: top, y2: H - 24, class: v ? "gridl" : "ax" }, svg);
      txt(svg, xs(v), H - 8, String(v), "", "middle");
    }
    const tip = tipFor();
    rows.forEach((m, i) => {
      const y = top + i * rowH;
      const g = el("g", {}, svg);
      if (m.scenario_id === sel.sid) el("rect", { x: 0, y: y - 1, width: W, height: rowH - 1, class: "row-sel" }, g);
      const hit = el("rect", { x: 0, y, width: W, height: rowH - 2, class: "hit", style: "cursor:pointer" }, g);
      txt(g, left - 12, y + rowH / 2 + 1, NAME[m.scenario_id], "cat", "end");
      [["cyber", m.cyber_reach_mean, y + 4], ["phys", m.physical_reach_mean, y + 17]].forEach(([k, v, by]) => {
        if (v > 0) el("rect", { x: xs(0), y: by, width: Math.max(0, xs(v) - xs(0) - 1), height: 12, rx: 2, class: "bar-" + k }, g);
        else el("line", { x1: xs(0), x2: xs(0) + 6, y1: by + 6, y2: by + 6, class: "bar-zero" }, g);
        txt(g, (v > 0 ? xs(v) : xs(0) + 6) + 6, by + 10, fmt(v, 0), "val");
      });
      const show = ev => tip.show("<b>" + esc(NAME[m.scenario_id]) + "</b> (" + esc(m.scenario_id) + ", " + esc(m.n) + " seeds)<br>" +
        "Cyber reach: " + fmt(m.cyber_reach_mean, 0) + " assets granted<br>" +
        "Physical reach: " + fmt(m.physical_reach_mean, 0) + " loads left short<br>" +
        "Unserved energy: " + fmt(m.unserved_mwh_mean, 3) + " ± " + fmt(m.unserved_mwh_sd, 3) + " MWh<br>" +
        "Lowmarsh shutdown in " + Math.round(m.consumer_shutdown_rate * m.n) + "/" + esc(m.n) + " runs" +
        (m.monitor_detection_rate ? "<br>Monitor detected " + Math.round(m.monitor_detection_rate * m.n) + "/" + esc(m.n) +
          ", mean latency " + fmt(m.detection_latency_mean_s, 2) + " s" : "") + "<br>Click to open this setup", ev);
      hit.addEventListener("mousemove", show); hit.addEventListener("mouseleave", tip.hide);
      hit.addEventListener("click", () => { tip.hide(); select(m.scenario_id); });
    });
    const t = document.getElementById("mzReachTable");
    t.innerHTML = '<table><caption class="mz-foot" style="caption-side:bottom;text-align:left">Measured, mean of n seeds. Cyber reach = distinct assets the vendor identity was granted; physical reach = REGION WEST loads with any unserved demand.</caption><thead><tr><th scope="col">Setup</th><th scope="col">Config</th><th class="n" scope="col">n</th><th class="n" scope="col">Cyber reach</th><th class="n" scope="col">Allowed</th><th class="n" scope="col">Denied</th><th class="n" scope="col">Blocked</th><th class="n" scope="col">Monitor detected</th><th class="n" scope="col">Latency s</th><th class="n" scope="col">Physical reach</th><th class="n" scope="col">Unserved MWh</th><th class="n" scope="col">Peak shed MW</th><th class="n" scope="col">Lowmarsh shutdowns</th><th class="n" scope="col">Dam spills</th></tr></thead><tbody>' +
      rows.map(m => "<tr><td>" + esc(NAME[m.scenario_id]) + " (" + esc(m.scenario_id) + ")</td><td>" + esc(m.config_id) + '</td><td class="n">' + esc(m.n) +
        '</td><td class="n">' + fmt(m.cyber_reach_mean, 0) + '</td><td class="n">' + fmt(m.allowed_mean, 0) + '</td><td class="n">' + fmt(m.denied_mean, 0) +
        '</td><td class="n">' + fmt(m.blocked_mean, 0) + '</td><td class="n">' + Math.round(m.monitor_detection_rate * m.n) + "/" + esc(m.n) +
        '</td><td class="n">' + fmt(m.detection_latency_mean_s, 2) + '</td><td class="n">' + fmt(m.physical_reach_mean, 0) +
        '</td><td class="n">' + fmt(m.unserved_mwh_mean, 3) + " ± " + fmt(m.unserved_mwh_sd, 3) + '</td><td class="n">' + fmt(m.peak_shed_mw_mean, 1) +
        '</td><td class="n">' + Math.round(m.consumer_shutdown_rate * m.n) + "/" + esc(m.n) + '</td><td class="n">' + Math.round(m.spill_rate * m.n) + "/" + esc(m.n) + "</td></tr>").join("") +
      "</tbody></table>";
  }

  /* ---------------- grid chart (one MW axis) with a step cursor ---------------- */
  let G = null;   // geometry of the drawn chart, for the cursor
  function drawGridChart(r) {
    const host = document.getElementById("gcChart");
    const S = r.steps, W = Math.max(360, host.clientWidth || 940), H = 280, L = 46, R = 110, T = 12, B = 30;
    const maxT = S[S.length - 1].t, maxY = Math.ceil(Math.max(...S.map(s => Math.max(s.gen, s.demand)), 40) / 10) * 10;
    const x = t => L + (W - L - R) * t / maxT, y = v => T + (H - T - B) * (1 - v / maxY);
    host.innerHTML = "";
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": "Line and area chart of available generation, demand, delivered supply and shed load over the run" }, host);
    const defs = el("defs", {}, svg);
    const pat = el("pattern", { id: "gcHatch", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    el("line", { x1: 0, y1: 0, x2: 0, y2: 6, class: "hatch-line" }, pat);
    for (let v = 0; v <= maxY; v += 10) {
      el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: v ? "gridl" : "ax" }, svg);
      txt(svg, L - 6, y(v) + 4, String(v), "", "end");
    }
    for (let t = 0; t <= maxT; t += 60) txt(svg, x(t), H - 10, t + " s", "", "middle");
    const pts = f => S.map(s => x(s.t) + "," + y(f(s))).join(" ");
    const first = S[0], last = S[S.length - 1];
    el("polygon", { points: x(first.t) + "," + y(0) + " " + pts(s => s.delivered) + " " + x(last.t) + "," + y(0), class: "a-del" }, svg);
    el("polygon", { points: pts(s => s.demand) + " " + S.slice().reverse().map(s => x(s.t) + "," + y(s.delivered)).join(" "), class: "a-shed" }, svg);
    el("polyline", { points: pts(s => s.demand), class: "l-dem" }, svg);
    el("polyline", { points: pts(s => s.gen), class: "l-gen" }, svg);
    if (r.dam_event.applied) {
      el("line", { x1: x(r.dam_event.t_s), x2: x(r.dam_event.t_s), y1: T, y2: H - B, class: "ev" }, svg);
      txt(svg, x(r.dam_event.t_s) + 4, T + 12, "Dam event, t " + fmt(r.dam_event.t_s) + " s", "");
    }
    const lab = [["Generation " + fmt(last.gen), last.gen], ["Demand " + fmt(last.demand), last.demand], ["Delivered " + fmt(last.delivered), last.delivered]]
      .sort((a, b) => b[1] - a[1]);
    let prevY = -99;
    for (const [s, v] of lab) { const yy = Math.max(y(v) + 4, prevY + 14); prevY = yy; txt(svg, W - R + 6, yy, s, "dl"); }
    const cur = el("line", { y1: T, y2: H - B, class: "cur" }, svg);
    const xh = el("line", { y1: T, y2: H - B, class: "xh", visibility: "hidden" }, svg);
    const hit = el("rect", { x: L, y: T, width: W - L - R, height: H - T - B, class: "hit", style: "cursor:pointer" }, svg);
    const tip = tipFor();
    const pick = ev => {
      const box = svg.getBoundingClientRect();
      const t = ((ev.clientX - box.left) * W / box.width - L) / (W - L - R) * maxT;
      let i = 0; for (let k = 0; k < S.length; k++) if (Math.abs(S[k].t - t) < Math.abs(S[i].t - t)) i = k;
      return i;
    };
    hit.addEventListener("mousemove", ev => {
      const i = pick(ev), s = S[i];
      xh.setAttribute("x1", x(s.t)); xh.setAttribute("x2", x(s.t)); xh.setAttribute("visibility", "visible");
      tip.show("<b>t " + fmt(s.t, 0) + " s</b><br>Dam generation available " + fmt(s.gen) + " MW<br>Available incl. import " + fmt(s.avail) +
        " MW<br>Demand " + fmt(s.demand) + " MW<br>Delivered " + fmt(s.delivered) + " MW<br>Shed " + fmt(s.unserved) +
        " MW<br>Lowmarsh: " + STATE_TXT[r.consumer_states[i]] + "<br>Click to move the drawing here", ev);
    });
    hit.addEventListener("mouseleave", () => { xh.setAttribute("visibility", "hidden"); tip.hide(); });
    hit.addEventListener("click", ev => { stop(); sel.step = pick(ev); renderStep(); });
    G = { cur, x };
    document.getElementById("gcStates").innerHTML = r.consumer_states.map((s, i) =>
      '<span class="' + (s === "PROTECTIVE_SHUTDOWN" ? "shut" : s === "RESTART_PENDING" ? "restart" : "") + '" title="t ' + fmt(S[i].t, 0) + " s: " + STATE_TXT[s] + '"></span>').join("");
  }
  function drawCursor(r) {
    if (!G) return;
    const xx = G.x(r.steps[sel.step].t);
    G.cur.setAttribute("x1", xx); G.cur.setAttribute("x2", xx);
    document.querySelectorAll("#gcStates span").forEach((sp, i) => sp.classList.toggle("sel", i === sel.step));
  }

  function drawLoads(r, i) {
    const s = r.steps[i];
    document.getElementById("gcAt").textContent = "t " + s.t + " s";
    const loads = DATA.region.loads;
    document.getElementById("gcLoads").innerHTML = "<table><thead><tr><th scope=\"col\">Load</th><th scope=\"col\">Priority</th><th class=\"n\" scope=\"col\">Demand MW</th><th class=\"n\" scope=\"col\">Delivered MW</th><th class=\"n\" scope=\"col\">Unserved MW</th><th scope=\"col\">How it depends on the dam</th></tr></thead><tbody>" +
      loads.map(l => {
        const onGrid = l.id in s.loads, got = onGrid ? s.loads[l.id] : null;
        return "<tr><td>" + esc(l.name) + "</td><td>" + esc(l.priority.toLowerCase()) + '</td><td class="n">' + fmt(onGrid ? l.demand_mw : 0) +
          '</td><td class="n">' + (onGrid ? fmt(got) : "—") + '</td><td class="n">' + (onGrid ? fmt(l.demand_mw - got) : "—") + "</td><td>" +
          (l.id === "CON-LOWMARSH" ? (onGrid ? "Electricity only; network isolated" : "Off the grid in this run (own supply)") : "Electricity") + "</td></tr>";
      }).join("") + "</tbody></table>";
  }

  /* ---------------- orchestration ---------------- */
  function renderAll(keepStep) {
    if (!DATA) return;
    stop();
    if (!DATA.runs[sel.sid].some(r => r.seed === sel.seed)) sel.seed = DATA.runs[sel.sid][0].seed;
    for (const b of document.querySelectorAll("#view-xzone .mz-scen button")) b.setAttribute("aria-checked", b.dataset.sid === sel.sid ? "true" : "false");
    document.getElementById("gcSeed").value = String(sel.seed);
    document.getElementById("xpDesc").textContent = DESC[sel.sid] || "";
    const r = run();
    const rng = document.getElementById("xpStep");
    rng.max = String(r.steps.length - 1);
    if (!keepStep) {
      // open each run 30 s after the dam event (or at the end if no event happened)
      const ev = r.dam_event.applied ? r.dam_event.t_s : null;
      const i = ev == null ? r.steps.length - 1 : r.steps.findIndex(s => s.t >= ev + 30);
      sel.step = i < 0 ? r.steps.length - 1 : i;
    }
    drawReach(); drawGridChart(r); renderStep();
  }

  window.mvp12Show = function (v, raw) {
    if (v !== "xzone") { stop(); return; }
    const arg = (raw || "").split("/")[1];
    if (arg && NAME[arg]) sel.sid = arg;
    if (raw === "gridc") sel.sid = "P1";
    load().then(() => {
      if (!built) { buildSelectors(); built = true; }
      renderAll();
    }).catch(err => {
      const n = document.getElementById("mzEvents");
      if (n) n.textContent = "No recorded runs to show. Run venv/bin/python crosszone/experiments.py, then reload. (" + err.message + ")";
    });
  };
})();
