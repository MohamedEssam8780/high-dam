#!/usr/bin/env python3
"""
B4 — REAL false-positive test for the Modbus write IDS.

The MVP 8 normal-operation cell measured 0 % false positives, but against an
EMPTY allow-list with no network writes at all (normal control is local to the
dam). That is a weak FP test. This harness instead generates genuine,
authorised writes from an ALLOW-LISTED engineering/operator source over the real
Modbus/TCP path, runs the real Scapy IDS (sudo) against them, and measures how
many of those legitimate writes the IDS falsely alerts on — alongside a rogue
source doing the same writes, which it must catch.

Legit engineering/operator writes (from --ews, allow-listed):
  * authorised setpoint change (FC16 regs 3/4)
  * maintenance op (pump off, re-arm safety trip)
  * normal command (gate position)
Rogue writes (from the default source, NOT allow-listed): the same ops.

Outputs data/mvp11_fp.json (committed, real). Run under sudo (raw sniff):
    sudo venv/bin/python metrics/fp_test.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
sys.path.insert(0, ROOT)
from pymodbus.client import ModbusTcpClient  # noqa: E402

SRC_RE = re.compile(r"src=(\d+\.\d+\.\d+\.\d+)")


def _wait_port(port, timeout=12.0):
    import socket
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def legit_writes(host, port, source_ip):
    """Authorised engineering/operator writes. Returns the count of write ADUs."""
    c = ModbusTcpClient(host, port=port, source_address=(source_ip, 0), timeout=2.0)
    n = 0
    if not c.connect():
        return 0
    try:
        c.write_registers(address=3, values=[250, 850], device_id=1); n += 1  # setpoints 25/85
        time.sleep(0.2)
        c.write_register(address=1, value=0, device_id=1); n += 1             # pump off
        time.sleep(0.2)
        c.write_register(address=6, value=0, device_id=1); n += 1             # re-arm trip
        time.sleep(0.2)
        c.write_register(address=2, value=50, device_id=1); n += 1            # gate 50 %
        time.sleep(0.2)
        c.write_register(address=2, value=0, device_id=1); n += 1             # gate shut
        time.sleep(0.2)
    finally:
        c.close()
    return n


def main():
    ap = argparse.ArgumentParser(description="B4 real IDS false-positive test.")
    ap.add_argument("--port", type=int, default=5061)
    ap.add_argument("--safety-port", type=int, default=5062)
    ap.add_argument("--ews", default="127.0.0.2", help="allow-listed eng. workstation")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "mvp11_fp.json"))
    args = ap.parse_args()

    sb = os.path.join(ROOT, "data", "_logs", "fp")
    os.makedirs(sb, exist_ok=True)
    ids_log = os.path.join(sb, "ids.log")
    open(ids_log, "w").close()
    procs = []

    dam = subprocess.Popen([PY, "high_dam.py", "--port", str(args.port),
                            "--safety-port", str(args.safety_port), "--name", "FP-TEST"],
                           cwd=ROOT, stdout=open(os.path.join(sb, "dam.log"), "w"),
                           stderr=subprocess.STDOUT)
    procs.append(dam)
    if not _wait_port(args.port):
        print("dam did not come up", file=sys.stderr)
        return 1

    ids = subprocess.Popen(["sudo", "-n", PY, "defense/modbus_ids.py", "--iface", "lo",
                            "--port", str(args.port), "--log", ids_log,
                            "--allow", args.ews],
                           cwd=ROOT, stdout=open(os.path.join(sb, "ids_stdout.log"), "w"),
                           stderr=subprocess.STDOUT)
    procs.append(ids)
    time.sleep(2.5)  # let the sniffer attach

    # 1) LEGIT writes from the allow-listed engineering workstation.
    n_legit = legit_writes("127.0.0.1", args.port, args.ews)
    time.sleep(1.0)
    # 2) ROGUE writes (default source, not allow-listed) — same operations.
    n_rogue = legit_writes("127.0.0.1", args.port, "127.0.0.1")
    time.sleep(1.5)

    subprocess.call(["sudo", "-n", "pkill", "-f", "defense/modbus_ids.py"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    dam.terminate()
    time.sleep(0.5)
    for p in procs:
        if p.poll() is None:
            p.kill()

    # Parse real alerts; count by source IP (loopback double-counts, so the FP
    # verdict is "any alert attributed to the allow-listed source", which must be 0).
    fp_alerts = tp_alerts = 0
    with open(ids_log) as f:
        for line in f:
            if "ALERT" not in line:
                continue
            m = SRC_RE.search(line)
            if not m:
                continue
            if m.group(1) == args.ews:
                fp_alerts += 1
            else:
                tp_alerts += 1

    result = {
        "test": "real IDS false-positive (allow-listed legitimate writes)",
        "ews_source": args.ews,
        "legit_writes_sent": n_legit,
        "false_positive_alerts": fp_alerts,
        "fp_rate": (fp_alerts / n_legit) if n_legit else None,
        "rogue_writes_sent": n_rogue,
        "rogue_alerts_raw": tp_alerts,
        "rogue_detected": tp_alerts > 0,
        "note": ("Loopback sniffing double-counts and the IDS alerts per write, so "
                 "rogue_alerts_raw is not 1:1 with writes; the FP verdict is that "
                 "ZERO alerts were attributed to the allow-listed source."),
    }
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))
    print("-> %s" % os.path.relpath(args.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
