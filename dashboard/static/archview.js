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

  /* ---------------- the combined site drawing (same component as the Propagation page) ----------------
     State at time T, built only from the recorded run and the recorded policy config. */
  function siteState(r, T) {
    const evs = cyberEvents(r), past = evs.filter(e => e.t <= T), camp = evs.length > 0;
    const by = ty => past.find(e => e.type === ty);
    const ctrlEv = past.filter(e => ["SESSION", "READ", "WRITE_PARAMETER"].includes(e.type));
    let ctrl = camp ? "PENDING" : null;
    if (ctrlEv.some(e => e.decision === "BLOCK")) ctrl = "BLOCK";
    else if (ctrlEv.some(e => e.decision === "ALLOW")) ctrl = "ALLOW";
    else if (ctrlEv.length) ctrl = "DENY";
    const reached = new Set(past.filter(e => e.decision === "ALLOW").map(e => e.dst_asset));
    const as = {};
    const cfgId = DATA.scenarios[sel.sid].config;
    if (camp && cfgId) {
      const cfg = TOPO.configs[cfgId], requested = new Set(evs.map(e => e.dst_asset));
      const ctrlBlocked = cfg.blocked_conduits.includes("C-DMZ-CTRL");
      for (const a of cfg.relationship.allowed_targets)
        if (!requested.has(a) && !(a !== "GW-RA-01" && ctrlBlocked)) as[a] = "avail";
    }
    for (const e of past) {
      if (e.decision === "ALLOW") as[e.dst_asset] = "reached";
      else if (as[e.dst_asset] !== "reached" && (e.decision === "DENY" || e.decision === "BLOCK")) as[e.dst_asset] = e.decision === "DENY" ? "denied" : "blocked";
    }
    const s = r.steps[sel.step], isHigh = DATA.scenarios[sel.sid].dam === "HIGH";
    const evT = r.dam_event.applied ? r.dam_event.t_s : null;
    const w = by("WRITE_PARAMETER");
    return {
      mode: "experiment",
      dam: { name: isHigh ? "HIGH DAM, with independent SIS" : "GRAND DAM, no SIS",
        sub: evT == null ? "No dam event: the PLC write was stopped" : T < evT ? "Normal until t " + fmt(evT) + " s" : "Unauthorized PLC write (A4, T0836) from t " + fmt(evT) + " s",
        note: evT == null ? "no event" : r.dam_result.spilled ? "run ends spilled" : "SIS held, no spill" },
      hops: { vnd: by("INITIAL_ACCESS") ? by("INITIAL_ACCESS").decision : (camp ? "PENDING" : null), ctrl,
        probe: by("SESSION_SHARED_VENDOR_PROBE") ? "NO_PATH" : null, plc: w ? w.decision : null },
      reached, assetState: as,
      sis: { present: isHigh, trips: isHigh ? r.dam_result.sis_trips : null },
      grid: { gen: s.gen, avail: s.avail, loads: s.loads },
      consumer: { state: r.consumer_states[sel.step], gridDependent: r.consumer_grid_dependent },
      provenance: "Recorded run " + sel.sid + ", seed " + r.seed + ", step at t " + s.t + " s. Generation: measured from the dam engine.",
    };
  }
  function drawSiteAt(r, T) {
    const svg = document.getElementById("avSite");
    window.drawSite(svg, siteState(r, T));
    // make model elements selectable (attributes only; the drawing itself is unchanged)
    for (const n of svg.querySelectorAll("[data-asset]")) setPick(n, "asset:" + n.dataset.asset, n.dataset.asset);
    for (const n of svg.querySelectorAll("[data-zone]")) setPick(n, "zone:" + n.dataset.zone, n.dataset.zone);
    for (const n of svg.querySelectorAll("[data-node]")) if (!/-feeder$|^TL-/.test(n.dataset.node)) setPick(n, "energy:" + n.dataset.node, n.dataset.node);
  }
  function setPick(n, id, label) {
    const a = pickAttrs(id, label);
    for (const k in a) n.setAttribute(k, a[k]);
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
    drawSiteAt(r, T); drawWalk(r, T); drawTrans(r, T); renderDetail();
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
