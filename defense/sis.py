#!/usr/bin/env python3
"""
BLUE TEAM — independent Safety Interlock System / SIS (HIGH DAM defense #3).

This is the last line of defence and the only one that PREVENTS (not just
detects) an overflow. It is deliberately simple, independent, and isolated:

  * It reads the TRUE absolute level from its OWN sensor path — the loopback
    safety channel (127.0.0.1:<safety-port>), register S_LEVEL. It never looks
    at the operator/HMI register (reg 5) that Attack 2/3 falsify, and it never
    trusts the PLC.
  * It trips on an ABSOLUTE threshold (DANGER_LEVEL). Rate tricks and slow
    drift (which blind the rate-based Physics Detector, MVP 5) cannot hide an
    absolute level — a slow creep still crosses the line, just later.
  * On trip it raises S_TRIP, which engages the independent emergency relief
    (spillway) in the plant, forcing the level down regardless of what the PLC
    or the attacker command on pump/gate.
  * It is isolated from the control network: the attacker on the PLC's Modbus
    port has no route to this loopback channel and no register that inhibits it.
    Attack 4 (T0836 Modify Parameter) can switch off the PLC's own trip (reg 6) but cannot reach
    this SIS.

Latching with hysteresis: trips at DANGER_LEVEL, resets below --reset.

Runs on the HIGH DAM host (Python 3.12 + pymodbus). Example:
    venv/bin/python defense/sis.py --port 5021
"""

from __future__ import annotations

import argparse
import os
import sys
import time

from pymodbus.client import ModbusTcpClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from high_dam import S_LEVEL, S_TRIP, DANGER_LEVEL  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Independent Safety Interlock (SIS).")
    ap.add_argument("--host", default="127.0.0.1", help="safety-channel host")
    ap.add_argument("--port", type=int, default=5021, help="safety-channel port")
    ap.add_argument("--unit", type=int, default=1, help="Modbus unit id")
    ap.add_argument("--trip", type=float, default=DANGER_LEVEL,
                    help="absolute level %% at/above which the SIS trips")
    ap.add_argument("--reset", type=float, default=80.0,
                    help="level %% below which the SIS resets (hysteresis)")
    ap.add_argument("--poll", type=float, default=0.05,
                    help="seconds between safety polls (fast = responsive)")
    args = ap.parse_args()

    client = ModbusTcpClient(args.host, port=args.port, timeout=3.0)
    if not client.connect():
        print("[SIS] cannot reach safety channel %s:%d (is the dam running with "
              "--safety-port?)" % (args.host, args.port), file=sys.stderr)
        return 1

    print("=" * 62)
    print(" HIGH DAM — independent Safety Interlock System (SIS)")
    print(" safety channel %s:%d (loopback/isolated) | trip>=%.0f%% reset<%.0f%%"
          % (args.host, args.port, args.trip, args.reset))
    print(" reads TRUE level on its own path; absolute trip; un-inhibitable")
    print(" armed. (Ctrl+C to stop)")
    print("=" * 62)
    sys.stdout.flush()

    tripped = False
    trips = 0
    try:
        while True:
            rr = client.read_holding_registers(address=0, count=2,
                                                device_id=args.unit)
            if rr.isError():
                time.sleep(args.poll)
                continue
            level = rr.registers[S_LEVEL] / 10.0

            if not tripped and level >= args.trip:
                tripped = True
                trips += 1
                print("[%s] *** SIS TRIP #%d *** true level %.1f%% >= %.0f%% — "
                      "engaging emergency relief (independent of PLC/attacker)"
                      % (time.strftime("%H:%M:%S"), trips, level, args.trip),
                      flush=True)
            elif tripped and level < args.reset:
                tripped = False
                print("[%s] SIS reset — level %.1f%% < %.0f%%, relief released"
                      % (time.strftime("%H:%M:%S"), level, args.reset), flush=True)

            client.write_register(address=S_TRIP, value=1 if tripped else 0,
                                  device_id=args.unit)
            time.sleep(args.poll)
    except KeyboardInterrupt:
        pass
    finally:
        # fail-safe: leave the relief engaged on the way out if still in danger
        client.close()
        print("\n[SIS] stopped. total trips=%d" % trips, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
