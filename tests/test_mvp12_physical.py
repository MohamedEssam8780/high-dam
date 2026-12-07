"""MVP12 P1 — KEY EXPERIMENT: physical propagation WITHOUT cyber propagation (§8).

Runs the real dam engine in-process (no sockets) for one seed per scenario.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crosszone import experiments as ex  # noqa: E402

_CACHE = {}


def _run(sid, seed=0):
    if (sid, seed) not in _CACHE:
        _CACHE[(sid, seed)] = ex.run_scenario(sid, seed, ex.PHYSICAL_SCENARIOS[sid])
    return _CACHE[(sid, seed)]


def test_physical_only_proof_points():
    r = _run("P1")
    steps = r["grid_steps"]
    ev_t = r["initial_conditions"]["event_t_s"]
    pre = [s for s in steps if s["t"] <= ev_t]
    post = [s for s in steps if s["t"] > ev_t + 30]
    # (1) generation changes
    assert min(s["generation_mw"] for s in pre) > 20 and max(s["generation_mw"] for s in post) < 1
    # (2) the grid model computed supply each step (balance holds)
    assert all(abs(s["demand_mw"] - s["delivered_mw"] - s["unserved_mw"]) < 1e-3 for s in steps)
    # (3) the isolated consumer's supply is affected
    assert any(s["per_load"]["CON-LOWMARSH"]["delivered_mw"] < 9.0 for s in post)
    # (4) its protective state changes
    assert r["physical"]["consumer_shutdown"] is True
    # (5) NO cyber event / transition at all in this scenario
    assert r["events"] == [] and r["cyber"]["cyber_reach_count"] == 0
    assert r["cyber_transitions_to_consumer_allowed"] == 0
    # (6) the audit names a physical/electrical dependency as the cause
    a = r["consumer"]["audit"][0]
    assert a["cause_type"] == "PHYSICAL_DEPENDENCY" and a["dependency_id"] == "PHY-WEST-LOWMARSH"
    assert a["cyber_event"] is False
    # (7) network-isolated throughout
    assert r["consumer"]["network_isolated"] and r["consumer"]["conduits"] == []
    assert all(x["network_isolated"] for x in r["consumer"]["audit"])


def test_negative_control_no_protective_transition():
    p, n = _run("P1"), _run("N1")
    # same seed -> identical initial conditions and the same generation event
    assert p["initial_conditions"] == n["initial_conditions"]
    assert [s["generation_mw"] for s in p["grid_steps"]] == [s["generation_mw"] for s in n["grid_steps"]]
    assert n["physical"]["consumer_shutdown"] is False
    assert n["consumer"]["audit"] == []


def test_consumer_normal_before_event():
    r = _run("P1")
    ev_t = r["initial_conditions"]["event_t_s"]
    assert all(a["t"] > ev_t for a in r["consumer"]["audit"])
