#!/usr/bin/env python3
"""
BLUE TEAM — Alarm-Integrity monitor (HIGH DAM defense #4, for Attack 5).

Catches Attack 5 (Alarm Suppression, T0878), which neither the write-IDS nor the
Physics Detector is designed for: the IDS sees reg-16 writes only as generic
write activity, and the Physics Detector watches the level/view, not the alarm.

Idea: an alarm must be TRUE whenever its condition is true. This monitor reads,
over Modbus, the TRUE level (reg 0) and the high-high DANGER ALARM (reg 16) as
TWO separate single-register reads (so it never touches the honeytoken tail
regs 14-15), and alerts when a danger condition is live (true >= DANGER) while
the alarm is cleared (reg 16 == 0) — i.e. the alarm has been suppressed. A short
debounce avoids a one-sample race at the danger boundary.

Reads only; no raw sockets, so no sudo (a Modbus client like the SIS / PD).

    venv/bin/python defense/alarm_monitor.py --host 127.0.0.1 --port 5020 --log alarm.log
"""

from __future__ import annotations

import argparse
import os
import sys
import time

from pymodbus.client import ModbusTcpClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from high_dam import R_LEVEL, R_DANGER_ALARM, DANGER_LEVEL  # noqa: E402


class AlarmMonitor:
    """Pure, testable logic. Under the PLC high-high trip the level oscillates
    in and out of DANGER, so the alarm should PULSE while the plant is in a
    danger episode. Over a sliding window, if the level reached DANGER in at
    least `persist` samples but the alarm never annunciated (stayed 0) in ANY of
    them, the alarm is being suppressed -> T0878. The +0.1 margin avoids the
    reg-rounding tie at exactly DANGER (a 90.0 reading of a true 89.96)."""

    def __init__(self, danger=DANGER_LEVEL, persist=2, window=20):
        self.danger = danger + 0.1
        self.persist = persist
        self.window = window
        self.hist = []          # recent (true_level, alarm_bit)
        self.fired = False
        self.alerts = 0

    def update(self, true_level, alarm_bit):
        self.hist.append((true_level, alarm_bit))
        if len(self.hist) > self.window:
            self.hist.pop(0)
        danger = [a for lvl, a in self.hist if lvl >= self.danger]
        if any(a == 1 for a in danger):
            self.fired = False          # alarm is annunciating -> re-arm
            return None
        if not danger:
            self.fired = False          # danger has passed -> re-arm
            return None
        if not self.fired and len(danger) >= self.persist:
            self.fired = True
            self.alerts += 1
            peak = max(lvl for lvl, _ in self.hist)
            return {"technique": "T0878",
                    "text": ("DANGER ALARM SUPPRESSED  level reached %.1f%% (>= %.0f%%) "
                             "in %d of the last %d samples but the danger alarm (reg 16) "
                             "never annunciated — the high-high alarm is held dark  [T0878]"
                             % (peak, DANGER_LEVEL, len(danger), len(self.hist)))}
        return None


def main():
    ap = argparse.ArgumentParser(description="Alarm-Integrity monitor (HIGH DAM).")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5020)
    ap.add_argument("--unit", type=int, default=1)
    ap.add_argument("--poll", type=float, default=0.3)
    ap.add_argument("--persist", type=int, default=2)
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    client = ModbusTcpClient(args.host, port=args.port, timeout=3.0)
    if not client.connect():
        print("[AM] could not connect to %s:%d" % (args.host, args.port), file=sys.stderr)
        return 1

    mon = AlarmMonitor(persist=args.persist)
    print("=" * 62)
    print(" HIGH DAM — Alarm-Integrity monitor (reg 0 vs reg 16)")
    print(" host %s:%d | poll %.2fs | danger >= %.0f%%" % (args.host, args.port, args.poll, DANGER_LEVEL))
    print(" alerts T0878 when a danger condition is live but its alarm is dark")
    print(" waiting for traffic... (Ctrl+C to stop)")
    print("=" * 62)
    sys.stdout.flush()

    polls = 0
    try:
        while True:
            try:
                # TWO single-register reads — never a 0..16 span (would hit HT-3 14-15)
                rr0 = client.read_holding_registers(address=R_LEVEL, count=1, device_id=args.unit)
                rr16 = client.read_holding_registers(address=R_DANGER_ALARM, count=1, device_id=args.unit)
                if rr0.isError() or rr16.isError():
                    time.sleep(args.poll); continue
                true_level = rr0.registers[0] / 10.0
                alarm = rr16.registers[0]
            except Exception:  # noqa: BLE001
                time.sleep(args.poll); continue
            polls += 1
            a = mon.update(true_level, alarm)
            if a:
                line = "[%s] ALERT #%d  %s" % (time.strftime("%H:%M:%S"), mon.alerts, a["text"])
                print(line, flush=True)
                if args.log:
                    with open(args.log, "a") as f:
                        f.write(line + "\n")
            time.sleep(args.poll)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
        print("\n[AM] stopped. polls=%d  ALERTS=%d" % (polls, mon.alerts), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
