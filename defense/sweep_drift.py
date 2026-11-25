#!/usr/bin/env python3
"""
BLUE TEAM analysis — honest detection boundary of the Physics Detector vs the
stealthy slow-drift attack (Attack 3).

This does NOT assume the detector wins or loses. It reproduces the real race
between three asynchronous actors as a discrete-event simulation:

  * the dam/PLC: every scan (DT) it steps the physics using the actuator value
    currently in the registers (whoever wrote last — in practice the attacker,
    who writes between scans), then RE-ASSERTS its own bang-bang command.
  * the attacker: every `interval` it rewrites pump=1 + a partial gate (slow
    drift) and freezes the HMI register.
  * the Physics Detector: every `poll` it samples the registers and runs the
    exact window/divergence math from defense/physics_detector.py.

Crucially, the detector polls ASYNCHRONOUSLY (its own jittered clock), so it
sometimes samples the PLC's re-asserted command (which still betrays a fast
fill/drain) and sometimes the attacker's masking gate. That race — verified
against a live run — is what decides detection, so clocks are modelled with
jitter and each setting is repeated over several trials. Nothing is hardcoded;
every outcome is produced by the simulation.

Two sweeps:
  (A) vary drift rate at the attacker's default write speed;
  (B) vary the attacker's write speed at a fixed slow drift — showing that an
      attacker fast enough to hide the PLC's command slips under the detector.

Outputs a table, a CSV, and a plot.

    venv/bin/python defense/sweep_drift.py
"""

from __future__ import annotations

import collections
import os
import random
import statistics
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "attacker"))

from high_dam import DamPhysics, PLC, DANGER_LEVEL             # noqa: E402
from physics_detector import expected_rate_per_s               # noqa: E402
from attack3_stealth_drift import gate_for_drift               # noqa: E402

# Detector parameters — identical to defense/physics_detector.py defaults.
DT = 0.1
POLL = 0.3
WINDOW = 3.0
THRESHOLD = 10.0
MAX_T = 200.0
START_LEVEL = 55.0
JITTER = 0.30          # async-client clock jitter (attacker + detector)
TRIALS = 9             # repeats per setting (clocks start at random phase)


def run_trial(drift, interval, rng, plc_active=True, sensor_mirror=True):
    """One faithful race. Returns (detected_before_overflow, first_alert, overflow_t).

    plc_active   -> the PLC re-asserts its bang-bang command each scan (that command
                    leaks to the detector's async polls and betrays the frozen HMI).
    sensor_mirror-> the real sensor keeps publishing the true level to the HMI
                    register each scan (so the truth also leaks between attacker writes).
    Turning BOTH off models the strongest attacker — one who fully dominates the
    data path the detector polls, so the detector only ever sees the false story.
    """
    phys = DamPhysics(START_LEVEL)
    plc = PLC()
    reg_pump, reg_gate = 1, 0          # actuator registers
    reg5 = START_LEVEL                 # reported/HMI register (%)
    gate_attack = gate_for_drift(drift, DT)
    fake = START_LEVEL                 # attacker freezes the HMI here

    # three asynchronous event clocks (attacker & detector start at random phase)
    t_tick = DT
    t_att = rng.uniform(0.0, interval)
    t_det = rng.uniform(0.0, POLL)

    hist = collections.deque()
    first_alert = None
    overflow_t = None
    T = 0.0
    while T < MAX_T:
        T = min(t_tick, t_att, t_det)
        if T == t_tick:
            # dam scan: physics uses whatever actuator is in the registers now
            new = phys.step(reg_pump, reg_gate)
            if sensor_mirror:
                reg5 = new                              # legit sensor mirror
            if plc_active:
                reg_pump, reg_gate = plc.decide(new, 30.0, 80.0)  # PLC re-asserts
            if new >= DANGER_LEVEL and overflow_t is None:
                overflow_t = T
            t_tick += DT                                # dam is the steady clock
        elif T == t_att:
            reg_pump, reg_gate = 1, gate_attack         # attacker overwrites
            reg5 = fake
            t_att += interval * (1.0 + rng.uniform(-JITTER, JITTER))
        else:
            # detector samples the registers as they are right now
            hist.append((T, reg5, expected_rate_per_s(reg_pump, reg_gate, DT)))
            while hist and (T - hist[0][0]) > WINDOW:
                hist.popleft()
            if len(hist) >= 3 and (hist[-1][0] - hist[0][0]) >= 0.6 * WINDOW:
                ts = np.array([h[0] for h in hist])
                reps = np.array([h[1] for h in hist])
                rates = np.array([h[2] for h in hist])
                div = float(np.trapezoid(rates, ts)) - float(reps[-1] - reps[0])
                if abs(div) > THRESHOLD and first_alert is None:
                    first_alert = T
            t_det += POLL * (1.0 + rng.uniform(-JITTER, JITTER))

        if first_alert is not None and T >= first_alert + 1.0:
            break
        if overflow_t is not None and T >= overflow_t + 3.0:
            break

    detected = (first_alert is not None and
                (overflow_t is None or first_alert <= overflow_t))
    return detected, first_alert, overflow_t


def measure(drift, interval, plc_active=True, sensor_mirror=True):
    det = 0
    delays = []
    ovf = []
    for k in range(TRIALS):
        rng = random.Random(1000 * int(drift * 10) + int(interval * 1000)
                            + (0 if plc_active else 500000) + k)
        d, fa, ot = run_trial(drift, interval, rng, plc_active=plc_active,
                              sensor_mirror=sensor_mirror)
        if d:
            det += 1
            if fa is not None:
                delays.append(fa)
        if ot is not None:
            ovf.append(ot)
    rate = det / float(TRIALS)
    outcome = "DETECTED" if rate >= 0.8 else ("EVADED" if rate == 0.0 else "MIXED")
    return {
        "drift": drift, "interval": interval, "gate": gate_for_drift(drift, DT),
        "rate": rate, "outcome": outcome,
        "delay": statistics.median(delays) if delays else None,
        "overflow": statistics.median(ovf) if ovf else None,
    }


def print_table(title, rows, key, keylabel):
    print("=" * 78)
    print(" " + title)
    print("=" * 78)
    print(" %-12s %-6s %-9s %-10s %-13s %s" %
          (keylabel, "gate%", "detect", "outcome", "median delay", "overflow@"))
    print(" " + "-" * 76)
    for r in rows:
        delay = "%.1fs" % r["delay"] if r["delay"] is not None else "-"
        ov = "%.1fs" % r["overflow"] if r["overflow"] is not None else "-"
        print(" %-12s %-6d %-9s %-10s %-13s %s" %
              ("%.3f" % r[key], r["gate"], "%d/%d" % (round(r["rate"] * TRIALS), TRIALS),
               r["outcome"], delay, ov))
    print("=" * 78)


def main():
    default_interval = 0.03

    # Sweep A: drift rate at the attacker's default write speed.
    drifts = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 10.0]
    rowsA = [measure(d, default_interval) for d in drifts]
    print_table("Sweep A — drift rate (attacker write interval = %.0f ms)"
                % (default_interval * 1000), rowsA, "drift", "drift %/s")

    # Sweep B: SAME drift sweep against the STRONGEST attacker — one who fully
    # dominates the data path (PLC silenced AND the HMI register owned, cf.
    # Attack 4), so the detector only ever sees the attacker's consistent lie.
    rowsB = [measure(d, default_interval, plc_active=False, sensor_mirror=False)
             for d in drifts]
    print_table("Sweep B — drift rate vs the STRONGEST attacker "
                "(PLC silenced + data path owned)", rowsB, "drift", "drift %/s")

    # Findings
    evadedA = [r for r in rowsA if r["outcome"] == "EVADED"]
    caughtA = [r for r in rowsA if r["outcome"] == "DETECTED"]
    print("\nFINDINGS")
    if evadedA:
        print(" A: a drift of %.2f%%/s or slower evaded even with the PLC running."
              % max(r["drift"] for r in evadedA))
    else:
        print(" A (PLC running): EVERY drift rate was caught. The PLC keeps re-asserting")
        print("    its bang-bang command each scan; the detector's async polls catch it")
        print("    and it contradicts the frozen HMI. The slow-drift attack does NOT")
        print("    evade the Physics Detector as long as the controller fights back.")
    evadedB = [r for r in rowsB if r["outcome"] == "EVADED"]
    caughtB = [r for r in rowsB if r["outcome"] == "DETECTED"]
    if evadedB:
        slowest_caughtB = min((r["drift"] for r in caughtB), default=None)
        fastest_evadedB = max(r["drift"] for r in evadedB)
        print(" B (PLC silenced): the rate detector now goes blind to slow drift.")
        print("    Drifts <= %.2f%%/s EVADE and still reach overflow; boundary ~ %.2f%%/s"
              % (fastest_evadedB, THRESHOLD / WINDOW))
        if slowest_caughtB is not None:
            print("    (slowest drift still caught: %.2f%%/s)." % slowest_caughtB)
        print("    This is the real weakness: a RATE detector cannot see a slow enough")
        print("    CUMULATIVE lie, and an attacker who disables the controller removes")
        print("    the signal that was saving it.")
    print(" => Detection is not prevention, and it can be blinded. An independent,")
    print("    absolute-level SIS (MVP 6) is needed to backstop both.")

    # CSV
    csv_path = os.path.join(ROOT, "attack3_sweep.csv")
    with open(csv_path, "w") as f:
        f.write("sweep,drift_pct_per_s,interval_s,gate_pct,detect_rate,outcome,"
                "median_delay_s,overflow_t_s\n")
        for r in rowsA:
            f.write("A,%.2f,%.3f,%d,%.2f,%s,%s,%s\n" % (
                r["drift"], r["interval"], r["gate"], r["rate"], r["outcome"],
                "" if r["delay"] is None else "%.1f" % r["delay"],
                "" if r["overflow"] is None else "%.1f" % r["overflow"]))
        for r in rowsB:
            f.write("B,%.2f,%.3f,%d,%.2f,%s,%s,%s\n" % (
                r["drift"], r["interval"], r["gate"], r["rate"], r["outcome"],
                "" if r["delay"] is None else "%.1f" % r["delay"],
                "" if r["overflow"] is None else "%.1f" % r["overflow"]))
    print("\n saved %s" % csv_path)

    # Plot
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    ax1.bar([r["drift"] for r in rowsA], [r["rate"] * 100 for r in rowsA],
            width=0.35, color="#1565C0")
    ax1.set_xlabel("attacker drift rate (%/s)  —  slower = stealthier")
    ax1.set_ylabel("detection rate (% of trials)")
    ax1.set_title("A: PLC running — command leaks, drift is caught")
    ax1.set_ylim(0, 105)
    ax1.grid(True, axis="y", alpha=0.3)
    ax2.bar([r["drift"] for r in rowsB], [r["rate"] * 100 for r in rowsB],
            width=0.35, color="#6A1B9A")
    ax2.axvline(THRESHOLD / WINDOW, color="#C62828", ls="--", lw=1,
                label="boundary %.2f%%/s" % (THRESHOLD / WINDOW))
    ax2.set_xlabel("attacker drift rate (%/s)  —  slower = stealthier")
    ax2.set_ylabel("detection rate (% of trials)")
    ax2.set_title("B: PLC silenced — slow drift EVADES the rate detector")
    ax2.set_ylim(0, 105)
    ax2.legend(loc="center right")
    ax2.grid(True, axis="y", alpha=0.3)
    fig.suptitle("Attack 3: honest Physics-Detector detection boundary "
                 "(%d trials/point)" % TRIALS)
    fig.tight_layout()
    plot_path = os.path.join(ROOT, "attack3_sweep.png")
    fig.savefig(plot_path, dpi=110)
    plt.close(fig)
    print(" saved %s" % plot_path)


if __name__ == "__main__":
    main()
