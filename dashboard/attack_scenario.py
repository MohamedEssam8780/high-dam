#!/usr/bin/env python3
"""
HIGH DAM dashboard — attack-scenario driver.

Runs the REAL attacker scripts in a timed loop so the live dashboard always has
something to show, and records each launch (what fired, against which dam, with
which ATT&CK-for-ICS techniques) to attack.log for the dashboard's coverage
mini-map. The attacks themselves are the real thing over Modbus/TCP; only the
*event log* is written here (a real record of real launches — nothing fabricated).

Sequence per cycle (against the defended HIGH DAM unless noted):
  recon (HIGH, then GRAND) -> A1 unauthorized write -> A2 manipulation of view -> A3 stealth drift
  -> A4 inhibit safety on GRAND (undefended, spills) -> A4 on HIGH (SIS holds)
  -> calm, repeat.

After every step an allow-listed ENGINEERING WORKSTATION (a distinct source
address, default 127.0.0.2 — the IDS is started with --allow for it) restores
the operating parameters the attacks tamper with (setpoints 30/80, reg-6 safety
inhibit cleared) and waits for the plant to return to its band, so each attack
starts from a normal plant and normal windows really are normal. Restores are
logged as RESTORE events, never as attacks.

attack.log line format (parsed by dashboard/app.py):
  [HH:MM:SS] FIRING <name> target=<dam> techniques=<T..,T..> src=<ip> t=<epoch>
  [HH:MM:SS] DONE <name> t=<epoch> rc=<exit code>
  [HH:MM:SS] RESTORE target=<dam> by=<ews ip> level=<before>-><after> t=<epoch>

Generic, fictional, isolated educational testbed.

    venv/bin/python dashboard/attack_scenario.py --high-port 5020 --grand-port 5030
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

STEPS = [
    # (name, script, target, techniques, extra args, run seconds cap)
    ("recon", "attacker/recon_read.py", "high",
     ["T0846", "T0888", "T0801"], [], 8),
    # D7: the SAME recon against the undefended twin (no honeypot there) — A/B
    ("recon-GRAND", "attacker/recon_read.py", "grand",
     ["T0846", "T0888", "T0801"], [], 8),
    ("attack1-unauthorized-write", "attacker/attack1_unauthorized_write.py", "high",
     ["T0831", "T0836", "T0855"], ["--hold", "9"], 11),
    ("attack2-manipulation-of-view", "attacker/attack2_manipulation_of_view.py", "high",
     ["T0832"], ["--hold", "9"], 11),
    ("attack3-stealth-drift", "attacker/attack3_stealth_drift.py", "high",
     ["T0832"], ["--drift", "3.0", "--hold", "16"], 18),
    ("attack4-inhibit-safety-GRAND", "attacker/attack4_inhibit_safety.py", "grand",
     ["T0836"], ["--hold", "10"], 12),      # T0836 Modify Parameter -> impact T0837/T0880
    ("attack4-inhibit-safety-HIGH", "attacker/attack4_inhibit_safety.py", "high",
     ["T0836"], ["--hold", "10"], 12),
    # F1: Alarm Suppression (T0878) — distinct from A2; the Alarm-Integrity monitor catches it
    ("attack5-alarm-suppression-HIGH", "attacker/attack5_alarm_suppression.py", "high",
     ["T0878"], ["--hold", "18"], 20),
]


def log(logpath, msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    with open(logpath, "a") as f:
        f.write(line + "\n")
    print(line, flush=True)


def read_mode(logdir):
    """C5: the dashboard writes the operating mode here. The auto-scenario runs
    ONLY in 'demo'; in 'manual'/'monitoring' it idles so the user (attack console)
    or nothing drives the plant."""
    try:
        with open(os.path.join(logdir, "mode.txt")) as f:
            return f.read().strip() or "demo"
    except OSError:
        return "demo"


def wait_for_demo(logdir, logpath):
    """Block while the mode is not 'demo'; log the transition once."""
    announced = False
    while read_mode(logdir) != "demo":
        if not announced:
            log(logpath, "IDLE auto-scenario paused (mode=%s)" % read_mode(logdir))
            announced = True
        time.sleep(1.0)


def route_source(host, port):
    """The local address the OS actually routes to host:port (the attack's real source)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host, port))
            return s.getsockname()[0]
    except OSError:
        return "unknown"


def restore(host, port, ews):
    """Engineering-workstation restore of tampered parameters; returns (before, after) level."""
    try:
        from pymodbus.client import ModbusTcpClient
    except Exception:  # pragma: no cover
        return None, None
    c = ModbusTcpClient(host, port=port, source_address=(ews, 0), timeout=1.0)
    before = after = None
    try:
        if not c.connect():
            return None, None
        before = c.read_holding_registers(address=0, count=1, device_id=1).registers[0] / 10.0
        c.write_registers(address=3, values=[300, 800], device_id=1)   # setpoints 30/80 %
        c.write_register(address=6, value=0, device_id=1)              # re-arm PLC trip
        end = time.time() + 25.0
        while time.time() < end:                                       # let it return to band
            after = c.read_holding_registers(address=0, count=1, device_id=1).registers[0] / 10.0
            if after < 60.0:                                      # mid-band
                break
            time.sleep(0.5)
    except Exception:  # noqa: BLE001
        pass
    finally:
        c.close()
    return before, after


def main():
    ap = argparse.ArgumentParser(description="Dashboard attack scenario driver.")
    ap.add_argument("--high-port", type=int, default=5020)
    ap.add_argument("--grand-port", type=int, default=5030)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--logdir", default=os.path.join(ROOT, "dashboard", "_run"))
    ap.add_argument("--ews", default="127.0.0.2",
                    help="engineering-workstation source address used for restores "
                         "(allow-listed in the IDS)")
    ap.add_argument("--once", action="store_true", help="one cycle then stop")
    ap.add_argument("--calm", type=float, default=7.0,
                    help="idle seconds between cycles (let the dam recover)")
    args = ap.parse_args()

    os.makedirs(args.logdir, exist_ok=True)
    logpath = os.path.join(args.logdir, "attack.log")
    open(logpath, "a").close()

    cycle = 0
    while True:
        wait_for_demo(args.logdir, logpath)   # C5: only auto-fire in demo mode
        cycle += 1
        for tgt, port in (("high", args.high_port), ("grand", args.grand_port)):
            b, a = restore(args.host, port, args.ews)
            log(logpath, "RESTORE target=%s by=%s level=%s->%s t=%.3f"
                % (tgt, args.ews, b, a, time.time()))
        log(logpath, "IDLE cycle %d starting — calm" % cycle)
        time.sleep(args.calm)
        for name, script, target, techs, extra, cap in STEPS:
            if read_mode(args.logdir) != "demo":   # mode switched mid-cycle: stop
                log(logpath, "IDLE auto-scenario interrupted (mode changed)")
                break
            port = args.grand_port if target == "grand" else args.high_port
            log(logpath, "FIRING %s target=%s techniques=%s src=%s t=%.3f"
                % (name, target, ",".join(techs), route_source(args.host, port), time.time()))
            cmd = [PY, script, args.host, "--port", str(port)] + extra
            rc = "?"
            try:
                rc = subprocess.run(cmd, cwd=ROOT, timeout=cap, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL).returncode
            except subprocess.TimeoutExpired:
                rc = "timeout"
            except Exception as e:  # noqa: BLE001
                log(logpath, "ERROR %s: %s" % (name, e))
            log(logpath, "DONE %s t=%.3f rc=%s" % (name, time.time(), rc))
            time.sleep(1.5)
            if not name.startswith("recon"):   # recon is read-only: nothing to restore
                b, a = restore(args.host, port, args.ews)
                log(logpath, "RESTORE target=%s by=%s level=%s->%s t=%.3f"
                    % (target, args.ews, b, a, time.time()))
            time.sleep(1.5)
        if args.once:
            log(logpath, "IDLE scenario complete (--once)")
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
