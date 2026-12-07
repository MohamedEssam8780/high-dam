"""MVP13 W2 — grid allocation edge cases (Simplified Aggregate Supply-and-Demand Model).

Constraint order under test: (1) available generation, (2) transfer capacity,
(3) per-substation capacity (optional), (4) demand by priority, (5) delivered vs unserved.
"""
import os
import sys
from dataclasses import replace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crosszone import grid as g  # noqa: E402

R = g.REGION_WEST          # loads: Kestrel 8 CRIT @SS-W1, Lowmarsh 9 HIGH @SS-W2, Fennick 9 STD @SS-W1, Ashgrove 8 STD @SS-W2
D = lambda s, i: s.per_load[i]["delivered_mw"]


def close(a, b):
    return abs(a - b) < 1e-9


def test_generation_exceeds_demand():
    s = g.solve_step(R, 0, 200.0)
    assert close(s.available_mw, 70.0 + 8.0)          # capped by TL-W1 (70) + import (8)
    assert close(s.delivered_mw, 34.0) and close(s.unserved_mw, 0.0)
    assert all(close(p["unserved_mw"], 0.0) for p in s.per_load.values())


def test_generation_below_demand_sheds_lowest_priority_first():
    s = g.solve_step(R, 0, 10.0)                       # 10 + 8 import = 18 MW for 34 MW demand
    assert close(D(s, "LD-KESTREL"), 8.0)              # critical full
    assert close(D(s, "CON-LOWMARSH"), 9.0)            # high full
    assert close(D(s, "LD-FENNICK") + D(s, "LD-ASHGROVE"), 1.0)   # standard gets the last 1 MW ...
    assert close(D(s, "LD-FENNICK"), 9.0 / 17.0)       # ... pro-rata by demand
    assert close(s.unserved_mw, 16.0)


def test_transfer_capacity_below_generation():
    small = replace(R, dam_line_cap_mw=20.0)
    s = g.solve_step(small, 0, 60.0)
    assert close(s.available_mw, 28.0)                 # line limit 20 + import 8, not 68
    assert close(s.delivered_mw, 28.0) and close(s.unserved_mw, 6.0)
    assert s.delivered_mw <= s.transfer_cap_mw


def test_substation_cannot_meet_all_its_loads():
    capped = replace(R, substation_caps={"SS-W2": 10.0})
    s = g.solve_step(capped, 0, 60.0)                  # plenty of regional supply
    assert close(D(s, "CON-LOWMARSH"), 9.0)            # HIGH served first inside SS-W2
    assert close(D(s, "LD-ASHGROVE"), 1.0)             # the substation is full after 10 MW
    assert close(D(s, "LD-FENNICK"), 9.0) and close(D(s, "LD-KESTREL"), 8.0)
    assert close(D(s, "CON-LOWMARSH") + D(s, "LD-ASHGROVE"), 10.0)
    assert close(s.unserved_mw, 7.0)


def test_substation_limit_does_not_block_lower_class_elsewhere():
    capped = replace(R, substation_caps={"SS-W1": 5.0})
    s = g.solve_step(capped, 0, 60.0)
    assert close(D(s, "LD-KESTREL"), 5.0)              # critical, short: its own substation is full
    assert close(D(s, "LD-FENNICK"), 0.0)              # same substation, lower class: nothing left
    assert close(D(s, "LD-ASHGROVE"), 8.0)             # other substation, lower class: still served
    assert close(D(s, "CON-LOWMARSH"), 9.0)


def test_total_generation_loss():
    s = g.solve_step(R, 0, 0.0)
    assert close(s.available_mw, 8.0)                  # import only
    assert close(D(s, "LD-KESTREL"), 8.0)
    assert all(close(D(s, i), 0.0) for i in ("CON-LOWMARSH", "LD-FENNICK", "LD-ASHGROVE"))
    none = replace(R, reserve_import_mw=0.0)
    s0 = g.solve_step(none, 0, 0.0)
    assert close(s0.delivered_mw, 0.0) and close(s0.unserved_mw, 34.0)


def test_non_binding_substation_caps_match_the_uncapped_model():
    loose = replace(R, substation_caps={"SS-W1": 1000.0, "SS-W2": 1000.0})
    for mw in (0.0, 3.0, 10.0, 17.5, 26.0, 40.0, 90.0):
        a, b = g.solve_step(R, 0, mw), g.solve_step(loose, 0, mw)
        for k in a.per_load:
            assert abs(a.per_load[k]["delivered_mw"] - b.per_load[k]["delivered_mw"]) < 1e-9


def test_invalid_substation_cap_rejected():
    try:
        replace(R, substation_caps={"SS-W1": -1.0})
    except ValueError:
        return
    raise AssertionError("negative substation cap accepted")


def test_region_copy_keeps_substation_limits():
    capped = replace(R, substation_caps={"SS-W2": 10.0})
    copy = g.region_with_dam(capped, "HIGH")
    assert copy.caps == {"SS-W2": 10.0}
    s = g.solve_step(copy, 0, 60.0)
    assert close(D(s, "CON-LOWMARSH") + D(s, "LD-ASHGROVE"), 10.0)


def test_invariant_catches_priority_inversion_inside_a_full_substation():
    capped = replace(R, substation_caps={"SS-W1": 5.0})
    s = g.solve_step(capped, 0, 60.0)
    # tamper: give the STANDARD load on SS-W1 the energy instead of the CRITICAL one
    s.per_load["LD-KESTREL"].update(delivered_mw=0.0, unserved_mw=8.0, shed_mw=8.0)
    s.per_load["LD-FENNICK"].update(delivered_mw=5.0, unserved_mw=4.0, shed_mw=4.0)
    try:
        g.check_invariants(capped, s)
    except AssertionError:
        return
    raise AssertionError("same-substation priority inversion was not caught")


def test_capped_region_is_hashable_and_immutable():
    capped = replace(R, substation_caps={"SS-W1": 5.0})
    hash(capped)
    assert isinstance(capped.substation_caps, tuple)
    try:
        capped.substation_caps = None
    except Exception:  # noqa: BLE001 - frozen dataclass
        return
    raise AssertionError("frozen region was mutated")
