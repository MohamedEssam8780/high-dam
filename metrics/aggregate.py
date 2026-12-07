#!/usr/bin/env python3
"""
MVP 8 — aggregate the per-trial measurements into a results table (mean ± std)
and a summary plot with error bars.

Reads the committed dataset data/mvp8_trials.csv (produced by metrics/run_trials.py
over N real runs per cell) and writes:
  * data/mvp8_results.csv   — one row per cell: detection rate, detection latency
                              (mean ± sd), false-positive rate, overflow
                              prevented, peak level (mean ± sd).
  * data/mvp8_results.json  — the same, for the Navigator-layer builder.
  * metrics/mvp8_summary.png — error-bar summary (regenerable; git-ignored).

Real data only: every number is computed from the trial rows. Nothing is
assumed; empty cells mean "not applicable / not deployed".
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics as st

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRIALS_CSV = os.path.join(ROOT, "data", "mvp8_trials.csv")
RESULTS_CSV = os.path.join(ROOT, "data", "mvp8_results.csv")
RESULTS_JSON = os.path.join(ROOT, "data", "mvp8_results.json")
PLOT = os.path.join(ROOT, "figures", "mvp8_summary.png")

ATTACK_LABEL = {
    "a1": "A1 unauth. write",
    "a2": "A2 manip. view",
    "a3": "A3 stealth drift",
    "a4": "A4 disable trip",
    "none": "normal (no attack)",
}
RED, GREEN, BLUE, PURPLE, GREY = "#C62828", "#2E7D32", "#1565C0", "#6A1B9A", "#777"


def _f(x):
    return float(x) if x not in ("", None) else None


def _b(x):
    return x == "yes"


def mean_sd(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None
    return st.mean(xs), (st.pstdev(xs) if len(xs) > 1 else 0.0)


def load():
    with open(TRIALS_CSV, newline="") as f:
        return list(csv.DictReader(f))


def aggregate(rows):
    cells = {}
    for r in rows:
        cells.setdefault(r["cell"], []).append(r)
    out = []
    for cell, rs in cells.items():
        dam, attack = cell.split(":")
        defended = rs[0]["defended"] == "yes"
        n = len(rs)
        ids_det = [_b(r["ids_detected"]) for r in rs if r["ids_detected"] != ""]
        pd_det = [_b(r["pd_detected"]) for r in rs if r["pd_detected"] != ""]
        ids_lat = mean_sd([_f(r["ids_latency_s"]) for r in rs])
        pd_lat = mean_sd([_f(r["pd_latency_s"]) for r in rs])
        peak = mean_sd([_f(r["peak_level"]) for r in rs])
        danger = [_b(r["danger_reached"]) for r in rs]
        spill = [_b(r["spilled"]) for r in rs]
        prevented = [r["overflow_prevented"] == "yes" for r in rs]
        # B5 separated metrics
        sis_det = [_b(r["sis_tripped"]) for r in rs if r.get("sis_tripped", "") != ""]
        recovery = mean_sd([_f(r.get("recovery_s", "")) for r in rs])
        normal = attack == "none"
        rec = {
            "cell": cell, "dam": dam, "attack": attack, "n": n,
            "defended": defended, "normal": normal,
            # --- DETECTION (for a normal cell these ARE the false-positive rates) ---
            "ids_rate": (sum(ids_det) / len(ids_det)) if ids_det else None,
            "pd_rate": (sum(pd_det) / len(pd_det)) if pd_det else None,
            "ids_lat_mean": ids_lat[0], "ids_lat_sd": ids_lat[1],
            "pd_lat_mean": pd_lat[0], "pd_lat_sd": pd_lat[1],
            # --- CONTAINMENT ---
            "peak_mean": peak[0], "peak_sd": peak[1],
            "danger_rate": sum(danger) / n,
            "contained_rate": sum(1 for s in spill if not s) / n,  # kept below spill
            "spill_rate": sum(spill) / n,
            # --- PREVENTION (overflow averted) ---
            "overflow_prevented_rate": sum(prevented) / n,
            "prevention_rate": sum(prevented) / n,
            # --- SAFETY INTERVENTION (independent SIS tripped) ---
            "sis_intervention_rate": (sum(sis_det) / len(sis_det)) if sis_det else None,
            # --- RECOVERY (s back to band after attack end) ---
            "recovery_mean": recovery[0], "recovery_sd": recovery[1],
        }
        out.append(rec)
    order = {"a1": 0, "a2": 1, "a3": 2, "a4": 3, "none": 4}
    out.sort(key=lambda r: (order.get(r["attack"], 9), r["dam"]))
    return out


def write_csv(recs):
    cols = ["cell", "dam", "attack", "n", "ids_rate", "ids_lat_mean", "ids_lat_sd",
            "pd_rate", "pd_lat_mean", "pd_lat_sd", "peak_mean", "peak_sd",
            "danger_rate", "contained_rate", "spill_rate", "overflow_prevented_rate",
            "prevention_rate", "sis_intervention_rate", "recovery_mean", "recovery_sd"]
    with open(RESULTS_CSV, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in recs:
            w.writerow(["" if r.get(c) is None else
                        ("%.3f" % r[c] if isinstance(r[c], float) else r[c])
                        for c in cols])
    with open(RESULTS_JSON, "w") as f:
        json.dump(recs, f, indent=2)


def _pm(m, s, unit=""):
    if m is None:
        return "   -   "
    return "%.1f±%.1f%s" % (m, s or 0.0, unit)


def print_table(recs):
    print("=" * 108)
    print(" MVP 8 RESULTS — %d trials/cell, mean ± sd (real runs; source data/mvp8_trials.csv)"
          % recs[0]["n"])
    print("=" * 108)
    print(" %-17s %-6s %-10s %-12s %-10s %-12s %-11s %-9s"
          % ("attack", "dam", "IDS det", "IDS lat(s)", "PD det", "PD lat(s)",
             "peak %", "spill?"))
    print(" " + "-" * 106)
    for r in recs:
        idsr = "  -  " if r["ids_rate"] is None else "%d%%" % round(r["ids_rate"] * 100)
        pdr = "  -  " if r["pd_rate"] is None else "%d%%" % round(r["pd_rate"] * 100)
        tag = ""
        if r["normal"]:
            tag = "  (false-positive baseline)"
        print(" %-17s %-6s %-10s %-12s %-10s %-12s %-11s %-9s%s"
              % (ATTACK_LABEL[r["attack"]], r["dam"].upper(), idsr,
                 _pm(r["ids_lat_mean"], r["ids_lat_sd"]), pdr,
                 _pm(r["pd_lat_mean"], r["pd_lat_sd"]),
                 _pm(r["peak_mean"], r["peak_sd"]),
                 "%d%%" % round(r["spill_rate"] * 100), tag))
    print("=" * 108)


def print_framing(recs):
    """The two complementary contrasts + the BPCS/SIS (Triton) lesson, filled in
    from the real aggregates."""
    def cell(dam, a):
        for r in recs:
            if r["dam"] == dam and r["attack"] == a:
                return r
        return {}

    def pct(x):
        return round((x or 0) * 100)

    hi13 = [cell("high", a) for a in ("a1", "a2", "a3")]
    gr13 = [cell("grand", a) for a in ("a1", "a2", "a3")]
    ha4, ga4 = cell("high", "a4"), cell("grand", "a4")
    ids13 = [pct(r.get("ids_rate")) for r in hi13]
    peak13_hi = [r.get("peak_mean") or 0 for r in hi13]
    peak13_gr = [r.get("peak_mean") or 0 for r in gr13]

    print("\nFRAMING — two complementary contrasts")
    print("-" * 78)
    print(" 1) Attacks 1-3  = the DETECTION story.")
    print("    HIGH detects (IDS %s%% on the writes; Physics Detector on the view),"
          % "/".join(str(x) for x in ids13))
    print("    GRAND is blind (no detectors). Physical impact is CAPPED on BOTH")
    print("    dams (HIGH peaks ~%.0f%%, GRAND ~%.0f%%, neither spills) because the"
          % (max(peak13_hi), max(peak13_gr)))
    print("    PLC's own control-layer software limit (reg 6 trip + relief) fires.")
    print("    Realistic: a BPCS has its own interlocks -> 1-3 are about SEEING the")
    print("    attack, not stopping the overflow.")
    print(" 2) Attack 4     = the PREVENTION story.")
    print("    The attacker DISABLES the PLC's own safety (T0836 Modify Parameter, reg 6), so")
    print("    the control-layer limit no longer helps: GRAND SPILLS (%d%% of trials,"
          % pct(ga4.get("spill_rate")))
    print("    peak %.0f%%). Only HIGH's INDEPENDENT SIS prevents it (spill %d%%, peak"
          % (ga4.get("peak_mean") or 0, pct(ha4.get("spill_rate"))))
    print("    %.0f%%) -- the IDS still flags the write (%d%%), but detection != prevention."
          % (ha4.get("peak_mean") or 0, pct(ha4.get("ids_rate"))))
    print("-" * 78)
    print(" LESSON (BPCS vs SIS separation, IEC 61511 / ISA 84; cf. Triton/TRISIS 2017):")
    print("   The PLC software trip is a BPCS-layer interlock -- defeatable by an")
    print("   attacker who owns the control net (exactly attack 4). Safety must be")
    print("   INDEPENDENT: the isolated SIS is the only thing the attacker cannot")
    print("   reach or inhibit. Triton targeted the Triconex SIS directly for this")
    print("   very reason -- compromising the BPCS alone can't cause the physical")
    print("   incident while an independent SIS stands in the way.")
    print("-" * 78)
    print(" NOTES (honest interpretation):")
    print("  * Physics Detector on A1: A1 does NOT forge the view, yet the PD still")
    print("    alerts -- because when the safety relief fires the level falls while")
    print("    the actuators still say 'fill', a real physics mismatch. So the PD is")
    print("    a general reported-vs-model anomaly detector; on A2/A3 it catches the")
    print("    forged view directly, on A1 it catches the safety intervention.")
    print("  * Recon (T0846/T0888/T0801) is read-only and MISSED by design: the")
    print("    write-IDS is silent on reads. A real, honest gap of these detectors.")
    print("  * Latency is measured from attack-process launch (includes ~0.1s of")
    print("    process/connection setup), consistent across cells. Local loopback")
    print("    path; two-VM (ens33) validation pending -- see metrics/README or the")
    print("    run commands. IDS counts are de-duplicated for the lo double-count.")
    print("=" * 78)


def plot(recs):
    attacks = ["a1", "a2", "a3", "a4"]
    labels = [ATTACK_LABEL[a].split(" ", 1)[1] for a in attacks]
    x = range(len(attacks))

    def cell(dam, a):
        for r in recs:
            if r["dam"] == dam and r["attack"] == a:
                return r
        return None

    fig, axes = plt.subplots(1, 3, figsize=(15, 5))

    # Panel 1: peak level mean±sd, GRAND vs HIGH, with danger/spill lines.
    ax = axes[0]
    gm = [cell("grand", a)["peak_mean"] for a in attacks]
    gs = [cell("grand", a)["peak_sd"] for a in attacks]
    hm = [cell("high", a)["peak_mean"] for a in attacks]
    hs = [cell("high", a)["peak_sd"] for a in attacks]
    w = 0.36
    ax.bar([i - w / 2 for i in x], gm, w, yerr=gs, capsize=4, color=RED,
           alpha=0.85, label="GRAND (undefended)")
    ax.bar([i + w / 2 for i in x], hm, w, yerr=hs, capsize=4, color=GREEN,
           alpha=0.85, label="HIGH (defended)")
    ax.axhline(90, color="#EF6C00", ls=":", lw=1, label="danger 90%")
    ax.axhline(99, color=RED, ls="-", lw=1, label="spill 99%")
    ax.set_xticks(list(x)); ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("peak reservoir level (%)")
    ax.set_title("Peak level reached (mean ± sd)")
    ax.set_ylim(0, 108); ax.legend(fontsize=7); ax.grid(axis="y", alpha=0.2)

    # Panel 2: detection latency on HIGH, IDS vs Physics Detector.
    ax = axes[1]
    im = [cell("high", a)["ids_lat_mean"] or 0 for a in attacks]
    isd = [cell("high", a)["ids_lat_sd"] or 0 for a in attacks]
    pm = [cell("high", a)["pd_lat_mean"] or 0 for a in attacks]
    psd = [cell("high", a)["pd_lat_sd"] or 0 for a in attacks]
    ax.bar([i - w / 2 for i in x], im, w, yerr=isd, capsize=4, color=BLUE,
           alpha=0.85, label="Modbus IDS")
    ax.bar([i + w / 2 for i in x], pm, w, yerr=psd, capsize=4, color=PURPLE,
           alpha=0.85, label="Physics Detector")
    ax.set_xticks(list(x)); ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("detection latency (s)")
    ax.set_title("Detection latency on HIGH DAM (mean ± sd)")
    ax.legend(fontsize=7); ax.grid(axis="y", alpha=0.2)

    # Panel 3: detection rate (HIGH) + false-positive baseline.
    ax = axes[2]
    ir = [(cell("high", a)["ids_rate"] or 0) * 100 for a in attacks]
    pr = [(cell("high", a)["pd_rate"] or 0) * 100 for a in attacks]
    ax.bar([i - w / 2 for i in x], ir, w, color=BLUE, alpha=0.85, label="IDS")
    ax.bar([i + w / 2 for i in x], pr, w, color=PURPLE, alpha=0.85,
           label="Physics Detector")
    none = cell("high", "none")
    if none:
        fp = max((none["ids_rate"] or 0), (none["pd_rate"] or 0)) * 100
        ax.axhline(fp, color=RED, ls="--", lw=1.2,
                   label="false-positive rate (normal) = %d%%" % round(fp))
    ax.set_xticks(list(x)); ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("detection rate (% of trials)")
    ax.set_title("Detection rate on HIGH DAM")
    ax.set_ylim(0, 108); ax.legend(
        fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.20))
    ax.grid(axis="y", alpha=0.2)

    fig.suptitle("HIGH DAM / GRAND DAM — detection & containment metrics "
                 "(N=%d trials/cell, real Modbus runs)" % recs[0]["n"],
                 fontsize=13, fontweight="bold", y=0.995)
    fig.text(0.5, 0.945,
             "Attacks 1-3 = DETECTION story (HIGH sees it, GRAND blind; impact "
             "capped on both by the PLC's control-layer software limit).   "
             "Attack 4 = PREVENTION story (attacker modifies that limit off, T0836; "
             "only HIGH's independent SIS stops the spill).",
             ha="center", fontsize=8, color="0.3")
    fig.subplots_adjust(left=0.07, right=0.98, bottom=0.30, top=0.88,
                        wspace=0.32)
    os.makedirs(os.path.dirname(PLOT), exist_ok=True)
    fig.savefig(PLOT, dpi=120)
    print("saved plot -> %s" % os.path.relpath(PLOT, ROOT))


ABLATION_CSV = os.path.join(ROOT, "data", "mvp11_ablation.csv")
ABLATION_JSON = os.path.join(ROOT, "data", "mvp11_ablation_results.json")
ABLATION_ORDER = ["none", "ids", "pd", "sis", "ids+pd", "ids+sis", "ids+pd+sis"]


def aggregate_ablation():
    """Summarise the HIGH:a4 defense-ablation study: which layer(s) DETECT vs
    which PREVENT the spill. Real data only (data/mvp11_ablation.csv)."""
    if not os.path.exists(ABLATION_CSV):
        return None
    with open(ABLATION_CSV, newline="") as f:
        rows = list(csv.DictReader(f))
    cfgs = {}
    for r in rows:
        cfgs.setdefault(r["config"], []).append(r)
    out = []
    for cfg, rs in cfgs.items():
        n = len(rs)
        ids = [_b(r["ids_detected"]) for r in rs if r["ids_detected"] != ""]
        pd = [_b(r["pd_detected"]) for r in rs if r["pd_detected"] != ""]
        sis = [_b(r["sis_tripped"]) for r in rs if r.get("sis_tripped", "") != ""]
        spill = [_b(r["spilled"]) for r in rs]
        peak = mean_sd([_f(r["peak_level"]) for r in rs])
        out.append({
            "config": cfg, "n": n,
            "ids_rate": (sum(ids) / len(ids)) if ids else None,
            "pd_rate": (sum(pd) / len(pd)) if pd else None,
            "sis_intervention_rate": (sum(sis) / len(sis)) if sis else None,
            "spill_rate": sum(spill) / n,
            "prevention_rate": sum(1 for s in spill if not s) / n,
            "peak_mean": peak[0], "peak_sd": peak[1],
        })
    out.sort(key=lambda r: ABLATION_ORDER.index(r["config"])
             if r["config"] in ABLATION_ORDER else 99)
    with open(ABLATION_JSON, "w") as f:
        json.dump(out, f, indent=2)
    print("\n" + "=" * 92)
    print(" ABLATION — HIGH DAM : Attack 4, by deployed defense subset (N=%d/cfg, real runs)"
          % out[0]["n"])
    print(" detection vs prevention separated — only the independent SIS stops the spill")
    print("=" * 92)
    print(" %-14s %-8s %-8s %-10s %-10s %-10s" %
          ("defenses", "IDS det", "PD det", "SIS trip", "spill", "peak %"))
    print(" " + "-" * 90)
    for r in out:
        def pc(x):
            return "  -  " if x is None else "%d%%" % round(x * 100)
        print(" %-14s %-8s %-8s %-10s %-10s %.1f±%.1f" %
              (r["config"], pc(r["ids_rate"]), pc(r["pd_rate"]),
               pc(r["sis_intervention_rate"]), "%d%%" % round(r["spill_rate"] * 100),
               r["peak_mean"] or 0, r["peak_sd"] or 0))
    print("=" * 92)
    print(" Reading: IDS/PD only -> attack DETECTED but reservoir still SPILLS (detection")
    print(" != prevention). SIS present -> spill PREVENTED. The independent safety layer")
    print(" is the only one that changes the physical outcome of A4. -> %s"
          % os.path.relpath(ABLATION_JSON, ROOT))
    return out


def main():
    ap = argparse.ArgumentParser(description="Aggregate trial metrics.")
    ap.add_argument("--no-plot", action="store_true")
    ap.add_argument("--ablation-only", action="store_true",
                    help="only summarise the ablation study")
    args = ap.parse_args()
    if args.ablation_only:
        aggregate_ablation()
        return
    rows = load()
    recs = aggregate(rows)
    print_table(recs)
    print_framing(recs)
    write_csv(recs)
    print("saved table -> %s" % os.path.relpath(RESULTS_CSV, ROOT))
    aggregate_ablation()
    if not args.no_plot:
        plot(recs)


if __name__ == "__main__":
    main()
