"""B7 — engine: normal hysteresis control holds the reservoir in band."""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import high_dam as hd  # noqa: E402


def _run_normal(ticks=400):
    async def go():
        dam = hd.Dam(name="ENG", port=0, sp_low=30.0, sp_high=80.0,
                     start_level=55.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        trues, reps, modes = [], [], set()
        for k in range(ticks):
            await dam.tick(k * 0.1, show_hmi=False)
            regs = await dam._read_regs(0, 6)
            trues.append(regs[hd.R_LEVEL] / 10.0)
            reps.append(regs[hd.R_LEVEL_HMI] / 10.0)
            modes.add(dam.plc.mode)
        await dam.stop()
        return trues, reps, modes, dam.peak
    return asyncio.run(go())


def test_normal_control_stays_in_band():
    trues, reps, modes, peak = _run_normal()
    assert max(trues) < hd.DANGER_LEVEL, "normal control reached danger (%.1f)" % max(trues)
    assert peak < hd.SPILL_LEVEL
    # oscillates: the controller both FILLs and DRAINs
    assert modes == {"FILL", "DRAIN"}
    # stays roughly within the band (allow a little actuation overshoot)
    assert max(trues) <= 83.0 and min(trues) >= 27.0


def test_hmi_mirrors_true_without_attack():
    trues, reps, _m, _p = _run_normal(120)
    max_gap = max(abs(t - r) for t, r in zip(trues, reps))
    assert max_gap <= 2.0, "HMI diverged from true in normal op (gap %.1f)" % max_gap


if __name__ == "__main__":
    test_normal_control_stays_in_band()
    test_hmi_mirrors_true_without_attack()
    print("B7 engine tests: all passed")
