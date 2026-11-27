#!/usr/bin/env python3
"""
Metrics & evaluation harness (real Modbus runs).

Runs each attack against GRAND DAM (undefended) and HIGH DAM (defended) for N
repeated trials over the REAL Modbus/TCP path and measures, per trial, with
nothing hardcoded:

  * IDS detection + latency      (defense/modbus_ids.py rule, via metrics/ids_probe.py)
  * Physics-detector detection + latency  (defense/physics_detector.py math, live)
  * peak true level, danger reached, SPILL (overflow) reached / prevented
  * SIS safety-intervention (did the independent SIS trip?)  [HIGH only]
  * recovery time (seconds from attack end until the level returns to band)

Plus a NORMAL-operation cell (no attack) to measure each detector's
false-positive rate.

B5 trial rigor:
  * Every trial draws a SEED; from it, randomised initial conditions (start
    level, river-inflow variation) and attack timing (start delay, hold) are
    derived, so no two trials are identical.
  * HIGH and GRAND are PAIRED on the same seed -> identical initial conditions
    per pair, so the only difference is the presence of defenses.
  * ABLATION (--ablation): HIGH : A4 is run across defense subsets
    (none / ids / pd / sis / ids+pd / ids+sis / all) to separate DETECTION from
    PREVENTION. Written to data/mvp11_ablation.csv.

Everything is a real run: fresh dam process per trial (level resets), the actual
attacker scripts over the socket, the real Scapy sniff (de-duplicated for the
loopback double-count), and the real detector math on live registers.

Run under sudo (the IDS probe needs raw sockets):
    sudo venv/bin/python metrics/run_trials.py --trials 10
    sudo venv/bin/python metrics/run_trials.py --ablation --trials 10
"""

from __future__ import annotations

import argparse
import collections
import datetime as _dt
import os
import random
import signal
import socket
import subprocess
import sys
import threading
import time

import numpy as np
from pymodbus.client import ModbusTcpClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from high_dam import (BASE_INFLOW, PUMP_RATE, GATE_RATE,  # noqa: E402
                      DANGER_LEVEL, SPILL_LEVEL)

PY = sys.executable
DATA = os.path.join(ROOT, "data")
TRIALS_DIR = os.path.join(DATA, "trials")
TRIALS_CSV = os.path.join(DATA, "mvp8_trials.csv")
ABLATION_CSV = os.path.join(DATA, "mvp11_ablation.csv")
CONTROL_PORT = 5020
SAFETY_PORT = 5021
BAND_HIGH = 80.0        # return-to-band threshold for recovery time

# Detector params — identical to defense/physics_detector.py defaults.
DT = 0.1
PD_POLL = 0.3
PD_WINDOW = 3.0
PD_THRESHOLD = 10.0

TRIAL_HEADER = ("cell,dam,attack,trial,defended,defenses,seed,start_level,river_amp,"
                "start_delay_s,hold_s,duration_s,"
                "ids_detected,ids_latency_s,pd_detected,pd_latency_s,"
                "peak_level,danger_reached,spilled,overflow_prevented,"
                "sis_tripped,recovery_s,trace_csv")
TRIAL_COLS = ["cell", "dam", "attack", "trial", "defended", "defenses", "seed",
              "start_level", "river_amp", "start_delay_s", "hold_s", "duration_s",
              "ids_detected", "ids_latency_s", "pd_detected", "pd_latency_s",
              "peak_level", "danger_reached", "spilled", "overflow_prevented",
              "sis_tripped", "recovery_s", "trace_csv"]


def expected_rate_per_s(pump, gate, dt_sim):
    per_tick = BASE_INFLOW + (PUMP_RATE if pump else 0.0) - GATE_RATE * (gate / 100.0)
    return per_tick / dt_sim


def attack_spec(attack):
    """Base argv (after the script) and base hold seconds."""
    H = {"a1": 10, "a2": 10, "a3": 18, "a4": 12}
    argv = {
        "a1": ["attacker/attack1_unauthorized_write.py", "127.0.0.1"],
        "a2": ["attacker/attack2_manipulation_of_view.py", "127.0.0.1"],
        "a3": ["attacker/attack3_stealth_drift.py", "127.0.0.1", "--drift", "3.0"],
        "a4": ["attacker/attack4_inhibit_safety.py", "127.0.0.1"],
        "none": None,
    }
    return argv[attack], H.get(attack, 10)


def trial_conditions(seed, attack):
    """Derive randomised ICs + attack timing from a seed (reproducible, paired)."""
    rng = random.Random(seed)
    base_hold = attack_spec(attack)[1]
    return {
        "seed": seed,
        "start_level": round(rng.uniform(45.0, 62.0), 1),     # initial reservoir %
        "river_amp": round(rng.uniform(0.03, 0.09), 3),       # inflow variation
        "start_delay": round(rng.uniform(0.6, 1.6), 2),       # warmup before attack
        "hold": base_hold + rng.randint(-2, 4),               # varied attack duration
    }


def _wait_port(port, timeout=12.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _launch(cmd, logpath):
    f = open(logpath, "w")
    return subprocess.Popen(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT), f


def _monitor(client, stop, rows, ev, want_pd):
    """Observer (+ live physics detector if want_pd) on one client @ 0.1 s."""
    hist = collections.deque()
    last_pd = 0.0
    while not stop.is_set():
        t = time.time()
        try:
            rr = client.read_holding_registers(address=0, count=7, device_id=1)
        except Exception:
            time.sleep(0.1)
            continue
        if not rr.isError():
            r = rr.registers
            rows.append((t, r[0] / 10.0, r[5] / 10.0, r[1], r[2], r[6]))
            if want_pd and t - last_pd >= PD_POLL:
                last_pd = t
                hist.append((t, r[5] / 10.0, expected_rate_per_s(r[1], r[2], DT)))
                while hist and (t - hist[0][0]) > PD_WINDOW:
                    hist.popleft()
                if len(hist) >= 3 and (hist[-1][0] - hist[0][0]) >= 0.6 * PD_WINDOW:
                    ts = np.array([h[0] for h in hist])
                    reps = np.array([h[1] for h in hist])
                    rates = np.array([h[2] for h in hist])
                    div = float(np.trapezoid(rates, ts)) - float(reps[-1] - reps[0])
                    if abs(div) > PD_THRESHOLD and ev["pd"] is None:
                        ev["pd"] = t
        time.sleep(0.1)


def run_trial(dam_key, attack, idx, logdir, cond, defenses):
    """One real trial. `defenses` is a set subset of {'ids','pd','sis'} (HIGH)."""
    sim = "high_dam.py" if dam_key == "high" else "grand_dam.py"
    cell = "%s:%s" % (dam_key, attack)
    use_ids = "ids" in defenses
    use_pd = "pd" in defenses
    use_sis = "sis" in defenses
    procs, files = [], []

    # 1) fresh dam with this trial's randomised ICs. HIGH binds the SIS channel.
    dam_cmd = [PY, sim, "--dt", str(DT), "--start", str(cond["start_level"]),
               "--river-var", str(cond["river_amp"])]
    dam_p, dam_f = _launch(dam_cmd, os.path.join(logdir, "dam.log"))
    procs.append(dam_p); files.append(dam_f)
    if not _wait_port(CONTROL_PORT):
        _teardown(procs, files)
        raise RuntimeError("[%s #%d] dam port did not come up" % (cell, idx))

    # 2) independent SIS (only if enabled) — HIGH DAM binds the safety channel
    sis_log = os.path.join(logdir, "sis.log")
    open(sis_log, "w").close()
    if dam_key == "high" and use_sis:
        _wait_port(SAFETY_PORT)
        sis_p, sis_f = _launch([PY, "defense/sis.py", "--port", str(SAFETY_PORT),
                                "--log", sis_log], os.path.join(logdir, "sis_stdout.log"))
        procs.append(sis_p); files.append(sis_f)

    # 3) IDS probe (only if enabled)
    ev = {"ids": None, "pd": None}
    ids_out = os.path.join(logdir, "ids_alerts.txt")
    if os.path.exists(ids_out):
        os.remove(ids_out)
    if use_ids:
        ids_cmd = ["sudo", "-n", PY, "metrics/ids_probe.py", "--port",
                   str(CONTROL_PORT), "--out", ids_out,
                   "--timeout", str(cond["hold"] + 10)]
        ids_p, ids_f = _launch(ids_cmd, os.path.join(logdir, "ids_probe.log"))
        procs.append(ids_p); files.append(ids_f)

    # 4) monitor client (observer + optional live physics detector)
    client = ModbusTcpClient("127.0.0.1", port=CONTROL_PORT, timeout=3.0)
    client.connect()
    rows = []
    stop = threading.Event()
    mon = threading.Thread(target=_monitor, args=(client, stop, rows, ev, use_pd))
    mon.start()
    time.sleep(cond["start_delay"])            # warm up before the attack

    # 5) the attack (t0 = attack launch, the latency reference)
    argv, _ = attack_spec(attack)
    t0 = time.time()
    atk_p = None
    attack_end = None
    if argv is not None:
        full = argv + ["--port", str(CONTROL_PORT), "--hold", str(cond["hold"])]
        atk_p, atk_f = _launch([PY] + full, os.path.join(logdir, "attack.log"))
        procs.append(atk_p); files.append(atk_f)

    # 6) run until the attack finishes, then observe recovery for a short window
    deadline = t0 + cond["hold"] + 6
    recovery_window = 6.0
    while time.time() < deadline:
        if atk_p is not None and atk_p.poll() is not None:
            attack_end = time.time()
            break
        if argv is None and time.time() - t0 >= cond["hold"]:
            attack_end = time.time()
            break
        time.sleep(0.1)
    if attack_end is None:
        attack_end = time.time()
    # keep observing so recovery-to-band can be measured
    obs_end = attack_end + recovery_window
    while time.time() < obs_end:
        time.sleep(0.1)

    stop.set(); mon.join(timeout=3.0)
    client.close()
    _teardown(procs, files)

    # IDS first-alert epoch from the probe's output
    if use_ids and os.path.exists(ids_out):
        try:
            with open(ids_out) as f:
                epochs = [float(x) for x in f if x.strip()]
            if epochs:
                ev["ids"] = min(epochs)
        except OSError:
            pass

    # SIS intervention: did the independent SIS trip during this trial?
    sis_tripped = None
    if dam_key == "high" and use_sis:
        sis_tripped = False
        try:
            with open(sis_log) as f:
                sis_tripped = any("SIS TRIP" in ln for ln in f)
        except OSError:
            pass

    peak = max((r[1] for r in rows), default=0.0)
    danger = peak >= DANGER_LEVEL
    spilled = peak >= SPILL_LEVEL
    duration = (rows[-1][0] - rows[0][0]) if rows else 0.0

    # recovery time: from attack end until the TRUE level is back in band (<80 %)
    recovery_s = None
    for (t, tr, *_rest) in rows:
        if t >= attack_end and tr < BAND_HIGH:
            recovery_s = round(t - attack_end, 2)
            break

    defended = len(defenses) > 0
    ids_lat = (ev["ids"] - t0) if (use_ids and ev["ids"]) else None
    pd_lat = (ev["pd"] - t0) if (use_pd and ev["pd"]) else None

    os.makedirs(TRIALS_DIR, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    trace = os.path.join(TRIALS_DIR, "%s_%s_t%02d_%s.csv" % (dam_key, attack, idx, ts))
    with open(trace, "w") as f:
        f.write("t,true_level,reported,pump,gate,safety_inhibit\n")
        t_start = rows[0][0] if rows else 0.0
        for (t, tr, rep, p, g, inh) in rows:
            f.write("%.2f,%.1f,%.1f,%d,%d,%d\n" % (t - t_start, tr, rep, p, g, inh))

    return {
        "cell": cell, "dam": dam_key, "attack": attack, "trial": idx,
        "defended": "yes" if defended else "no",
        "defenses": "+".join(sorted(defenses)) if defenses else "none",
        "seed": cond["seed"], "start_level": cond["start_level"],
        "river_amp": cond["river_amp"], "start_delay_s": cond["start_delay"],
        "hold_s": cond["hold"], "duration_s": duration,
        "ids_detected": (ev["ids"] is not None) if use_ids else None,
        "ids_latency_s": ids_lat,
        "pd_detected": (ev["pd"] is not None) if use_pd else None,
        "pd_latency_s": pd_lat, "peak_level": peak, "danger_reached": danger,
        "spilled": spilled, "overflow_prevented": "yes" if not spilled else "no",
        "sis_tripped": sis_tripped, "recovery_s": recovery_s,
        "trace_csv": os.path.relpath(trace, ROOT),
    }


def _teardown(procs, files):
    for p in procs:
        if p.poll() is None:
            try:
                p.send_signal(signal.SIGINT)
            except OSError:
                pass
    time.sleep(1.2)
    for p in procs:
        if p.poll() is None:
            p.terminate()
    time.sleep(0.3)
    for p in procs:
        if p.poll() is None:
            p.kill()
    subprocess.call(["sudo", "-n", "pkill", "-f", "metrics/ids_probe.py"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for pat in ("high_dam.py", "grand_dam.py", "defense/sis.py"):
        subprocess.call(["pkill", "-f", pat],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for f in files:
        try:
            f.close()
        except OSError:
            pass
    time.sleep(0.4)


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return "%.3f" % v
    return str(v)


def append_row(row, csv_path, extra_cols=None):
    cols = TRIAL_COLS + (extra_cols or [])
    new = not os.path.exists(csv_path)
    with open(csv_path, "a") as f:
        if new:
            f.write(",".join(cols) + "\n")
        f.write(",".join(_fmt(row.get(k)) for k in cols) + "\n")


def run_matrix(args):
    logdir = os.path.join(DATA, "_logs", "trials")
    os.makedirs(logdir, exist_ok=True)
    if args.fresh and os.path.exists(TRIALS_CSV):
        os.remove(TRIALS_CSV)
    attacks = ["a1", "a2", "a3", "a4"]
    total = (len(attacks) * 2 + 1) * args.trials
    done = 0
    t_begin = time.time()
    print("Trial matrix: %d attacks x {grand,high} + normal, N=%d -> %d real runs"
          % (len(attacks), args.trials, total))
    for atk in attacks:
        for i in range(1, args.trials + 1):
            seed = args.seed + {"a1": 100, "a2": 200, "a3": 300, "a4": 400}[atk] + i  # paired seed
            cond = trial_conditions(seed, atk)
            for dam in ("grand", "high"):                    # PAIRED: same cond
                defenses = {"ids", "pd", "sis"} if dam == "high" else set()
                done += _one(dam, atk, i, logdir, cond, defenses, TRIALS_CSV,
                             done, total, t_begin)
    # normal-operation false-positive baseline (HIGH, all defenses)
    for i in range(1, args.trials + 1):
        cond = trial_conditions(args.seed + 7000 + i, "none")
        done += _one("high", "none", i, logdir, cond, {"ids", "pd", "sis"},
                     TRIALS_CSV, done, total, t_begin)
    print("matrix done: %d/%d in %.0fs -> %s"
          % (done, total, time.time() - t_begin, os.path.relpath(TRIALS_CSV, ROOT)))


ABLATION_CONFIGS = [
    set(), {"ids"}, {"pd"}, {"sis"},
    {"ids", "pd"}, {"ids", "sis"}, {"ids", "pd", "sis"},
]


def run_ablation(args):
    logdir = os.path.join(DATA, "_logs", "ablation")
    os.makedirs(logdir, exist_ok=True)
    if os.path.exists(ABLATION_CSV):
        os.remove(ABLATION_CSV)
    total = len(ABLATION_CONFIGS) * args.trials
    done = 0
    t_begin = time.time()
    print("Ablation: HIGH:a4 x %d defense configs, N=%d -> %d real runs"
          % (len(ABLATION_CONFIGS), args.trials, total))
    for defenses in ABLATION_CONFIGS:
        for i in range(1, args.trials + 1):
            cond = trial_conditions(args.seed + 9000 + i, "a4")
            row = run_trial("high", "a4", i, logdir, cond, defenses)
            row["config"] = "+".join(sorted(defenses)) if defenses else "none"
            append_row(row, ABLATION_CSV, extra_cols=["config"])
            done += 1
            print(" [%3d/%3d] a4 cfg=%-14s #%02d peak=%5.1f spill=%-3s sis=%-4s "
                  "ids=%-3s pd=%-3s rec=%s"
                  % (done, total, row["config"], i, row["peak_level"],
                     "yes" if row["spilled"] else "no",
                     _fmt(row["sis_tripped"]) or "-",
                     _fmt(row["ids_detected"]) or "-",
                     _fmt(row["pd_detected"]) or "-",
                     _fmt(row["recovery_s"]) or "-"), flush=True)
    print("ablation done: %d/%d in %.0fs -> %s"
          % (done, total, time.time() - t_begin, os.path.relpath(ABLATION_CSV, ROOT)))


def _one(dam, atk, i, logdir, cond, defenses, csv_path, done, total, t_begin):
    try:
        row = run_trial(dam, atk, i, logdir, cond, defenses)
        append_row(row, csv_path)
        ids = ("IDS %.1fs" % row["ids_latency_s"]) if row["ids_latency_s"] else "IDS -"
        pd = ("PD %.1fs" % row["pd_latency_s"]) if row["pd_latency_s"] else "PD -"
        print(" [%3d/%3d] %-9s #%02d start=%.0f peak=%5.1f spill=%-3s sis=%-4s %s %s rec=%s"
              % (done + 1, total, row["cell"], i, cond["start_level"],
                 row["peak_level"], "yes" if row["spilled"] else "no",
                 _fmt(row["sis_tripped"]) or "-", ids, pd,
                 _fmt(row["recovery_s"]) or "-"), flush=True)
        return 1
    except Exception as e:  # noqa: BLE001
        print(" [ERR] %s:%s #%d -> %s" % (dam, atk, i, e), flush=True)
        _teardown([], [])
        time.sleep(1.0)
        return 0


def main():
    ap = argparse.ArgumentParser(description="Metrics harness (real runs).")
    ap.add_argument("--trials", type=int, default=10, help="repeats per cell (N)")
    ap.add_argument("--seed", type=int, default=1000, help="base RNG seed")
    ap.add_argument("--fresh", action="store_true",
                    help="truncate data/mvp8_trials.csv before running")
    ap.add_argument("--ablation", action="store_true",
                    help="run the HIGH:a4 defense-ablation study instead")
    args = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    if args.ablation:
        run_ablation(args)
    else:
        run_matrix(args)


if __name__ == "__main__":
    main()
