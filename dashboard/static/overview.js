/* MVP13 — Overview: the site drawing, live dam chips, the findings ledger and the defense-role
   matrix. Every number is computed here from /api/mvp8 (90-trial aggregate) or /api/mvp12
   (80 recorded propagation runs). Nothing is typed in by hand. */
(function () {
  "use strict";
  let built = false;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = v => (v == null ? "—" : Math.round(v * 100) + " %");
  const f = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
  const of10 = (rate, n) => (n ? Math.round(rate * n) + "/" + n : "—");
  const range = (vals, d, unit) => {
    const v = vals.filter(x => x != null);
    if (!v.length) return "—";
    const lo = Math.min(...v), hi = Math.max(...v);
    return (lo === hi ? f(lo, d) : f(lo, d) + " to " + f(hi, d)) + (unit || "");
  };

  function drawHero() {
    window.drawSite(document.getElementById("ovSite"), {
      mode: "overview",
      dam: { name: "Dam (HIGH or GRAND)", sub: "Hydro plant, gate-controlled" },
      provenance: "Topology: configured, fictional. Live state: Live operations. Recorded runs: Propagation experiment.",
    });
  }

  function live(st) {
    for (const [key, id] of [["high", "ovHigh"], ["grand", "ovGrand"]]) {
      const s = st[key], box = document.getElementById(id);
      if (!s || !box) continue;
      const v = box.querySelector(".v"), sub = box.querySelector(".s");
      v.textContent = (s.true == null ? "—" : f(s.true) + " %");
      const bits = [];
      bits.push("reservoir level, generating " + f(s.gen_mw) + " MW");
      if (key === "high") bits.push(s.sis_trip ? "SIS tripped" : "SIS armed");
      const spill = s.spill_t != null;
      sub.textContent = bits.join("; ") + (spill ? "; spilled this session" : "");
      sub.classList.toggle("crit", spill);
    }
  }

  function ledger(m8, m12) {
    const c = k => m8.find(r => r.cell === k) || {};
    const row = id => m12.metrics.find(r => r.scenario_id === id) || { n: 0 };
    const runs = id => m12.runs[id] || [];
    const P1 = row("P1"), N1 = row("N1"), P2 = row("P2"), S2 = row("S2"), S3 = row("S3"), S4 = row("S4"), S5 = row("S5");
    const recov = id => runs(id).filter(r => r.physical.recovery_state === "recovered").length;
    const allRuns = Object.values(m12.runs).flat();
    const critOk = allRuns.filter(r => r.steps.every(s => s.loads["LD-KESTREL"] >= 8 - 1e-6)).length;
    const maxShed = Math.max(...allRuns.map(r => r.physical.peak_shed_mw));
    const atk = ["a1", "a2", "a3", "a4"];
    const hi = atk.map(a => c("high:" + a));
    const fp = c("high:none");
    const g4 = c("grand:a4"), h4 = c("high:a4");
    const items = [
      { claim: "A physical consequence crossed into a facility that no cyber path reached.",
        why: "Generation loss at the dam shut Lowmarsh down through its electricity supply alone. With its own supply (control) it never tripped.",
        num: `<b>${of10(P1.consumer_shutdown_rate, P1.n)}</b> shutdowns, ${P1.cyber_transitions_to_consumer_allowed} cyber transitions into Lowmarsh<br>Control: <b>${of10(N1.consumer_shutdown_rate, N1.n)}</b> shutdowns`,
        go: "#xzone/P1", goTxt: "Step through it" },
      { claim: "Segmentation and least privilege prevented it. Monitoring only saw it.",
        why: "Cutting the vendor conduit or narrowing the vendor's scope stopped the PLC write, so nothing physical followed. Monitoring raised alerts but blocked nothing.",
        num: `Segmented ${of10(S2.consumer_shutdown_rate, S2.n)}, least privilege ${of10(S4.consumer_shutdown_rate, S4.n)} shutdowns<br>Monitored: detected <b>${of10(S5.monitor_detection_rate, S5.n)}</b> in ${f(S5.detection_latency_mean_s, 2)} s, still <b>${of10(S5.consumer_shutdown_rate, S5.n)}</b> shutdowns`,
        go: "#xzone/S5", goTxt: "Compare defenses" },
      { claim: "Attacks on the defended dam were detected within seconds, with no false alarms.",
        why: "The Modbus IDS sees unauthorised writes; the physics-based detector sees a falsified operator view.",
        num: `IDS <b>${range(hi.map(r => r.ids_rate * 100), 0, " %")}</b> in ${range(hi.map(r => r.ids_lat_mean), 2, " s")}<br>Physics detector <b>${range(hi.map(r => r.pd_rate * 100), 0, " %")}</b> in ${range(hi.map(r => r.pd_lat_mean), 1, " s")}; ${fp.n ? Math.round((fp.ids_rate || 0) * fp.n) + "/" + fp.n + " IDS and " + Math.round((fp.pd_rate || 0) * fp.n) + "/" + fp.n + " physics-detector" : "—"} false alarms in normal runs`,
        go: "#redblue", goTxt: "See the scorecard" },
      { claim: "Only the independent safety system prevented the spill.",
        why: "Attack A4 (unauthorized PLC parameter write, T0836) switches off the PLC's own safety trip. Detection does not stop the rise; the SIS on its separate channel does.",
        num: `Undefended: <b>${of10(g4.spill_rate, g4.n)}</b> spills, peak ${f(g4.peak_mean)} %<br>Defended: <b>${of10(h4.spill_rate, h4.n)}</b> spills, peak ${f(h4.peak_mean)} %, SIS acted ${of10(h4.sis_intervention_rate, h4.n)}`,
        go: "#redblue", goTxt: "See the evidence" },
      { claim: "The safety system also shortened the outage downstream.",
        why: "It did not stop Lowmarsh's trip (the attack closes the turbine gate), but by preventing the spill it let generation return.",
        num: `Lowmarsh back to normal within 300 s: <b>${recov("P2")}/${runs("P2").length}</b> with SIS, <b>${recov("P1")}/${runs("P1").length}</b> without<br>Unserved energy ${f(P2.unserved_mwh_mean, 2)} vs ${f(P1.unserved_mwh_mean, 2)} MWh`,
        go: "#xzone/P2", goTxt: "Step through it" },
      { claim: "Priority shedding kept critical services powered.",
        why: "When supply fell short, standard districts and then the facility were shed first; Kestrel Ward's critical load stayed on the reserve import.",
        num: `Critical load fully served in <b>${critOk}/${allRuns.length}</b> runs, while up to ${f(maxShed, 0)} MW was shed`,
        go: "#xzone/P1", goTxt: "See the grid" },
    ];
    document.getElementById("ovLedger").innerHTML = items.map(i =>
      `<li><span class="claim">${esc(i.claim)}<small>${esc(i.why)}</small></span><span class="num">${i.num}</span>` +
      `<a class="go" href="${i.go}">${esc(i.goTxt)}</a></li>`).join("");
    return { hi, h4, g4, S2, S4, S5, P1, P2, critOk, all: allRuns.length, recov,
      nP1: runs("P1").length, nP2: runs("P2").length };
  }

  function roles(k) {
    const yes = (txt, src) => `<td class="on"><span class="mk" aria-hidden="true">✓</span>${txt}<span class="src">${src}</span></td>`;
    const no = txt => `<td><span class="no">${txt}</span></td>`;
    const na = '<td><span class="no" aria-label="not this control\'s role">—</span></td>';
    const rows = [
      ["Modbus write IDS", yes(`Attacks A1 to A4 (unauthorized writes and view manipulation) detected ${range(k.hi.map(r => r.ids_rate * 100), 0, " %")}, in ${range(k.hi.map(r => r.ids_lat_mean), 2, " s")}`, "90 trials, defended dam"),
        no("No: a passive tap, it cannot block"), na, na],
      ["Physics-based detector", yes(`${range(k.hi.map(r => r.pd_rate * 100), 0, " %")}, in ${range(k.hi.map(r => r.pd_lat_mean), 1, " s")}`, "90 trials, defended dam"),
        no("No: it raises alerts only"), na, na],
      ["Honeypot", yes("Recon touches decoy registers", "Live; see Defense evidence"), na, na, na],
      ["Independent SIS", na, yes(`A4 (PLC safety-trip write, T0836): spills ${of10(k.h4.spill_rate, k.h4.n)} with it, ${of10(k.g4.spill_rate, k.g4.n)} without`, "90 trials"), na,
        yes(`Lowmarsh restarted ${k.recov("P2")}/${k.nP2} vs ${k.recov("P1")}/${k.nP1} without`, "Recorded runs P2 vs P1")],
      ["Segmentation", na, yes(`Vendor blocked at the conduit; ${of10(k.S2.consumer_shutdown_rate, k.S2.n)} shutdowns`, "Recorded runs S2"), na, na],
      ["Least privilege", na, yes(`PLC write denied; ${of10(k.S4.consumer_shutdown_rate, k.S4.n)} shutdowns`, "Recorded runs S4"), na, na],
      ["Cross-zone monitoring", yes(`${of10(k.S5.monitor_detection_rate, k.S5.n)}, mean ${f(k.S5.detection_latency_mean_s, 2)} s`, "Recorded runs S5"),
        no(`No: ${of10(k.S5.consumer_shutdown_rate, k.S5.n)} shutdowns anyway`), na, na],
      ["Priority load shedding", na, na, yes(`Critical load served ${k.critOk}/${k.all}`, "All recorded runs"), na],
    ];
    document.getElementById("ovRoles").innerHTML =
      "<thead><tr><th scope=\"col\">Control</th><th scope=\"col\">Detect</th><th scope=\"col\">Prevent</th><th scope=\"col\">Mitigate</th><th scope=\"col\">Recover</th></tr></thead><tbody>" +
      rows.map(r => `<tr><th scope="row">${esc(r[0])}</th>${r.slice(1).join("")}</tr>`).join("") + "</tbody>";
  }

  function build() {
    built = true;
    drawHero();
    Promise.all([fetch("/api/mvp8").then(r => r.json()), fetch("/api/mvp12").then(r => r.json())])
      .then(([m8, m12]) => { if (m12.error) throw new Error(m12.error); roles(ledger(m8, m12)); })
      .catch(err => {
        built = false;   // let the next visit retry
        document.getElementById("ovLedger").innerHTML = "<li><span class=\"claim\">Recorded results are not available: " +
          esc(err.message) + ". Run venv/bin/python crosszone/experiments.py and reload.</span></li>";
      });
  }

  window.overviewShow = v => { if (v === "overview" && !built) build(); };
  window.onLiveSnapshot = live;
})();
