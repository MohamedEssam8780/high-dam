"""F1 — Attack 5 (Alarm Suppression, T0878) + the Alarm-Integrity monitor.

The engine raises the danger alarm (reg 16) when the TRUE level reaches DANGER.
A5 holds reg 16 = 0 while the level is in danger. The Alarm-Integrity monitor
(reg 0 vs reg 16) detects that suppressed alarm; a truthful alarm must not alert.
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import high_dam as hd  # noqa: E402
from defense.alarm_monitor import AlarmMonitor  # noqa: E402


def test_engine_raises_danger_alarm():
    """Reg 16 follows the true level: 0 below DANGER, 1 at/above it."""
    async def go():
        dam = hd.Dam(name="AL", port=0, start_level=70.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        samples = []
        for k in range(400):
            # force fill so the level climbs to danger (PLC trip caps it there)
            await dam._write_regs(hd.R_PUMP, [1, 0])
            await dam.tick(k * 0.1, show_hmi=False)
            lvl = (await dam._read_regs(hd.R_LEVEL, 1))[0] / 10.0
            alarm = (await dam._read_regs(hd.R_DANGER_ALARM, 1))[0]
            samples.append((lvl, alarm))
        await dam.stop()
        return samples
    samples = asyncio.run(go())
    # clearly-below-danger samples never annunciate; clearly-in-danger ones do
    assert any(lvl <= 85 for lvl, _ in samples)
    assert all(a == 0 for lvl, a in samples if lvl <= 89.0), "alarm set below danger"
    assert any(a == 1 for lvl, a in samples if lvl >= 90.5), "alarm never annunciated in danger"


def test_monitor_ignores_truthful_alarm():
    m = AlarmMonitor(persist=3)
    for _ in range(10):
        assert m.update(95.0, 1) is None    # in danger but alarm correctly raised
    for _ in range(10):
        assert m.update(50.0, 0) is None    # safe and alarm clear


def test_monitor_detects_suppressed_alarm():
    m = AlarmMonitor(persist=3)
    assert m.update(95.0, 0) is None         # 1st suppressed sample: debounce
    assert m.update(95.0, 0) is None         # 2nd
    a = m.update(95.0, 0)                     # 3rd -> alert
    assert a and a["technique"] == "T0878", a
    # one truthful sample re-arms; it should not immediately re-alert
    assert m.update(50.0, 0) is None
    assert m.update(95.0, 0) is None


def test_a5_engine_integration_monitor_catches_it():
    """Emulate A5 in-process (force fill + hold reg 16 = 0) and feed the monitor."""
    async def go():
        dam = hd.Dam(name="A5", port=0, start_level=78.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        mon = AlarmMonitor(persist=3)
        fired = False
        for k in range(300):
            await dam._write_regs(hd.R_PUMP, [1, 0])              # drive toward danger
            await dam.tick(k * 0.1, show_hmi=False)
            await dam._write_regs(hd.R_DANGER_ALARM, [0])         # A5 suppresses (post-scan)
            lvl = (await dam._read_regs(hd.R_LEVEL, 1))[0] / 10.0
            alarm = (await dam._read_regs(hd.R_DANGER_ALARM, 1))[0]
            if mon.update(lvl, alarm):
                fired = True
        await dam.stop()
        return fired
    assert asyncio.run(go()), "Alarm-Integrity monitor failed to catch the suppressed alarm"


if __name__ == "__main__":
    test_engine_raises_danger_alarm()
    test_monitor_ignores_truthful_alarm()
    test_monitor_detects_suppressed_alarm()
    test_a5_engine_integration_monitor_catches_it()
    print("F1 alarm tests: all passed")
