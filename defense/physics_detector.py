#!/usr/bin/env python3
"""
BLUE TEAM — Physics Detector (HIGH DAM defense #2).

Catches Attack 2/3 (Manipulation of View, T0832), which the Modbus write IDS
cannot: the IDS sees the writes but not that the HMI is being lied to.

Idea: don't trust the reported level. Independently predict how the reservoir
MUST be behaving from the actuator state and the known plant model, and compare
to what the HMI is being told. If the reported level diverges from the
physics-predicted change beyond a threshold, something is forging the view (or a
sensor has failed) — raise an alert.

B2 hardening — SEPARATE THE SIGNAL CLASSES so the attacker can't feed the model
the same values it falsifies. The detector keeps four distinct views of the
plant and cross-checks them:

  * commanded state   — reg 1 pump, reg 2 gate COMMAND (what the PLC/attacker ask)
  * actuator feedback — reg 8 gate POSITION feedback, reg 9 limit switches
  * process state     — reg 7 river inflow, reg 13 total outflow (measured field)
  * HMI telemetry     — reg 5 reported level (what the operator is shown)

Three divergence checks:
  1. VIEW LIE (primary, unchanged math): integrate the expected rate from the
     COMMANDED actuators over a sliding window and compare to the change the
     REPORTED (reg 5) level actually made. Gap > threshold -> T0832.
  2. COMMAND vs EXECUTION: the gate COMMAND (reg 2) disagrees with the gate
     POSITION feedback (reg 8) beyond a tolerance -> the actuator is not doing
     what it is told, or a command register has been spoofed away from the field
     reality -> T0831.
  3. COMMAND vs PROCESS: the outflow the commanded gate SHOULD produce exceeds
     the measured total outflow (reg 13) beyond a tolerance -> a commanded
     release is not reaching the process -> T0831. (One-directional: EXTRA
     outflow, e.g. the emergency relief, is expected and never alerts.)

Honesty note: in this simulation the field feedback (reg 8) mirrors the command
and the four bundled attacks keep command/feedback/process self-consistent, so
checks 2–3 do not fire on the current suite — they are added ROBUSTNESS against a
more capable actuator/process-spoofing adversary (and against sensor faults), and
are exercised directly in tests/test_physics_detector.py. Check 1 is the one the
live metrics measure, and its math and thresholds are unchanged from MVP 4.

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
from high_dam import (BASE_INFLOW, PUMP_RATE, GATE_RATE, FLOW_SCALE,  # noqa: E402
                      R_LEVEL, R_PUMP, R_GATE, R_LEVEL_HMI,
                      R_GATE_POS_FB, R_TOTAL_OUTFLOW)


def expected_rate_per_s(pump, gate, dt_sim):
    """Expected %/second rate of level change for the given actuator state."""
    per_tick = BASE_INFLOW + (PUMP_RATE if pump else 0.0) - GATE_RATE * (gate / 100.0)
    return per_tick / dt_sim


class PhysicsDetector:
    """Stateful, testable physics detector. Feed it (t, regs) each poll; it
    returns a list of alert dicts (possibly empty). No I/O of its own."""

    def __init__(self, dt=0.1, window=3.0, threshold=10.0,
                 fb_tol=5.0, flow_tol_m3s=15.0, persist_s=3.0):
        self.dt = dt
        self.window = window
        self.threshold = threshold
        self.fb_tol = fb_tol              # % gate command-vs-feedback tolerance
        self.flow_tol_m3s = flow_tol_m3s  # m^3/s command-vs-process tolerance
        # checks 2–3 are DEBOUNCED: the divergence must hold continuously for
        # persist_s before alerting, so a one-tick feedback lag during a normal
        # gate transition (command jumps, position catches up next tick) never
        # fires — only a genuinely stuck actuator / sustained shortfall does.
        self.persist_s = persist_s
        self.hist = collections.deque()   # (t, reported, rate_from_command)
        self.alerts = 0
        self._exec_since = None           # first t the exec gap was seen (or None)
        self._exec_fired = False          # already alerted for the current episode
        self._proc_since = None
        self._proc_fired = False

    @staticmethod
    def split(regs):
        """Separate a holding-register image into the four signal classes.
        Tolerant of a short list (field regs absent -> those views are None)."""
        def g(i):
            return regs[i] if len(regs) > i else None
        return {
            # commanded
            "pump": g(R_PUMP), "gate_cmd": g(R_GATE),
            # feedback
            "gate_fb": g(R_GATE_POS_FB),
            # process
            "outflow": (g(R_TOTAL_OUTFLOW) / 10.0) if g(R_TOTAL_OUTFLOW) is not None else None,
            # hmi + annotation
            "reported": g(R_LEVEL_HMI) / 10.0 if g(R_LEVEL_HMI) is not None else None,
            "true": g(R_LEVEL) / 10.0 if g(R_LEVEL) is not None else None,
        }

    def _m3s(self, pct_per_tick):
        return (pct_per_tick / self.dt) * FLOW_SCALE

    def update(self, t, regs):
        s = self.split(regs)
        out = []

        # --- check 1: VIEW LIE (commanded prediction vs reported HMI) ----------
        rate = expected_rate_per_s(s["pump"], s["gate_cmd"], self.dt)
        self.hist.append((t, s["reported"], rate))
        while self.hist and (t - self.hist[0][0]) > self.window:
            self.hist.popleft()
        if len(self.hist) >= 3 and (self.hist[-1][0] - self.hist[0][0]) >= 0.6 * self.window:
            ts = np.array([h[0] for h in self.hist])
            reps = np.array([h[1] for h in self.hist])
            rates = np.array([h[2] for h in self.hist])
            predicted_change = float(np.trapezoid(rates, ts))
            reported_change = float(reps[-1] - reps[0])
            divergence = predicted_change - reported_change
            if abs(divergence) > self.threshold:
                self.alerts += 1
                direction = ("level is RISING but HMI is flat/falsified"
                             if divergence > 0 else
                             "level is FALLING but HMI is flat/falsified")
                out.append({
                    "kind": "view-lie", "technique": "T0832",
                    "text": ("PHYSICS MISMATCH  physics predicts %+.1f%% over %.1fs, "
                             "HMI shows %+.1f%% (gap %.1f%%). %s  reported=%.1f%%%s  [T0832]"
                             % (predicted_change, self.window, reported_change,
                                abs(divergence), direction, s["reported"],
                                "" if s["true"] is None else " [true=%.1f%%]" % s["true"])),
                })

        # --- check 2: COMMAND vs EXECUTION (gate cmd vs position feedback) -----
        if s["gate_cmd"] is not None and s["gate_fb"] is not None:
            gap = abs(s["gate_cmd"] - s["gate_fb"])
            held = self._debounce("_exec", gap > self.fb_tol, t)
            if held:
                self.alerts += 1
                out.append({
                    "kind": "command-vs-execution", "technique": "T0831",
                    "text": ("CONTROL INTEGRITY  gate COMMAND %d%% vs POSITION feedback "
                             "%d%% (gap %d%%) sustained >= %.1fs: actuator not following "
                             "command / command spoofed vs field  [T0831]"
                             % (s["gate_cmd"], s["gate_fb"], int(gap), self.persist_s)),
                })

        # --- check 3: COMMAND vs PROCESS (expected vs measured outflow) --------
        if s["gate_cmd"] is not None and s["outflow"] is not None:
            expected_out = self._m3s((s["gate_cmd"] / 100.0) * GATE_RATE)
            shortfall = expected_out - s["outflow"]   # one-directional: missing release
            held = self._debounce("_proc", shortfall > self.flow_tol_m3s, t)
            if held:
                self.alerts += 1
                out.append({
                    "kind": "command-vs-process", "technique": "T0831",
                    "text": ("PROCESS DIVERGENCE  commanded gate %d%% should pass "
                             "%.0f m3/s but measured outflow is %.0f m3/s "
                             "(shortfall %.0f) sustained >= %.1fs: commanded release "
                             "not reaching the process  [T0831]"
                             % (s["gate_cmd"], expected_out, s["outflow"], shortfall,
                                self.persist_s)),
                })
        return out

    def _debounce(self, name, condition, t):
        """True exactly once when `condition` has held continuously for persist_s.
        Resets when the condition clears; re-arms for the next episode."""
        since = getattr(self, name + "_since")
        fired = getattr(self, name + "_fired")
        if not condition:
            setattr(self, name + "_since", None)
            setattr(self, name + "_fired", False)
            return False
        if since is None:
            setattr(self, name + "_since", t)
            return False
        if not fired and (t - since) >= self.persist_s:
            setattr(self, name + "_fired", True)
            return True
        return False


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

    det = PhysicsDetector(dt=args.dt, window=args.window, threshold=args.threshold)
    polls = 0

    print("=" * 62)
    print(" HIGH DAM — Physics Detector (independent, NumPy)")
    print(" host %s:%d | poll %.2fs | window %.1fs | threshold %.1f%%"
          % (args.host, args.port, args.poll, args.window, args.threshold))
    print(" separating commanded / feedback / process / HMI signals (B2)")
    print(" waiting for traffic... (Ctrl+C to stop)")
    print("=" * 62)
    sys.stdout.flush()

    try:
        while True:
            t = time.time()
            rr = client.read_holding_registers(address=0, count=14, device_id=args.unit)
            if rr.isError():
                time.sleep(args.poll)
                continue
            polls += 1
            for a in det.update(t, rr.registers):
                line = "[%s] ALERT #%d  %s" % (time.strftime("%H:%M:%S"),
                                               det.alerts, a["text"])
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
        print("[PD] stopped. polls=%d  ALERTS=%d" % (polls, det.alerts), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
