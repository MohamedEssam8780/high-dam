#!/usr/bin/env python3
"""
HIGH DAM dashboard — attack-scenario driver.

Runs the REAL attacker scripts in a timed loop so the live dashboard always has
something to show, and records each launch (what fired, against which dam, with
which ATT&CK-for-ICS techniques) to attack.log for the dashboard's coverage
mini-map. The attacks themselves are the real thing over Modbus/TCP; only the
*event log* is written here (a real record of real launches — nothing fabricated).

Sequence per cycle (against the defended HIGH DAM unless noted):
  recon -> A1 unauthorized write -> A2 manipulation of view -> A3 stealth drift
  -> A4 inhibit safety on GRAND (undefended, spills) -> A4 on HIGH (SIS holds)
  -> calm, repeat.

Generic, fictional, isolated educational testbed.

    venv/bin/python dashboard/attack_scenario.py --high-port 5020 --grand-port 5030
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

STEPS = [
    # (name, script, target, techniques, extra args, run seconds cap)
    ("recon", "attacker/recon_read.py", "high",
     ["T0846", "T0888", "T0801"], [], 8),
    ("attack1-unauthorized-write", "attacker/attack1_unauthorized_write.py", "high",
     ["T0831", "T0836", "T0855"], ["--hold", "9"], 11),
    ("attack2-manipulation-of-view", "attacker/attack2_manipulation_of_view.py", "high",
     ["T0832"], ["--hold", "9"], 11),
    ("attack3-stealth-drift", "attacker/attack3_stealth_drift.py", "high",
     ["T0832"], ["--drift", "3.0", "--hold", "16"], 18),
    ("attack4-inhibit-safety-GRAND", "attacker/attack4_inhibit_safety.py", "grand",
     ["T0878"], ["--hold", "10"], 12),
    ("attack4-inhibit-safety-HIGH", "attacker/attack4_inhibit_safety.py", "high",
     ["T0878"], ["--hold", "10"], 12),
]


def log(logpath, msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    with open(logpath, "a") as f:
        f.write(line + "\n")
    print(line, flush=True)


def main():
    ap = argparse.ArgumentParser(description="Dashboard attack scenario driver.")
    ap.add_argument("--high-port", type=int, default=5020)
    ap.add_argument("--grand-port", type=int, default=5030)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--logdir", default=os.path.join(ROOT, "dashboard", "_run"))
    ap.add_argument("--once", action="store_true", help="one cycle then stop")
    ap.add_argument("--calm", type=float, default=7.0,
                    help="idle seconds between cycles (let the dam recover)")
    args = ap.parse_args()

    os.makedirs(args.logdir, exist_ok=True)
    logpath = os.path.join(args.logdir, "attack.log")
    open(logpath, "a").close()

    cycle = 0
    while True:
        cycle += 1
        log(logpath, "IDLE cycle %d starting — calm" % cycle)
        time.sleep(args.calm)
        for name, script, target, techs, extra, cap in STEPS:
            port = args.grand_port if target == "grand" else args.high_port
            log(logpath, "FIRING %s target=%s techniques=%s"
                % (name, target, ",".join(techs)))
            cmd = [PY, script, args.host, "--port", str(port)] + extra
            try:
                subprocess.run(cmd, cwd=ROOT, timeout=cap,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                pass
            except Exception as e:  # noqa: BLE001
                log(logpath, "ERROR %s: %s" % (name, e))
            log(logpath, "DONE %s" % name)
            time.sleep(1.5)
        if args.once:
            log(logpath, "IDLE scenario complete (--once)")
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
