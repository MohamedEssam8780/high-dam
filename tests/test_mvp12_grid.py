"""MVP12 P1 — grid consequence model + isolated consumer + generation adapter."""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crosszone import grid as g  # noqa: E402
from crosszone.consumer import IsolatedConsumer  # noqa: E402

R = g.REGION_WEST


def _raises(fn):
    try:
        fn()
    except (ValueError, AssertionError):
        return True
    return False


def test_full_supply_serves_everyone():
    s = g.solve_step(R, 10.0, 60.0)
    assert abs(s.delivered_mw - R.total_demand_mw) < 1e-9
    assert s.unserved_mw == 0 and s.shed_mw == 0


def test_constraints_hold_across_range():
    for mw in [0, 1, 5, 8, 15, 20, 25, 33.9, 34, 50, 69.9, 70, 200]:
        s = g.solve_step(R, 0.0, float(mw))
        assert s.delivered_mw <= s.available_mw + 1e-9
        assert s.delivered_mw <= s.demand_mw + 1e-9
        assert s.available_mw <= s.transfer_cap_mw + 1e-9
        assert abs(s.demand_mw - s.delivered_mw - s.unserved_mw) < 1e-9


def test_transfer_capacity_caps_delivery():
    small = g.GridRegion("T", "GRAND", "L1", 10.0, "L2", 0.0, 0.0, R.loads)
    s = g.solve_step(small, 0.0, 100.0)
    assert abs(s.available_mw - 10.0) < 1e-9 and s.delivered_mw <= 10.0 + 1e-9


def test_shedding_follows_priority():
    # 0 MW from the dam -> only the 8 MW reserve -> exactly the CRITICAL class
    s = g.solve_step(R, 0.0, 0.0)
    assert abs(s.per_load["LD-KESTREL"]["delivered_mw"] - 8.0) < 1e-9
    assert s.per_load["CON-LOWMARSH"]["delivered_mw"] == 0.0
    assert s.per_load["LD-FENNICK"]["delivered_mw"] == 0.0
    # 13 MW total -> critical full, HIGH partial, STANDARD none
    s = g.solve_step(R, 5.0, 5.0)
    assert abs(s.per_load["CON-LOWMARSH"]["delivered_mw"] - 5.0) < 1e-9
    assert s.per_load["LD-ASHGROVE"]["delivered_mw"] == 0.0


def test_invalid_values_rejected():
    assert _raises(lambda: g.solve_step(R, 0.0, -1.0))
    assert _raises(lambda: g.solve_step(R, 0.0, float("nan")))
    assert _raises(lambda: g.Load("x", "x", -2.0, "HIGH", "S"))
    assert _raises(lambda: g.Load("x", "x", 2.0, "VIP", "S"))
    assert _raises(lambda: g.generation_intervals([1.0, -5.0, 1.0], 0.1, 0.1, 0.1))


def test_adapter_uses_real_engine_signal():
    import high_dam as hd

    async def go():
        dam = hd.Dam(name="G", port=0, start_level=55.0, dt=0.1, river_amp=0.0)
        await dam.start(listen=False)
        for k in range(600):
            await dam.tick(k * 0.1, show_hmi=False)
        await dam.stop()
        return dam.gen_hist
    hist = asyncio.run(go())
    series = g.generation_intervals(hist, 0.1)
    assert len(series) == 6 and series[-1][0] == 60.0
    # bang-bang instantaneous signal, but the 30-s mean is a steady positive supply
    assert min(hist) == 0.0 and max(hist) > 50.0
    assert all(mw > 20.0 for _, mw in series[2:])


def test_consumer_trips_and_recovers_on_supply():
    c = IsolatedConsumer()
    assert c.step(10, 9.0) == "NORMAL"
    assert c.step(20, 5.0) == "PROTECTIVE_SHUTDOWN"
    assert c.step(30, 9.0) == "PROTECTIVE_SHUTDOWN"
    c.step(40, 9.0)
    assert c.step(50, 9.0) == "RESTART_PENDING"
    assert c.step(60, 9.0) == "NORMAL"
    a = c.audit[0]
    assert a["cause_type"] == "PHYSICAL_DEPENDENCY" and a["cyber_event"] is False
    assert a["network_isolated"] is True and c.conduits == ()


def test_consumer_negative_control_not_grid_dependent():
    c = IsolatedConsumer(grid_dependent=False, independent_supply_mw=9.0)
    for t in range(10):
        assert c.step(t, 0.0) == "NORMAL"
    assert c.audit == []
