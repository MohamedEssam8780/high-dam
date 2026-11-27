"""B7 — register map: the holding-register layout the whole lab depends on."""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import high_dam as hd  # noqa: E402


def test_register_constants():
    assert (hd.R_LEVEL, hd.R_PUMP, hd.R_GATE, hd.R_SP_LOW, hd.R_SP_HIGH,
            hd.R_LEVEL_HMI, hd.R_SAFETY_INHIBIT) == (0, 1, 2, 3, 4, 5, 6)
    assert (hd.R_RIVER_INFLOW, hd.R_GATE_POS_FB, hd.R_LIMIT_SW, hd.R_TURBINE_FLOW,
            hd.R_GENERATION, hd.R_RES_ELEV, hd.R_TOTAL_OUTFLOW) == (7, 8, 9, 10, 11, 12, 13)
    assert hd.R_DANGER_ALARM == 16
    assert hd.N_REGS == 17
    assert (hd.S_LEVEL, hd.S_TRIP) == (0, 1)


def test_published_image_is_sane():
    async def go():
        dam = hd.Dam(name="RM", port=0, start_level=55.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        for k in range(20):
            await dam.tick(k * 0.1, show_hmi=False)
        regs = await dam._read_regs(0, hd.N_REGS)
        await dam.stop()
        return regs
    r = asyncio.run(go())
    true_pct = r[hd.R_LEVEL] / 10.0
    assert 0.0 <= true_pct <= 100.0
    # HMI mirrors the true sensor in normal operation (reg 5 == reg 0)
    assert abs(r[hd.R_LEVEL_HMI] - r[hd.R_LEVEL]) <= 2
    # gate position feedback tracks the gate command
    assert abs(r[hd.R_GATE_POS_FB] - r[hd.R_GATE]) <= 1
    # engineering elevation matches the stage curve 100..150 m
    elev = r[hd.R_RES_ELEV] / 10.0
    expect = hd.ELEV_MIN_M + (true_pct / 100.0) * (hd.ELEV_MAX_M - hd.ELEV_MIN_M)
    assert abs(elev - expect) <= 0.2
    assert 100.0 <= elev <= 150.0


if __name__ == "__main__":
    test_register_constants()
    test_published_image_is_sane()
    print("B7 register-map tests: all passed")
