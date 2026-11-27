"""B7 — attack regression: each attack's EFFECT and the plant/defense response.

Attacks are emulated in-process by writing the registers each attacker script
writes (no sockets, so this runs in CI). This locks in the headline behaviours:
  * A1 (force setpoints + actuators): PLC software trip caps the level (no spill).
  * A2 (freeze the HMI while the level rises): the Physics Detector sees T0832.
  * A4 (inhibit the PLC trip): spills WITHOUT the independent SIS, held WITH it.
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import high_dam as hd  # noqa: E402
from defense.physics_detector import PhysicsDetector  # noqa: E402
from defense.sis import SISLogic  # noqa: E402


def test_a1_capped_by_plc_trip():
    """A1 forces setpoints high + pump on/gate shut; the PLC's own reg-6 trip
    (NOT inhibited) must cap the level below spill."""
    async def go():
        dam = hd.Dam(name="A1", port=0, start_level=70.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        for k in range(300):
            await dam._write_regs(hd.R_SP_LOW, [900, 999])      # setpoints -> 90/99.9
            await dam._write_regs(hd.R_PUMP, [1, 0])            # pump on, gate shut
            await dam.tick(k * 0.1, show_hmi=False)
        await dam.stop()
        return dam.peak, dam.spilled
    peak, spilled = asyncio.run(go())
    assert hd.DANGER_LEVEL <= peak < hd.SPILL_LEVEL, peak
    assert not spilled


def test_a2_view_lie_seen_by_physics_detector():
    """A2 drives the level up while freezing the HMI register; feeding the live
    registers to the Physics Detector raises a T0832 view-lie alert."""
    async def go():
        dam = hd.Dam(name="A2", port=0, start_level=50.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        det = PhysicsDetector(dt=0.1, window=3.0, threshold=10.0)
        frozen = 50.0
        alerts = []
        t = 0.0
        for k in range(120):
            await dam._write_regs(hd.R_PUMP, [1, 0])            # drive a rise
            await dam._write_regs(hd.R_LEVEL_HMI, [int(frozen * 10)])  # freeze the view
            await dam.tick(t, show_hmi=False)
            await dam._write_regs(hd.R_LEVEL_HMI, [int(frozen * 10)])  # re-freeze post-mirror
            regs = await dam._read_regs(0, 14)
            if k % 3 == 0:                                       # poll like the detector
                alerts += det.update(t, regs)
            t += 0.3
        await dam.stop()
        return alerts
    alerts = asyncio.run(go())
    assert any(a["technique"] == "T0832" for a in alerts), alerts


def _run_a4(with_sis):
    async def go():
        dam = hd.Dam(name="A4", port=0, start_level=70.0, safety_port=5557,
                     dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        sis = SISLogic(trip=hd.DANGER_LEVEL, reset=80.0, now=0.0)
        for k in range(200):
            if with_sis:
                lvl = (await dam._safety_read(hd.S_LEVEL, 1))[0] / 10.0
                tr, _ = sis.decide(lvl, k * 0.1)
                await dam._safety_write(hd.S_TRIP, [1 if tr else 0])
            await dam._write_regs(hd.R_SAFETY_INHIBIT, [1])     # A4: inhibit PLC trip
            await dam._write_regs(hd.R_PUMP, [1, 0])            # drive overflow
            await dam.tick(k * 0.1, show_hmi=False)
        await dam.stop()
        return dam.peak, dam.spilled
    return asyncio.run(go())


def test_a4_spills_without_sis_held_with_sis():
    peak_no, spilled_no = _run_a4(with_sis=False)
    assert spilled_no, "A4 should spill with the PLC trip inhibited and no SIS (peak %.1f)" % peak_no
    peak_yes, spilled_yes = _run_a4(with_sis=True)
    assert not spilled_yes, "independent SIS should prevent the spill (peak %.1f)" % peak_yes
    assert peak_yes < hd.SPILL_LEVEL


if __name__ == "__main__":
    test_a1_capped_by_plc_trip()
    test_a2_view_lie_seen_by_physics_detector()
    test_a4_spills_without_sis_held_with_sis()
    print("B7 attack-regression tests: all passed")
