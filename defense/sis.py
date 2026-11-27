#!/usr/bin/env python3
"""
BLUE TEAM — independent Safety Interlock System / SIS (HIGH DAM defense #3).

This is the last line of defence and the only one that PREVENTS (not just
detects) an overflow. It is deliberately simple, and it is kept SEPARATE from
the basic process control system (BPCS/PLC):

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
  * The control-network attacker on the PLC's Modbus port has no route to this
    loopback channel and no register that inhibits it. Attack 4 (T0836 Modify
    Parameter) can switch off the PLC's own trip (reg 6) but cannot reach this
    SIS.

FAIL-SAFE: if the safety MEASUREMENT is lost (the safety channel cannot be read
for longer than --stale-timeout), the SIS treats the plant as DANGEROUS and
trips — it does NOT hold the last-good value. A safety function that keeps
reporting "safe" on a dead sensor is not a safety function.

HONESTY / scope. This is a LOGICAL and PROCESS separation inside a single-host
SOFTWARE SIMULATION: a separate Modbus context on an isolated loopback port, a
separate sensor path, a separate decision process. It demonstrates the IEC 61511
/ ISA 84 BPCS-vs-SIS independence *principle*. It is NOT physical separation and
NOT a certified safety instrumented system (no SIL rating, no hardware fault
tolerance, no proof-tested final elements). In a real plant the SIS would be a
separate certified logic solver with its own sensors, final elements and wiring.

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


class SISLogic:
    """Pure, testable SIS decision logic (no I/O).

    Feed it the measured true level (or None if the measurement is unavailable
    this cycle) and the current time; it returns the trip command and, when the
    state changes, a human-readable event string. Fail-safe: a measurement lost
    for longer than `stale_timeout` forces a trip (danger assumed), never a hold
    of the last good value.
    """

    def __init__(self, trip=DANGER_LEVEL, reset=80.0, stale_timeout=1.0,
                 now=None):
        self.trip_level = trip
        self.reset_level = reset
        self.stale_timeout = stale_timeout
        self.tripped = False
        self.trips = 0
        self.last_good_t = now if now is not None else time.time()
        self.failsafe = False   # tripped because the measurement was lost

    def decide(self, level, now):
        """Return (tripped, event_str_or_None) for this cycle."""
        event = None
        if level is None:
            # Measurement unavailable this cycle. If it has been gone longer than
            # the stale window, FAIL SAFE: assume danger and trip. Do not hold the
            # last-good value.
            if (now - self.last_good_t) >= self.stale_timeout:
                if not self.tripped or not self.failsafe:
                    self.tripped = True
                    self.failsafe = True
                    self.trips += 1
                    event = ("SIS FAIL-SAFE TRIP #%d — safety measurement LOST for "
                             ">= %.1fs; assuming DANGER and engaging relief"
                             % (self.trips, self.stale_timeout))
            return self.tripped, event

        # A fresh measurement arrived.
        self.last_good_t = now
        if self.failsafe:
            # Clear the fail-safe latch only once a real reading confirms safety.
            if level < self.reset_level:
                self.tripped = False
                self.failsafe = False
                event = ("SIS reset — measurement restored, level %.1f%% < %.0f%%, "
                         "relief released" % (level, self.reset_level))
            return self.tripped, event

        if not self.tripped and level >= self.trip_level:
            self.tripped = True
            self.trips += 1
            event = ("SIS TRIP #%d — true level %.1f%% >= %.0f%%, engaging "
                     "emergency relief (independent of PLC/attacker)"
                     % (self.trips, level, self.trip_level))
        elif self.tripped and level < self.reset_level:
            self.tripped = False
            event = ("SIS reset — level %.1f%% < %.0f%%, relief released"
                     % (level, self.reset_level))
        return self.tripped, event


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
    ap.add_argument("--stale-timeout", type=float, default=1.0,
                    help="fail-safe: trip if the measurement is lost this long (s)")
    ap.add_argument("--log", default=None, help="append trip/reset events to this file")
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
    print(" FAIL-SAFE: a lost measurement (>%.1fs) trips, never holds last-good"
          % args.stale_timeout)
    print(" (logical/process separation in a software sim — not a certified SIS)")
    print(" armed. (Ctrl+C to stop)")
    print("=" * 62)
    sys.stdout.flush()

    logic = SISLogic(trip=args.trip, reset=args.reset,
                     stale_timeout=args.stale_timeout)

    def emit(event):
        if not event:
            return
        line = "[%s] *** %s ***" % (time.strftime("%H:%M:%S"), event)
        print(line, flush=True)
        if args.log:
            with open(args.log, "a") as f:
                f.write(line + "\n")

    try:
        while True:
            now = time.time()
            level = None
            try:
                rr = client.read_holding_registers(address=0, count=2,
                                                    device_id=args.unit)
                if not rr.isError():
                    level = rr.registers[S_LEVEL] / 10.0
            except Exception:  # noqa: BLE001 — a lost measurement is handled below
                level = None

            tripped, event = logic.decide(level, now)
            emit(event)
            # Best-effort write of the trip command. If the channel is down this
            # fails silently; the plant's own PLC-safety still backstops locally.
            try:
                client.write_register(address=S_TRIP, value=1 if tripped else 0,
                                      device_id=args.unit)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(args.poll)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
        print("\n[SIS] stopped. total trips=%d" % logic.trips, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
