#!/usr/bin/env python3
"""
IMPACT LAYER (MVP 7) — scenario capture via a passive Modbus observer.

Produces the REAL under-attack telemetry that the consequence model
(impact/consequence.py) consumes. It is a read-only observer: it opens its own
Modbus/TCP client to the dam's control port and polls the TRUE level (reg 0)
and the control image (regs 0..6) at a fixed cadence while the live Attack 4
runs over the same network. Nothing is injected — this is sniffed ground truth,
exactly the kind of real data the lab commits to.

For one scenario it orchestrates the whole stand:
    dam process  (+ independent SIS, on HIGH DAM only)
    + the live Attack 4 (T0836 Modify Parameter: disable safety trip + drive overflow)
    + this observer recording reg 0..6 to a timestamped CSV under data/

Each run appends a new file to data/ so captures accumulate into a dataset the
metrics (MVP 8) and the final report can cite.

Register map (control context): 0=true level x10, 1=pump, 2=gate %,
3=sp_low x10, 4=sp_high x10, 5=reported/HMI x10, 6=safety_inhibit.

Run on the HIGH DAM host (venv python + pymodbus 3.16.2):
    venv/bin/python impact/capture.py high     # defended (dam + SIS)
    venv/bin/python impact/capture.py grand     # undefended twin
"""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import signal
import socket
import subprocess
import sys
import time

from pymodbus.client import ModbusTcpClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
PY = sys.executable  # the venv python running this script

CONTROL_PORT = 5020
SAFETY_PORT = 5021


def _wait_port(host: str, port: int, timeout: float = 10.0) -> bool:
    """Block until a TCP listener accepts, or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _launch(cmd, logpath):
    log = open(logpath, "w")
    return subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT), log


def run_scenario(scenario: str, dt: float, hold: float, record: float,
                 interval: float, logdir: str) -> str:
    defended = scenario == "high"
    sim = "high_dam.py" if defended else "grand_dam.py"
    label = "HIGH DAM (defended)" if defended else "GRAND DAM (undefended)"

    os.makedirs(DATA_DIR, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_csv = os.path.join(DATA_DIR, "%s_attack4_%s.csv" % (scenario, ts))

    procs = []
    logs = []
    print("=" * 70)
    print(" CAPTURE — %s  (Attack 4: inhibit safety + overflow)" % label)
    print("=" * 70)

    # 1) dam (HIGH DAM binds the isolated SIS channel on 5021 by default)
    dam_p, dam_l = _launch([PY, sim, "--dt", str(dt)],
                           os.path.join(logdir, "dam_%s.log" % scenario))
    procs.append(dam_p); logs.append(dam_l)
    if not _wait_port("127.0.0.1", CONTROL_PORT):
        _shutdown(procs, logs)
        raise RuntimeError("dam control port %d never came up" % CONTROL_PORT)

    # 2) independent SIS (defended scenario only)
    sis_p = None
    if defended:
        if not _wait_port("127.0.0.1", SAFETY_PORT):
            _shutdown(procs, logs)
            raise RuntimeError("SIS safety port %d never came up" % SAFETY_PORT)
        sis_p, sis_l = _launch([PY, "defense/sis.py", "--port", str(SAFETY_PORT)],
                               os.path.join(logdir, "sis_%s.log" % scenario))
        procs.append(sis_p); logs.append(sis_l)
        time.sleep(0.5)

    # 3) the live attack over the control network
    atk_log = os.path.join(logdir, "attack4_%s.log" % scenario)
    atk_p, atk_l = _launch(
        [PY, "attacker/attack4_inhibit_safety.py", "127.0.0.1",
         "--hold", str(hold)], atk_log)
    procs.append(atk_p); logs.append(atk_l)

    # 4) passive observer — our own client, read-only, reg 0..6 ground truth
    client = ModbusTcpClient("127.0.0.1", port=CONTROL_PORT, timeout=3.0)
    if not client.connect():
        _shutdown(procs, logs)
        raise RuntimeError("observer could not connect to the dam")

    rows = []
    t0 = time.time()
    print(" observing reg 0..6 every %.2fs for %.0fs ..." % (interval, record))
    sys.stdout.flush()
    atk_done_at = None
    try:
        while True:
            now = time.time() - t0
            rr = client.read_holding_registers(address=0, count=7, device_id=1)
            if not rr.isError():
                r = rr.registers
                rows.append((now, r[0] / 10.0, r[5] / 10.0, r[1], r[2], r[6]))
            if atk_done_at is None and atk_p.poll() is not None:
                atk_done_at = now  # attack finished (held out, or spilled early)
            if now >= record:
                break
            time.sleep(interval)
    finally:
        client.close()
        _shutdown(procs, logs)

    with open(out_csv, "w") as f:
        f.write("name,t,true_level,reported,pump,gate,safety_inhibit\n")
        for (t, lv, rep, pump, gate, inh) in rows:
            f.write("%s,%.2f,%.1f,%.1f,%d,%d,%d\n"
                    % (label, t, lv, rep, pump, gate, inh))

    peak = max((r[1] for r in rows), default=0.0)
    print(" captured %d samples (peak true level %.1f%%) -> %s"
          % (len(rows), peak, os.path.relpath(out_csv, ROOT)))
    print(" attack verdict:")
    try:
        with open(atk_log) as f:
            tail = [ln.rstrip() for ln in f if ln.strip()][-3:]
        for ln in tail:
            print("   " + ln)
    except OSError:
        pass
    print("")
    return out_csv


def _shutdown(procs, logs):
    # SIGINT first (lets the dam print its summary / SIS its trip count)
    for p in procs:
        if p.poll() is None:
            try:
                p.send_signal(signal.SIGINT)
            except OSError:
                pass
    time.sleep(1.5)
    for p in procs:
        if p.poll() is None:
            p.terminate()
    time.sleep(0.3)
    for p in procs:
        if p.poll() is None:
            p.kill()
    for l in logs:
        try:
            l.close()
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser(description="Capture under-attack telemetry.")
    ap.add_argument("scenario", choices=["high", "grand"],
                    help="high = defended (dam+SIS); grand = undefended twin")
    ap.add_argument("--dt", type=float, default=0.1, help="dam sim tick (s)")
    ap.add_argument("--hold", type=float, default=16.0, help="attack hold (s)")
    ap.add_argument("--record", type=float, default=20.0,
                    help="total observation window (s); includes a recovery tail")
    ap.add_argument("--interval", type=float, default=0.1,
                    help="observer poll interval (s)")
    ap.add_argument("--logdir", default=None, help="where to put process logs")
    args = ap.parse_args()

    logdir = args.logdir or os.path.join(DATA_DIR, "_logs")
    os.makedirs(logdir, exist_ok=True)
    out = run_scenario(args.scenario, args.dt, args.hold, args.record,
                       args.interval, logdir)
    print("done: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
