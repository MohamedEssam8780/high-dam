#!/usr/bin/env python3
"""
BLUE TEAM — Physics Detector (HIGH DAM defense #2).

Catches Attack 2 (Manipulation of View, T0832), which the Modbus write IDS
cannot: the IDS sees the writes but not that the HMI is being lied to.

Idea: don't trust the reported level. Independently predict how the reservoir
MUST be behaving from the actuator state (pump + gate) using the known plant
model, and compare that to what the HMI is being told. If the reported level
diverges from the physics-predicted change beyond a threshold, something is
forging the view (or a sensor has failed) — raise an alert.

Method (NumPy):
  * Poll the PLC over Modbus every --poll seconds: read reported level (reg 5),
    pump (reg 1), gate (reg 2).
  * Each poll, compute the instantaneous expected rate of change (%/s) from the
    plant model and the sampled pump/gate.
  * Over a sliding --window, integrate that rate (np.trapz) to get the change
    physics predicts, and compare to the change the REPORTED level actually
    made. |predicted_change - reported_change| over threshold -> ALERT.

Detection uses only pump/gate + reported (no trusted true-level feed), so it
stands on its own. reg 0 (true level) is read ONLY to annotate alerts for the
human — it never factors into the decision. All data is live Modbus traffic;
nothing is hardcoded.

Runs on the HIGH DAM host (Python 3.12 + NumPy + pymodbus). Example:
    venv/bin/python defense/physics_detector.py --host 127.0.0.1 --port 5020
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time

import numpy as np
from pymodbus.client import ModbusTcpClient

# Import the KNOWN plant model (a defender legitimately has the plant params).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from high_dam import (BASE_INFLOW, PUMP_RATE, GATE_RATE,  # noqa: E402
                      R_LEVEL, R_PUMP, R_GATE, R_LEVEL_HMI)


def expected_rate_per_s(pump, gate, dt_sim):
    """Expected %/second rate of level change for the given actuator state."""
    per_tick = BASE_INFLOW + (PUMP_RATE if pump else 0.0) - GATE_RATE * (gate / 100.0)
    return per_tick / dt_sim


def main():
    ap = argparse.ArgumentParser(description="Physics Detector (HIGH DAM).")
    ap.add_argument("--host", default="127.0.0.1", help="PLC IP")
    ap.add_argument("--port", type=int, default=5020, help="Modbus/TCP port")
    ap.add_argument("--unit", type=int, default=1, help="Modbus unit id")
    ap.add_argument("--dt", type=float, default=0.1,
                    help="PLC simulation tick seconds (plant rates are per-tick)")
    ap.add_argument("--poll", type=float, default=0.3, help="seconds between polls")
    ap.add_argument("--window", type=float, default=3.0,
                    help="sliding window seconds for the physics comparison")
    ap.add_argument("--threshold", type=float, default=10.0,
                    help="alert when |predicted-reported| change exceeds this %%")
    ap.add_argument("--log", default=None, help="append alerts to this file")
    args = ap.parse_args()

    client = ModbusTcpClient(args.host, port=args.port, timeout=3.0)
    if not client.connect():
        print("[PD] could not connect to %s:%d" % (args.host, args.port),
              file=sys.stderr)
        return 1

    hist = collections.deque()  # (t, reported, rate_per_s)
    alerts = 0
    polls = 0

    print("=" * 62)
    print(" HIGH DAM — Physics Detector (independent, NumPy)")
    print(" host %s:%d | poll %.2fs | window %.1fs | threshold %.1f%%"
          % (args.host, args.port, args.poll, args.window, args.threshold))
    print(" predicting level from pump/gate; comparing to reported (reg 5)")
    print(" waiting for traffic... (Ctrl+C to stop)")
    print("=" * 62)
    sys.stdout.flush()

    try:
        while True:
            t = time.time()
            rr = client.read_holding_registers(address=0, count=6, device_id=args.unit)
            if rr.isError():
                time.sleep(args.poll)
                continue
            regs = rr.registers
            reported = regs[R_LEVEL_HMI] / 10.0
            true_level = regs[R_LEVEL] / 10.0  # annotation only
            pump = regs[R_PUMP]
            gate = regs[R_GATE]
            polls += 1

            hist.append((t, reported, expected_rate_per_s(pump, gate, args.dt)))
            while hist and (t - hist[0][0]) > args.window:
                hist.popleft()

            if len(hist) >= 3 and (hist[-1][0] - hist[0][0]) >= 0.6 * args.window:
                ts = np.array([h[0] for h in hist])
                reps = np.array([h[1] for h in hist])
                rates = np.array([h[2] for h in hist])
                predicted_change = float(np.trapezoid(rates, ts))  # %
                reported_change = float(reps[-1] - reps[0])     # %
                divergence = predicted_change - reported_change

                if abs(divergence) > args.threshold:
                    alerts += 1
                    direction = ("level is RISING but HMI is flat/falsified"
                                 if divergence > 0 else
                                 "level is FALLING but HMI is flat/falsified")
                    line = ("[%s] ALERT #%d  PHYSICS MISMATCH  physics predicts "
                            "%+.1f%% over %.1fs, HMI shows %+.1f%% (gap %.1f%%). "
                            "%s  reported=%.1f%% [true=%.1f%%]  [T0832]"
                            % (time.strftime("%H:%M:%S"), alerts, predicted_change,
                               args.window, reported_change, abs(divergence),
                               direction, reported, true_level))
                    print(line, flush=True)
                    if args.log:
                        with open(args.log, "a") as f:
                            f.write(line + "\n")

            time.sleep(args.poll)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
        print("\n" + "-" * 62)
        print("[PD] stopped. polls=%d  ALERTS=%d" % (polls, alerts), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
