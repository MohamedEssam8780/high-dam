#!/usr/bin/env python3
"""
MVP 8 — metrics & evaluation harness (the statistical-credibility milestone).

Runs each attack (1-4) against GRAND DAM (undefended) and HIGH DAM (defended)
for N repeated trials over the REAL Modbus/TCP path, and measures, per trial,
with nothing hardcoded:

  * IDS detection + latency      (defense/modbus_ids.py rule, via metrics/ids_probe.py)
  * Physics-detector detection + latency  (defense/physics_detector.py math, live)
  * peak true level, danger reached, SPILL (overflow) reached / prevented

Plus a NORMAL-operation cell (no attack) to measure each detector's
false-positive rate.

Everything is a real run: fresh dam process per trial (so the level resets),
the actual attacker scripts over the socket, the real Scapy sniff (de-duplicated
for the loopback double-count), and the real detector math on live registers.
Per-trial measurements are appended to data/mvp8_trials.csv (the committed
dataset); full per-trial level traces go to data/trials/ (regenerable, ignored).

Run under sudo (the IDS probe needs raw sockets):
    sudo venv/bin/python metrics/run_trials.py --trials 10
    sudo venv/bin/python metrics/run_trials.py --trials 2 --cells high:a4,grand:a4
"""

from __future__ import annotations

import argparse
import collections
import datetime as _dt
import os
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
CONTROL_PORT = 5020
SAFETY_PORT = 5021

# Detector params — identical to defense/physics_detector.py defaults.
DT = 0.1
PD_POLL = 0.3
PD_WINDOW = 3.0
PD_THRESHOLD = 10.0

TRIAL_HEADER = ("cell,dam,attack,trial,defended,duration_s,"
                "ids_detected,ids_latency_s,pd_detected,pd_latency_s,"
                "peak_level,danger_reached,spilled,overflow_prevented,trace_csv")


def expected_rate_per_s(pump, gate, dt_sim):
    per_tick = BASE_INFLOW + (PUMP_RATE if pump else 0.0) - GATE_RATE * (gate / 100.0)
    return per_tick / dt_sim


# --- attack specs: argv (after the script), max run seconds -----------------
def attack_spec(attack):
    H = {"a1": 12, "a2": 12, "a3": 22, "a4": 14}
    argv = {
        "a1": ["attacker/attack1_unauthorized_write.py", "127.0.0.1", "--hold", "12"],
        "a2": ["attacker/attack2_manipulation_of_view.py", "127.0.0.1", "--hold", "12"],
        "a3": ["attacker/attack3_stealth_drift.py", "127.0.0.1",
               "--drift", "3.0", "--hold", "20"],
        "a4": ["attacker/attack4_inhibit_safety.py", "127.0.0.1", "--hold", "12"],
        "none": None,
    }
    return argv[attack], H.get(attack, 12)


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


def _monitor(client, stop, rows, ev):
    """Observer + live physics detector on one client (reg 0..6 @ 0.1s)."""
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
            true = r[0] / 10.0
            rep = r[5] / 10.0
            rows.append((t, true, rep, r[1], r[2], r[6]))
            if t - last_pd >= PD_POLL:
                last_pd = t
                hist.append((t, rep, expected_rate_per_s(r[1], r[2], DT)))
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


def run_trial(dam_key, attack, idx, logdir):
    defended = dam_key == "high"
    sim = "high_dam.py" if defended else "grand_dam.py"
    cell = "%s:%s" % (dam_key, attack)
    procs, files = [], []

    # 1) fresh dam (resets level). HIGH DAM also binds the isolated SIS channel.
    dam_p, dam_f = _launch([PY, sim, "--dt", str(DT)],
                           os.path.join(logdir, "dam.log"))
    procs.append(dam_p); files.append(dam_f)
    if not _wait_port(CONTROL_PORT):
        _teardown(procs, files)
        raise RuntimeError("[%s #%d] dam port did not come up" % (cell, idx))

    # 2) independent SIS (HIGH DAM only)
    if defended:
        _wait_port(SAFETY_PORT)
        sis_p, sis_f = _launch([PY, "defense/sis.py", "--port", str(SAFETY_PORT)],
                               os.path.join(logdir, "sis.log"))
        procs.append(sis_p); files.append(sis_f)

    # 3) detectors (HIGH DAM only — GRAND is undefended, observer only)
    ev = {"ids": None, "pd": None}
    ids_out = os.path.join(logdir, "ids_alerts.txt")
    ids_p = None
    if defended:
        # allow-list left empty: in this lab nothing writes legitimately over the
        # network, so every network write is unauthorized (the attacker's).
        ids_cmd = ["sudo", "-n", PY, "metrics/ids_probe.py", "--port",
                   str(CONTROL_PORT), "--out", ids_out,
                   "--timeout", str(attack_spec(attack)[1] + 4)]
        ids_p, ids_f = _launch(ids_cmd, os.path.join(logdir, "ids_probe.log"))
        procs.append(ids_p); files.append(ids_f)

    # 4) monitor client (observer + live physics detector)
    client = ModbusTcpClient("127.0.0.1", port=CONTROL_PORT, timeout=3.0)
    client.connect()
    rows = []
    stop = threading.Event()
    mon = threading.Thread(target=_monitor, args=(client, stop, rows, ev))
    mon.start()
    time.sleep(0.6)  # warm up detectors before the attack starts

    # 5) the attack (t0 = attack launch, the latency reference)
    argv, maxdur = attack_spec(attack)
    t0 = time.time()
    atk_p = None
    if argv is not None:
        atk_p, atk_f = _launch([PY] + argv, os.path.join(logdir, "attack.log"))
        procs.append(atk_p); files.append(atk_f)

    # 6) run until the attack finishes (+tail) or the window elapses
    deadline = t0 + maxdur
    while time.time() < deadline:
        if atk_p is not None and atk_p.poll() is not None:
            time.sleep(1.5)  # tail: let detectors/SIS settle after the attack
            break
        if argv is None and time.time() - t0 >= maxdur:
            break
        time.sleep(0.1)

    stop.set(); mon.join(timeout=3.0)
    client.close()
    _teardown(procs, files)

    # IDS first-alert epoch from the probe's output
    if defended and os.path.exists(ids_out):
        try:
            with open(ids_out) as f:
                epochs = [float(x) for x in f if x.strip()]
            if epochs:
                ev["ids"] = min(epochs)
        except OSError:
            pass

    peak = max((r[1] for r in rows), default=0.0)
    danger = peak >= DANGER_LEVEL
    spilled = peak >= SPILL_LEVEL
    duration = (rows[-1][0] - rows[0][0]) if rows else 0.0
    # Detection is only reported for the DEFENDED plant. On GRAND the monitor
    # runs purely as the observer (for peak/overflow); no detector is deployed.
    ids_lat = (ev["ids"] - t0) if (defended and ev["ids"]) else None
    pd_lat = (ev["pd"] - t0) if (defended and ev["pd"]) else None

    # save the full trace (dataset, but regenerable -> data/trials/, ignored)
    os.makedirs(TRIALS_DIR, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    trace = os.path.join(TRIALS_DIR, "%s_%s_t%02d_%s.csv"
                         % (dam_key, attack, idx, ts))
    with open(trace, "w") as f:
        f.write("t,true_level,reported,pump,gate,safety_inhibit\n")
        t_start = rows[0][0] if rows else 0.0
        for (t, tr, rep, p, g, inh) in rows:
            f.write("%.2f,%.1f,%.1f,%d,%d,%d\n" % (t - t_start, tr, rep, p, g, inh))

    prevented = "yes" if not spilled else "no"
    return {
        "cell": cell, "dam": dam_key, "attack": attack, "trial": idx,
        "defended": "yes" if defended else "no", "duration_s": duration,
        "ids_detected": ev["ids"] is not None if defended else None,
        "ids_latency_s": ids_lat, "pd_detected": ev["pd"] is not None if defended else None,
        "pd_latency_s": pd_lat, "peak_level": peak, "danger_reached": danger,
        "spilled": spilled, "overflow_prevented": prevented,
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
    # IDS probe runs under sudo -> SIGINT from a non-root parent may not reach it
    subprocess.call(["sudo", "-n", "pkill", "-f", "metrics/ids_probe.py"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.call(["pkill", "-f", "high_dam.py"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.call(["pkill", "-f", "grand_dam.py"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.call(["pkill", "-f", "defense/sis.py"],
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


def append_row(row):
    new = not os.path.exists(TRIALS_CSV)
    with open(TRIALS_CSV, "a") as f:
        if new:
            f.write(TRIAL_HEADER + "\n")
        f.write(",".join(_fmt(row[k]) for k in [
            "cell", "dam", "attack", "trial", "defended", "duration_s",
            "ids_detected", "ids_latency_s", "pd_detected", "pd_latency_s",
            "peak_level", "danger_reached", "spilled", "overflow_prevented",
            "trace_csv"]) + "\n")


def default_cells():
    cells = []
    for dam in ("grand", "high"):
        for atk in ("a1", "a2", "a3", "a4"):
            cells.append((dam, atk))
    cells.append(("high", "none"))  # false-positive baseline
    return cells


def parse_cells(spec):
    out = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        dam, atk = tok.split(":")
        out.append((dam, atk))
    return out


def main():
    ap = argparse.ArgumentParser(description="MVP 8 metrics harness.")
    ap.add_argument("--trials", type=int, default=10, help="repeats per cell (N)")
    ap.add_argument("--cells", default=None,
                    help="comma list like high:a4,grand:a1 (default: all)")
    ap.add_argument("--fresh", action="store_true",
                    help="truncate data/mvp8_trials.csv before running")
    args = ap.parse_args()

    os.makedirs(DATA, exist_ok=True)
    logdir = os.path.join(DATA, "_logs", "mvp8")
    os.makedirs(logdir, exist_ok=True)
    if args.fresh and os.path.exists(TRIALS_CSV):
        os.remove(TRIALS_CSV)

    cells = parse_cells(args.cells) if args.cells else default_cells()
    total = len(cells) * args.trials
    print("MVP 8 metrics: %d cells x %d trials = %d real runs"
          % (len(cells), args.trials, total))
    done = 0
    t_begin = time.time()
    for dam, atk in cells:
        for i in range(1, args.trials + 1):
            try:
                row = run_trial(dam, atk, i, logdir)
                append_row(row)
                done += 1
                ids = (("IDS %.1fs" % row["ids_latency_s"]) if row["ids_latency_s"]
                       else ("IDS -" if row["defended"] == "yes" else "IDS n/a"))
                pd = (("PD %.1fs" % row["pd_latency_s"]) if row["pd_latency_s"]
                      else ("PD -" if row["defended"] == "yes" else "PD n/a"))
                print(" [%3d/%3d] %-9s #%02d  peak=%5.1f%%  spill=%-3s  %s  %s"
                      % (done, total, row["cell"], i, row["peak_level"],
                         "yes" if row["spilled"] else "no", ids, pd), flush=True)
            except Exception as e:  # noqa: BLE001
                print(" [ERR] %s:%s #%d -> %s" % (dam, atk, i, e), flush=True)
                _teardown([], [])
                time.sleep(1.0)
    print("done: %d/%d trials in %.0fs -> %s"
          % (done, total, time.time() - t_begin, os.path.relpath(TRIALS_CSV, ROOT)))


if __name__ == "__main__":
    main()
