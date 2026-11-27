"""B1 — independent SIS: fail-safe behaviour and failure-mode tests.

Covers (a) hysteresis trip/reset on the pure decision logic, (b) FAIL-SAFE on a
lost safety measurement (trip, never hold last-good), and (c) an engine
integration: when the BPCS/PLC safety has failed (reg-6 inhibited) and the PLC
controller is hung filling, the independent SIS still decides and drives the
plant to a safe state (no spill) — whereas without it the reservoir spills.
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from defense.sis import SISLogic  # noqa: E402
import high_dam  # noqa: E402
from high_dam import (Dam, S_LEVEL, S_TRIP, R_SAFETY_INHIBIT,  # noqa: E402
                      SPILL_LEVEL, DANGER_LEVEL)


def test_sislogic_trip_and_reset():
    s = SISLogic(trip=90.0, reset=80.0, now=0.0)
    assert s.decide(85.0, 0.1) == (False, None)
    tripped, ev = s.decide(90.1, 0.2)
    assert tripped and "TRIP" in ev
    assert s.decide(88.0, 0.3)[0] is True        # latched above reset
    tripped, ev = s.decide(79.9, 0.4)
    assert tripped is False and "reset" in ev


def test_sislogic_failsafe_on_lost_measurement():
    """A lost measurement past the stale window must TRIP (assume danger),
    not hold the last good 'safe' value."""
    s = SISLogic(trip=90.0, reset=80.0, stale_timeout=1.0, now=0.0)
    assert s.decide(50.0, 0.0) == (False, None)   # healthy and safe
    assert s.decide(None, 0.5) == (False, None)   # brief gap: hold, within window
    tripped, ev = s.decide(None, 1.1)             # gap exceeds stale window
    assert tripped is True and "FAIL-SAFE" in ev
    # It stays tripped while blind, and only clears on a real safe reading.
    assert s.decide(None, 2.0)[0] is True
    assert s.decide(85.0, 2.5)[0] is True         # restored but above reset: hold
    assert s.decide(70.0, 3.0)[0] is False        # restored and safe: clear


def test_sislogic_never_reports_safe_on_dead_sensor():
    s = SISLogic(trip=90.0, reset=80.0, stale_timeout=0.5, now=0.0)
    s.decide(95.0, 0.0)                            # trips on real danger
    assert s.tripped
    # sensor dies while in danger: must NOT reset just because reads vanish
    assert s.decide(None, 1.0)[0] is True
    assert s.decide(None, 5.0)[0] is True


def _run_engine_bpcs_failed(with_sis):
    """Engine run: BPCS safety inhibited + PLC hung filling. Returns peak level."""
    async def go():
        dam = Dam(name="TEST", port=0, start_level=55.0, safety_port=5555, dt=0.1)
        await dam.start(listen=False)
        # Hang the PLC controller: it keeps filling (pump on, gate shut) forever.
        dam.plc.decide = lambda level, lo, hi: (1, 0)
        # BPCS/PLC software safety has FAILED — model it as inhibited (reg 6 = 1).
        await dam._write_regs(R_SAFETY_INHIBIT, [1])
        sis = SISLogic(trip=DANGER_LEVEL, reset=80.0, now=0.0)
        for k in range(200):
            if with_sis:
                lvl = (await dam._safety_read(S_LEVEL, 1))[0] / 10.0
                tripped, _ = sis.decide(lvl, k * 0.1)
                await dam._safety_write(S_TRIP, [1 if tripped else 0])
            await dam._write_regs(R_SAFETY_INHIBIT, [1])   # attacker keeps it off
            await dam.tick(k * 0.1, show_hmi=False)
        await dam.stop()
        return dam.peak, sis.trips
    return asyncio.run(go())


def test_engine_sis_holds_safe_state_when_bpcs_failed():
    peak_with, trips = _run_engine_bpcs_failed(with_sis=True)
    assert trips >= 1, "SIS never tripped"
    assert peak_with < SPILL_LEVEL, "SIS failed to prevent spill (peak %.1f)" % peak_with
    # Control: identical run WITHOUT the independent SIS spills.
    peak_without, _ = _run_engine_bpcs_failed(with_sis=False)
    assert peak_without >= SPILL_LEVEL, "control case should spill (peak %.1f)" % peak_without


if __name__ == "__main__":
    test_sislogic_trip_and_reset()
    test_sislogic_failsafe_on_lost_measurement()
    test_sislogic_never_reports_safe_on_dead_sensor()
    test_engine_sis_holds_safe_state_when_bpcs_failed()
    print("B1 SIS tests: all passed")
