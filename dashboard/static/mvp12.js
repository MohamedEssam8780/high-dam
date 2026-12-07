/* MVP12 P1 — Cross-zone + Grid consequence views.
   Reads ONLY the recorded runs served by /api/mvp12 (evidence/MVP12/dashboard_summary.json).
   Nothing here is live or invented: every number is copied from a run record. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const GROUPS = [
    ["With a vendor campaign", [["S1", "Permissive"], ["S4", "Least privilege"], ["S2", "Segmented"],
      ["S5", "Monitored"], ["S3", "Segmented + monitored"]]],
    ["No cyber path", [["P1", "Physical only"], ["P2", "Physical only, SIS dam"], ["N1", "Negative control"]]],
  ];
  const ORDER = ["S1", "S5", "S4", "S2", "S3", "P1", "P2", "N1"];
  const NAME = Object.fromEntries(GROUPS.flatMap(g => g[1]));
  const STATE_TXT = { NORMAL: "Running normally", PROTECTIVE_SHUTDOWN: "Simulated protective shutdown",
    RESTART_PENDING: "Restart pending" };
  const DEC_TXT = { ALLOW: "Allowed", DENY: "Denied", BLOCK: "Blocked", NO_PATH: "No path" };
  const sel = { sid: "S1", seed: 0 };
  let DATA = null, loading = null;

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

  function load() {
    if (!loading) loading = fetch("/api/mvp12").then(r => r.json()).then(d => {
      if (d.error) throw new Error(d.error);
      DATA = d; return d;
    });
    return loading;
  }

  /* ---------------- shared controls ---------------- */
  function buildSelectors() {
    for (const box of document.querySelectorAll(".mz-scen")) {
      box.innerHTML = "";
      for (const [label, items] of GROUPS) {
        const g = document.createElement("div");
        g.className = "grp"; g.setAttribute("role", "group"); g.setAttribute("aria-label", label);
        g.innerHTML = '<span class="grp-k">' + esc(label) + "</span>";
        for (const [sid, name] of items) {
          const b = document.createElement("button");
          b.type = "button"; b.dataset.sid = sid; b.setAttribute("role", "radio");
          b.textContent = name;
          b.addEventListener("click", () => { sel.sid = sid; renderAll(); });
          g.appendChild(b);
        }
        box.appendChild(g);
      }
    }
    const seedSel = document.getElementById("gcSeed");
    const seeds = DATA.runs[sel.sid].map(r => r.seed);
    seedSel.innerHTML = seeds.map(s => '<option value="' + s + '">' + s + "</option>").join("");
    seedSel.addEventListener("change", () => { sel.seed = +seedSel.value; renderAll(); });
    for (const b of document.querySelectorAll(".mz-theme"))
      b.addEventListener("click", () => {
        const dark = document.querySelector(".mz-root").dataset.theme !== "dark";
        for (const r of document.querySelectorAll(".mz-root")) r.dataset.theme = dark ? "dark" : "light";
        for (const x of document.querySelectorAll(".mz-theme")) {
          x.setAttribute("aria-pressed", dark ? "true" : "false");
          x.textContent = dark ? "Light panel" : "Dark panel";
        }
        try { localStorage.setItem("mz-theme", dark ? "dark" : "light"); } catch (e) { /* ignore */ }
      });
    try { if (localStorage.getItem("mz-theme") === "dark") document.querySelector(".mz-theme").click(); } catch (e) { /* ignore */ }
    const tb = document.querySelector(".mz-tablebtn");
    tb.addEventListener("click", () => {
      const t = document.getElementById("mzReachTable");
      const show = t.classList.contains("hidden");
      t.classList.toggle("hidden", !show);
      tb.setAttribute("aria-pressed", show ? "true" : "false");
      tb.textContent = show ? "Hide table" : "Show table";
    });
  }

  function tipFor(root) {
    const tip = root.querySelector(".mz-tip");
    return {
      show(html, ev) {
        tip.innerHTML = html; tip.classList.remove("hidden");
        const x = Math.min(ev.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
        tip.style.left = x + "px"; tip.style.top = (ev.clientY + 14) + "px";
      },
      hide() { tip.classList.add("hidden"); },
    };
  }

  /* ---------------- architecture diagram ---------------- */
  function drawArch(r) {
    const svg = document.getElementById("mzArch");
    svg.innerHTML = "";
    const cfg = DATA.scenarios[sel.sid].config;
    const reached = new Set(r.cyber.assets_reached || []);
    const evs = r.events || [];
    const blocked = cfg ? DATA.configs[cfg].blocked_conduits : [];
    const zone = (x, y, w, h, title, sub, iso) => {
      const g = el("g", { class: "mz-zone" + (iso ? " iso" : "") }, svg);
      el("rect", { x, y, width: w, height: h, rx: 3, class: "zb" }, g);
      txt(g, x + 10, y + 19, title, "zt"); txt(g, x + 10, y + 34, sub, "zs");
      return g;
    };
    const asset = (x, y, id, label, w = 132) => {
      const on = reached.has(id);
      const g = el("g", { class: "mz-asset" + (on ? " reached" : "") }, svg);
      el("rect", { x, y, width: w, height: 30, rx: 2 }, g);
      txt(g, x + 8, y + 13, label);
      txt(g, x + 8, y + 25, on ? "access granted" : id, on ? "st" : "zs");
      return { x, y, w, cx: x + w / 2, cy: y + 15 };
    };
    zone(10, 40, 170, 150, "Corvane (vendor)", "Third party, external");
    zone(215, 40, 165, 150, "Remote-access DMZ", "Meridian, Purdue 3.5");
    zone(415, 20, 230, 250, "Dam control zone", "GRAND DAM, Purdue 0–2");
    zone(415, 290, 230, 90, "Dam safety zone", "Independent SIS, no conduit");
    zone(680, 140, 115, 170, "REGION WEST grid", "Energy only");
    zone(825, 140, 128, 170, "Lowmarsh facility", "Separate owner", true);

    const ws = asset(26, 90, "VND-WS-01", "Support workstation");
    const gw = asset(230, 90, "GW-RA-01", "Jump host");
    const ews = asset(430, 62, "EWS-01", "Engineering WS", 98);
    const his = asset(535, 62, "HIS-01", "Historian", 98);
    const hmi = asset(430, 102, "HMI-01", "Operator HMI", 98);
    const plc = asset(535, 102, "PLC-01", "Dam PLC", 98);
    const gen = asset(430, 220, "GEN", "Generator (reg 11)", 200);
    asset(430, 335, "SIS-01", "Independent SIS", 200);
    const ss = asset(692, 210, "SS-W2", "Substation W2", 92);
    const pcs = asset(838, 210, "LOW-PCS-01", "Process controller", 104);

    // cyber conduits
    const usedCampaign = !!cfg;
    const cut2 = blocked.includes("C-DMZ-CTRL");
    el("path", { d: `M${ws.x + ws.w},${ws.cy} L${gw.x},${gw.cy}`, class: "mz-link-cyber" + (usedCampaign ? "" : " cut") }, svg);
    el("path", { d: `M${gw.x + gw.w},${gw.cy} L415,${gw.cy}`, class: "mz-link-cyber" + (usedCampaign && !cut2 ? "" : " cut") }, svg);
    txt(svg, 12, 30, "Simulated cyber path through relationship RA-CORVANE-DAM", "mz-lbl cyber");
    if (cut2) {
      el("line", { x1: 390, y1: gw.cy - 10, x2: 406, y2: gw.cy + 10, class: "mz-block" }, svg);
      el("line", { x1: 406, y1: gw.cy - 10, x2: 390, y2: gw.cy + 10, class: "mz-block" }, svg);
      txt(svg, 300, 140, "Blocked by segmentation", "mz-blocklbl", "middle");
    }
    if (!usedCampaign) txt(svg, 195, 210, "No campaign in this scenario", "mz-lbl");

    // physical dependency (double line): generator -> grid -> consumer
    const physOn = r.consumer_grid_dependent;
    const p1 = `M${gen.x + gen.w},${gen.cy} L${ss.x},${gen.cy} L${ss.x},${ss.cy}`;
    el("path", { d: p1, class: "mz-link-phys" }, svg); el("path", { d: p1, class: "mz-link-phys-core" }, svg);
    const p2 = `M${ss.x + ss.w},${ss.cy} L${pcs.x},${pcs.cy}`;
    el("path", { d: p2, class: "mz-link-phys" + (physOn ? "" : " off") }, svg);
    el("path", { d: p2, class: "mz-link-phys-core" }, svg);
    txt(svg, 650, 300, "Simulated physical dependency", "mz-lbl phys");
    txt(svg, 650, 314, "TL-W1, then SS-W2 to Lowmarsh", "mz-lbl");
    if (!physOn) txt(svg, 889, 300, "On its own supply", "mz-lbl", "middle");

    // business tie: vendor-of-record (no access)
    el("path", { d: "M95,190 L95,405 L889,405 L889,310", class: "mz-link-biz" }, svg);
    txt(svg, 110, 398, "Business tie: Corvane is Lowmarsh's vendor of record. No remote-access relationship, so no path.", "mz-lbl");

    // consumer isolation + state
    txt(svg, 838, 186, "Network isolated", "mz-iso");
    txt(svg, 838, 200, "0 conduits", "zs");
    const shut = r.consumer_audit.find(a => a.to === "PROTECTIVE_SHUTDOWN");
    const st = el("g", { class: "mz-state" + (shut ? "" : " ok") }, svg);
    el("rect", { x: 830, y: 252, width: 118, height: 46, rx: 2 }, st);
    if (shut) {
      txt(st, 889, 268, "Simulated", "", "middle"); txt(st, 889, 281, "protective shutdown", "", "middle");
      txt(st, 889, 293, "at t = " + fmt(shut.t, 0) + " s", "", "middle");
    } else {
      txt(st, 889, 272, "Running", "", "middle");
      txt(st, 889, 287, physOn ? "supply held" : "independent supply", "", "middle");
    }
    const note = document.getElementById("mzArchNote");
    const toCon = evs.filter(e => e.dst_zone === "Z-CONSUMER");
    note.textContent = "Seed " + r.seed + ". Assets reached by the vendor identity: " +
      (r.cyber.assets_reached.length ? r.cyber.assets_reached.join(", ") : "none") +
      ". Cyber transitions into the Lowmarsh zone allowed: " + r.cyber_transitions_to_consumer_allowed +
      (toCon.length ? " (" + toCon.length + " attempted, " + toCon.map(e => DEC_TXT[e.decision].toLowerCase()).join(", ") + ")" : "") +
      ". Dam event " + (r.dam_event.applied ? "applied at t = " + fmt(r.dam_event.t_s) + " s" : "not applied") + ".";
  }

  /* ---------------- campaign timeline ---------------- */
  function drawEvents(r) {
    const ol = document.getElementById("mzEvents");
    const evs = (r.events || []).slice().sort((a, b) => a.t - b.t || a.seq - b.seq);
    if (!evs.length) {
      ol.innerHTML = '<li class="mz-ev"><div class="mz-ev-name">No cyber events</div>' +
        '<div class="mz-ev-why">This scenario has no vendor campaign. Anything that happens at Lowmarsh ' +
        "arrives through the grid, not the network.</div></li>";
      return;
    }
    ol.innerHTML = evs.map(e => {
      if (e.type === "MONITOR_ALERT")
        return '<li class="mz-ev mon"><div class="mz-ev-top"><span class="mz-ev-t">t ' + fmt(e.t) + ' s</span>' +
          '<span class="mz-dec mon">Monitor alert</span><span class="mz-ev-name">+' + fmt(e.latency_s, 2) + " s after step " + esc(e.ref_seq) + "</span></div>" +
          '<div class="mz-ev-why">' + esc(e.reason) + ". Recorded only; it did not block anything.</div></li>";
      const cls = { ALLOW: "allow", DENY: "deny", BLOCK: "block", NO_PATH: "nopath" }[e.decision];
      const att = (e.attack || []).map(a => '<a class="' + (a.status === "attempted" ? "attempted" : "achieved") + '" href="' + esc(/^https:\/\/attack\.mitre\.org\//.test(a.ref) ? a.ref : "#") + '" target="_blank" rel="noopener" title="' +
        esc(a.name + " (" + a.status + "). " + a.rationale + (a.verified_v20_1 ? "" : " ID not re-verified this run.") +
          (a.analogue ? " Real-world analogue: " + a.analogue + "." : "")) + '">' +
        esc(a.id + " " + a.name) + (a.status === "attempted" ? ", attempted" : "") + "</a>").join("");
      return '<li class="mz-ev ' + cls + '"><div class="mz-ev-top"><span class="mz-ev-t">t ' + fmt(e.t) + " s</span>" +
        '<span class="mz-ev-name">' + e.seq + ". " + esc(e.type.replace(/_/g, " ").toLowerCase()) + "</span>" +
        '<span class="mz-dec ' + cls + '">' + DEC_TXT[e.decision] + "</span></div>" +
        '<div class="mz-ev-path">' + esc(e.src_asset + " (" + e.src_zone + ") to " + e.dst_asset + " (" + e.dst_zone + "), " + e.action) + "</div>" +
        '<div class="mz-ev-why">' + esc(e.reason) + "</div>" + (att ? '<div class="mz-att">' + att + "</div>" : "") + "</li>";
    }).join("");
  }

  /* ---------------- reach x defense (grouped bars, one count axis) ---------------- */
  function drawReach() {
    const host = document.getElementById("mzReach");
    const rows = ORDER.map(sid => DATA.metrics.find(m => m.scenario_id === sid)).filter(Boolean);
    const W = Math.max(360, host.clientWidth || 940), rowH = 34, top = 8, left = Math.min(190, W * 0.42), right = 40, H = top + rows.length * rowH + 30;
    const max = Math.max(4, ...rows.map(m => Math.max(m.cyber_reach_mean, m.physical_reach_mean)));
    const xs = v => left + (W - left - right) * v / max;
    host.innerHTML = "";
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": "Grouped bars: cyber reach and physical reach per scenario. Full values in the table view." }, host);
    for (let v = 0; v <= max; v++) {
      el("line", { x1: xs(v), x2: xs(v), y1: top, y2: H - 24, class: v ? "gridl" : "ax" }, svg);
      txt(svg, xs(v), H - 8, String(v), "", "middle");
    }
    txt(svg, W - right, H - 8, "", "");
    const tip = tipFor(document.getElementById("view-xzone"));
    rows.forEach((m, i) => {
      const y = top + i * rowH;
      const g = el("g", {}, svg);
      const hit = el("rect", { x: 0, y, width: W, height: rowH - 2, class: "hit" }, g);
      el("rect", { x: 0, y, width: W, height: rowH - 2, class: "hl", fill: "transparent" }, g);
      txt(g, left - 12, y + rowH / 2 + 1, NAME[m.scenario_id], "cat", "end");
      [["cyber", m.cyber_reach_mean, y + 4], ["phys", m.physical_reach_mean, y + 17]].forEach(([k, v, by]) => {
        if (v > 0) {
          el("rect", { x: xs(0), y: by, width: Math.max(0, xs(v) - xs(0) - 1), height: 12, rx: 2, class: "bar-" + k }, g);
        } else {
          el("line", { x1: xs(0), x2: xs(0) + 6, y1: by + 6, y2: by + 6, class: "bar-zero" }, g);
        }
        txt(g, (v > 0 ? xs(v) : xs(0) + 6) + 6, by + 10, fmt(v, 0), "val");
      });
      const show = ev => tip.show("<b>" + esc(NAME[m.scenario_id]) + "</b> (" + esc(m.scenario_id) + ", " + esc(m.n) + " seeds)<br>" +
        "Cyber reach: " + fmt(m.cyber_reach_mean, 0) + " assets granted<br>" +
        "Physical reach: " + fmt(m.physical_reach_mean, 0) + " loads with unserved demand<br>" +
        "Unserved energy: " + fmt(m.unserved_mwh_mean, 3) + " ± " + fmt(m.unserved_mwh_sd, 3) + " MWh<br>" +
        "Lowmarsh shutdown in " + Math.round(m.consumer_shutdown_rate * m.n) + "/" + m.n + " runs" +
        (m.monitor_detection_rate ? "<br>Monitor detected " + Math.round(m.monitor_detection_rate * m.n) + "/" + m.n +
          ", mean latency " + fmt(m.detection_latency_mean_s, 2) + " s" : ""), ev);
      hit.addEventListener("mousemove", show); hit.addEventListener("mouseleave", tip.hide);
    });
    txt(svg, left, H - 8, "", "");
    const t = document.getElementById("mzReachTable");
    t.innerHTML = '<table><caption class="mz-foot" style="caption-side:bottom;text-align:left">Measured, mean of n seeds. Cyber reach = distinct assets the vendor identity was granted; physical reach = REGION WEST loads with any unserved demand.</caption><thead><tr><th>Scenario</th><th>Config</th><th class="n">n</th><th class="n">Cyber reach</th><th class="n">Allowed</th><th class="n">Denied</th><th class="n">Blocked</th><th class="n">Monitor detected</th><th class="n">Latency s</th><th class="n">Physical reach</th><th class="n">Unserved MWh</th><th class="n">Peak shed MW</th><th class="n">Lowmarsh shutdowns</th><th class="n">Dam spills</th></tr></thead><tbody>' +
      rows.map(m => "<tr><td>" + esc(NAME[m.scenario_id]) + " (" + esc(m.scenario_id) + ")</td><td>" + esc(m.config_id) + '</td><td class="n">' + esc(m.n) +
        '</td><td class="n">' + fmt(m.cyber_reach_mean, 0) + '</td><td class="n">' + fmt(m.allowed_mean, 0) + '</td><td class="n">' + fmt(m.denied_mean, 0) +
        '</td><td class="n">' + fmt(m.blocked_mean, 0) + '</td><td class="n">' + Math.round(m.monitor_detection_rate * m.n) + "/" + m.n +
        '</td><td class="n">' + fmt(m.detection_latency_mean_s, 2) + '</td><td class="n">' + fmt(m.physical_reach_mean, 0) +
        '</td><td class="n">' + fmt(m.unserved_mwh_mean, 3) + " ± " + fmt(m.unserved_mwh_sd, 3) + '</td><td class="n">' + fmt(m.peak_shed_mw_mean, 1) +
        '</td><td class="n">' + Math.round(m.consumer_shutdown_rate * m.n) + "/" + m.n + '</td><td class="n">' + Math.round(m.spill_rate * m.n) + "/" + m.n + "</td></tr>").join("") +
      "</tbody></table>";
  }

  /* ---------------- grid consequence ---------------- */
  function drawConsumer(r) {
    const shut = r.consumer_audit.find(a => a.to === "PROTECTIVE_SHUTDOWN");
    const final = r.consumer_states[r.consumer_states.length - 1];
    const cls = final === "PROTECTIVE_SHUTDOWN" ? "shut" : final === "RESTART_PENDING" ? "restart" : "";
    const recov = r.consumer_audit.find(a => a.to === "NORMAL");
    document.getElementById("gcConsumer").innerHTML =
      '<div class="gc-state ' + cls + '">' + (shut && !recov ? STATE_TXT.PROTECTIVE_SHUTDOWN :
        shut && recov ? "Shut down, then restarted" : STATE_TXT[final]) + "</div>" +
      '<dl class="gc-facts">' +
      (shut ? "<dt>Shutdown at</dt><dd>t = " + fmt(shut.t, 0) + " s, supply ratio " + fmt(shut.supply_ratio, 2) + "</dd>" +
        '<dt>Cause</dt><dd class="phys">Physical dependency ' + esc(shut.dependency_id) + " (electricity via SS-W2)</dd>" : "") +
      (recov ? "<dt>Back to normal</dt><dd>t = " + fmt(recov.t, 0) + " s</dd>" : "") +
      "<dt>Supply</dt><dd>" + (r.consumer_grid_dependent ? "Grid-dependent, HIGH priority, 9 MW" : "Independent on-site 9 MW (negative control)") + "</dd>" +
      '<dt>Cyber transitions in</dt><dd class="cyb0">' + r.cyber_transitions_to_consumer_allowed + " allowed</dd>" +
      "<dt>Network</dt><dd>" + (r.network_isolated ? "Network isolated, 0 conduits, throughout the run" : "connected") + "</dd></dl>";
    const p = r.physical, d = r.dam_result;
    document.getElementById("gcKpis").innerHTML = [
      ["Unserved energy", fmt(p.unserved_mwh, 3), "MWh"], ["Peak load shed", fmt(p.peak_shed_mw, 1), "MW"],
      ["Lowest available generation", fmt(p.min_generation_mw, 1), "MW"],
      ["Dam peak level", fmt(d.peak_pct, 1), "%" + (d.spilled ? ", spilled" : ", no spill")],
    ].map(([k, v, u]) => "<div><dt>" + k + "</dt><dd>" + v + " <small>" + u + "</small></dd></div>").join("") +
      '<div style="grid-column:1/-1"><dt>Source</dt><dd><small>Measured: seed ' + r.seed + " run, start level " +
      fmt(r.initial_conditions.start_level_pct) + " %. Grid limits and trip ratio are configured/assumed (see evidence/MVP12).</small></dd></div>";
  }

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
    const pts = (f) => S.map(s => x(s.t) + "," + y(f(s))).join(" ");
    const first = S[0], last = S[S.length - 1];
    el("polygon", { points: x(first.t) + "," + y(0) + " " + pts(s => s.delivered) + " " + x(last.t) + "," + y(0), class: "a-del" }, svg);
    el("polygon", { points: pts(s => s.demand) + " " + S.slice().reverse().map(s => x(s.t) + "," + y(s.delivered)).join(" "), class: "a-shed" }, svg);
    el("polyline", { points: pts(s => s.demand), class: "l-dem" }, svg);
    el("polyline", { points: pts(s => s.gen), class: "l-gen" }, svg);
    if (r.dam_event.applied) {
      el("line", { x1: x(r.dam_event.t_s), x2: x(r.dam_event.t_s), y1: T, y2: H - B, class: "ev" }, svg);
      txt(svg, x(r.dam_event.t_s) + 4, T + 12, "Dam event, t " + fmt(r.dam_event.t_s) + " s", "");
    }
    // selective direct labels at the right edge
    const lab = [["Generation " + fmt(last.gen) , last.gen], ["Demand " + fmt(last.demand), last.demand], ["Delivered " + fmt(last.delivered), last.delivered]]
      .sort((a, b) => b[1] - a[1]);
    let prevY = -99;
    for (const [s, v] of lab) { let yy = Math.max(y(v) + 4, prevY + 14); prevY = yy; txt(svg, W - R + 6, yy, s, "dl"); }
    // crosshair + tooltip
    const xh = el("line", { y1: T, y2: H - B, class: "xh", visibility: "hidden" }, svg);
    const hit = el("rect", { x: L, y: T, width: W - L - R, height: H - T - B, class: "hit" }, svg);
    const tip = tipFor(document.getElementById("view-gridc"));
    const pick = ev => {
      const box = svg.getBoundingClientRect();
      const t = ((ev.clientX - box.left) * W / box.width - L) / (W - L - R) * maxT;
      let i = 0; for (let k = 0; k < S.length; k++) if (Math.abs(S[k].t - t) < Math.abs(S[i].t - t)) i = k;
      return i;
    };
    hit.addEventListener("mousemove", ev => {
      const i = pick(ev), s = S[i];
      xh.setAttribute("x1", x(s.t)); xh.setAttribute("x2", x(s.t)); xh.setAttribute("visibility", "visible");
      tip.show("<b>t " + fmt(s.t, 0) + " s</b><br>Available generation " + fmt(s.gen) + " MW<br>Available incl. reserve " + fmt(s.avail) +
        " MW<br>Demand " + fmt(s.demand) + " MW<br>Delivered " + fmt(s.delivered) + " MW<br>Shed " + fmt(s.unserved) +
        " MW<br>Lowmarsh: " + STATE_TXT[r.consumer_states[i]], ev);
      drawLoads(r, i);
    });
    hit.addEventListener("mouseleave", () => { xh.setAttribute("visibility", "hidden"); tip.hide(); });
    document.getElementById("gcStates").innerHTML = r.consumer_states.map((s, i) =>
      '<span class="' + (s === "PROTECTIVE_SHUTDOWN" ? "shut" : s === "RESTART_PENDING" ? "restart" : "") + '" title="t ' + fmt(S[i].t, 0) + " s: " + STATE_TXT[s] + '"></span>').join("");
  }

  function drawLoads(r, i) {
    const s = r.steps[i];
    document.getElementById("gcAt").textContent = "t " + s.t + " s";
    const loads = DATA.region.loads;
    document.getElementById("gcLoads").innerHTML = "<table><thead><tr><th>Load</th><th>Priority</th><th class=\"n\">Demand MW</th><th class=\"n\">Delivered MW</th><th class=\"n\">Unserved MW</th><th>Dependency</th></tr></thead><tbody>" +
      loads.map(l => {
        const onGrid = l.id in s.loads, got = onGrid ? s.loads[l.id] : null;
        return "<tr><td>" + esc(l.name) + "</td><td>" + esc(l.priority.toLowerCase()) + '</td><td class="n">' + fmt(onGrid ? l.demand_mw : 0) +
          '</td><td class="n">' + (onGrid ? fmt(got) : "—") + '</td><td class="n">' + (onGrid ? fmt(l.demand_mw - got) : "—") + "</td><td>" +
          (l.id === "CON-LOWMARSH" ? (onGrid ? "Physical (electricity), network isolated" : "Off grid in this run, own supply") : "Physical (electricity)") + "</td></tr>";
      }).join("") + "</tbody></table>";
  }

  /* ---------------- orchestration ---------------- */
  function renderAll() {
    if (!DATA) return;
    if (!DATA.runs[sel.sid].some(r => r.seed === sel.seed)) sel.seed = DATA.runs[sel.sid][0].seed;
    for (const b of document.querySelectorAll(".mz-scen button")) b.setAttribute("aria-checked", b.dataset.sid === sel.sid ? "true" : "false");
    document.getElementById("gcSeed").value = String(sel.seed);
    const r = run();
    drawReach(); drawArch(r); drawEvents(r); drawConsumer(r); drawGridChart(r); drawLoads(r, r.steps.length - 1);
  }

  let built = false;
  window.mvp12Show = function (v) {
    if (v !== "xzone" && v !== "gridc") return;
    load().then(() => {
      if (!built) {
        buildSelectors(); built = true;
        let rt; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(renderAll, 150); });
      }
      renderAll();
    }).catch(err => {
      for (const id of ["mzEvents", "gcConsumer"]) {
        const n = document.getElementById(id);
        if (n) n.textContent = "No recorded MVP12 runs to show. Run venv/bin/python crosszone/experiments.py, then reload. (" + err.message + ")";
      }
    });
  };
  window.addEventListener("DOMContentLoaded", () => {
    const h = location.hash.slice(1);
    if (h === "xzone" || h === "gridc") window.mvp12Show(h);
  });
})();
