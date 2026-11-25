#!/usr/bin/env python3
"""
HIGH DAM / GRAND DAM — end-to-end demo (single documented entry point).

Runs the whole story and regenerates the headline artifacts, using only real
runs and the committed real dataset. Safe to run repeatedly; it cleans up stray
dam/SIS processes first.

What it does
------------
  Phase 1  LIVE end-to-end scenario (~1 min). Stands up the undefended GRAND DAM
           and the defended HIGH DAM in turn, runs the real Attack 4 (inhibit
           safety + overflow) against each over Modbus/TCP, captures the true
           level over an independent observer, and renders the consequence
           cascade panel  ->  figures/impact_cascade.png.

  Phase 2  METRICS. Rebuilds the results table, the error-bar summary plot
           (figures/mvp8_summary.png) and the MITRE ATT&CK for ICS Navigator
           layer from the committed N=10 trial dataset (data/mvp8_trials.csv).
           With --full it first RE-RUNS all 90 real trials (needs sudo, ~17 min)
           instead of reusing the committed dataset.

Usage
-----
    ./demo.py                 # live cascade + metrics from the committed dataset
    ./demo.py --full          # also re-run the 90 real metric trials (sudo)
    ./demo.py --metrics-only  # skip the live capture, just rebuild metrics
    ./demo.py --quick         # shorter capture window for the live cascade
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(ROOT, "venv", "bin", "python")
if not os.path.exists(PY):
    PY = sys.executable
FIG = os.path.join(ROOT, "figures")


def run(cmd, **kw):
    print("\n$ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, check=True, **kw)


def cleanup():
    for pat in ("high_dam.py", "grand_dam.py", "defense/sis.py",
                "metrics/ids_probe.py"):
        subprocess.call(["pkill", "-f", pat],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def latest(pattern):
    hits = sorted(glob.glob(os.path.join(ROOT, pattern)), key=os.path.getmtime)
    return hits[-1] if hits else None


def phase1_cascade(quick: bool):
    print("=" * 70)
    print(" PHASE 1 — live end-to-end scenario + consequence cascade")
    print("=" * 70)
    cap = ["--record", "14", "--hold", "11"] if quick else []
    run([PY, "impact/capture.py", "grand"] + cap)
    run([PY, "impact/capture.py", "high"] + cap)
    grand = latest("data/grand_attack4_*.csv")
    high = latest("data/high_attack4_*.csv")
    if not (grand and high):
        raise SystemExit("capture did not produce traces")
    os.makedirs(FIG, exist_ok=True)
    run([PY, "impact/impact_panel.py", grand, high,
         "--out", os.path.join(FIG, "impact_cascade.png")])


def phase2_metrics(full: bool):
    print("\n" + "=" * 70)
    print(" PHASE 2 — metrics" + (" (re-running 90 real trials)" if full
                                  else " (from committed dataset)"))
    print("=" * 70)
    if full:
        run(["sudo", "-n", PY, "metrics/run_trials.py", "--trials", "10", "--fresh"])
    run([PY, "metrics/aggregate.py"])
    run([PY, "metrics/navigator_layer.py"])


def main():
    ap = argparse.ArgumentParser(description="HIGH DAM end-to-end demo.")
    ap.add_argument("--full", action="store_true",
                    help="re-run all 90 real metric trials (sudo, ~17 min)")
    ap.add_argument("--metrics-only", action="store_true",
                    help="skip the live capture phase")
    ap.add_argument("--quick", action="store_true",
                    help="shorter capture window for the live cascade")
    args = ap.parse_args()

    cleanup()
    try:
        if not args.metrics_only:
            phase1_cascade(args.quick)
        phase2_metrics(args.full)
    finally:
        cleanup()

    print("\n" + "=" * 70)
    print(" DEMO COMPLETE. Artifacts:")
    print("   figures/impact_cascade.png   — Dam -> Generation -> Region cascade")
    print("   figures/mvp8_summary.png     — detection & containment metrics")
    print("   data/mvp8_results.csv        — results table (mean ± sd)")
    print("   data/mvp8_attack_ics_navigator.json — ATT&CK for ICS layer")
    print("=" * 70)


if __name__ == "__main__":
    main()
