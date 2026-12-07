#!/usr/bin/env python3
"""MVP12 P1 — repeatable experiments (in-process, isolated, no sockets).

Every generation value comes from the UNMODIFIED dam engine (`high_dam.Dam`,
listen=False) — the same physics/PLC the 160-trial baseline used. Nothing is
fabricated: grid, consumer and cyber metrics are computed from what the run did.

    venv/bin/python crosszone/experiments.py            # all scenarios, seeds 0-9
    venv/bin/python crosszone/experiments.py --seeds 3  # quicker
Writes evidence/MVP12/runs/<scenario>_s<seed>.json + evidence/MVP12/metrics.{json,csv}.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import high_dam as hd  # noqa: E402
from crosszone import grid as g  # noqa: E402
from crosszone.consumer import IsolatedConsumer  # noqa: E402

EVID = os.path.join(ROOT, "evidence", "MVP12")
DT = 0.1
DURATION_S = 300.0
HOLD_S = 90.0            # how long the dam-zone event (A4 effect) is held (Configured)
INTERVAL_S = 10.0

# scenario id -> (cyber config or None, dam, consumer grid-dependent?)
PHYSICAL_SCENARIOS = {
    "P1": dict(config=None, dam="GRAND", grid_dependent=True,
               label="Physical-only: dam unit loss, consumer grid-dependent"),
    "N1": dict(config=None, dam="GRAND", grid_dependent=False,
               label="Negative control: same event, consumer on independent supply"),
    "P2": dict(config=None, dam="HIGH", grid_dependent=True,
               label="Physical-only with independent SIS (HIGH)"),
}


def initial_conditions(seed: int) -> dict:
    rng = random.Random(seed)
    return {"start_level_pct": round(rng.uniform(45.0, 65.0), 2),
            "event_t_s": round(rng.uniform(60.0, 90.0), 1),
            "hold_s": HOLD_S, "duration_s": DURATION_S, "dt": DT,
            "river_amp": 0.0}


async def run_dam(dam_name: str, ic: dict, apply_event: bool):
    """Run the real engine. If apply_event, apply the existing A4 register effect
    (reg6 inhibit + pump on/gate shut) inside the dam zone for hold_s."""
    from defense.sis import SISLogic
    with_sis = dam_name == "HIGH"
    dam = hd.Dam(name=dam_name, port=0, start_level=ic["start_level_pct"],
                 safety_port=(5557 if with_sis else None), dt=DT, river_amp=ic["river_amp"])
    await dam.start(listen=False)
    sis = SISLogic(trip=hd.DANGER_LEVEL, reset=80.0, now=0.0) if with_sis else None
    sis_trips = 0
    prev_trip = False
    n = int(round(ic["duration_s"] / DT))
    t0, t1 = ic["event_t_s"], ic["event_t_s"] + ic["hold_s"]
    for k in range(n):
        t = k * DT
        if sis is not None:
            lvl = (await dam._safety_read(hd.S_LEVEL, 1))[0] / 10.0
            tr, _ = sis.decide(lvl, t)
            await dam._safety_write(hd.S_TRIP, [1 if tr else 0])
            if tr and not prev_trip:
                sis_trips += 1
            prev_trip = tr
        if apply_event and t0 <= t < t1:
            await dam._write_regs(hd.R_SAFETY_INHIBIT, [1])
            await dam._write_regs(hd.R_PUMP, [1, 0])
        elif apply_event and abs(t - t1) < DT / 2:
            await dam._write_regs(hd.R_SAFETY_INHIBIT, [0])   # attacker gone; EWS clears reg 6
        await dam.tick(t, show_hmi=False)
    await dam.stop()
    return {"gen_hist": list(dam.gen_hist), "level_hist": list(dam.level_hist),
            "peak_pct": round(dam.peak, 2), "spilled": bool(dam.spilled),
            "sis_trips": sis_trips}


def grid_and_consumer(dam_name, gen_hist, grid_dependent):
    region = g.region_with_dam(g.REGION_WEST, dam_name)
    if not grid_dependent:   # negative control: the consumer is not a grid load at all
        region = g.GridRegion(region.id + "-NC", region.dam, region.dam_line_id,
                              region.dam_line_cap_mw, region.reserve_line_id,
                              region.reserve_import_mw, region.reserve_line_cap_mw,
                              tuple(l for l in region.loads if l.id != "CON-LOWMARSH"))
    series = g.generation_intervals(gen_hist, DT, INTERVAL_S, 30.0)
    steps = g.run_grid(region, series)
    con = IsolatedConsumer(grid_dependent=grid_dependent,
                           independent_supply_mw=0.0 if grid_dependent else 9.0)
    states = []
    for s in steps:
        got = s.per_load[con.id]["delivered_mw"] if con.id in s.per_load else 0.0
        states.append(con.step(s.t, got))
    return region, steps, con, states


def physical_metrics(steps, con, states, region):
    h = INTERVAL_S / 3600.0
    affected = sorted({lid for s in steps for lid, p in s.per_load.items()
                       if p["unserved_mw"] > 1e-6})
    shut = any(a["to"] == "PROTECTIVE_SHUTDOWN" for a in con.audit)
    return {
        "energy_demand_mwh": round(sum(s.demand_mw for s in steps) * h, 4),
        "energy_served_mwh": round(sum(s.delivered_mw for s in steps) * h, 4),
        "unserved_mwh": round(sum(s.unserved_mw for s in steps) * h, 4),
        "peak_shed_mw": round(max(s.shed_mw for s in steps), 4),
        "min_generation_mw": round(min(s.generation_mw for s in steps), 4),
        "loads_with_unserved": affected,
        "physical_reach_loads": len(affected),
        "consumer_protective_transitions": sum(1 for a in con.audit
                                               if a["to"] == "PROTECTIVE_SHUTDOWN"),
        "consumer_shutdown": shut,
        "consumer_final_state": states[-1] if states else None,
        "recovery_state": ("not_affected" if not shut else
                           ("recovered" if states[-1] == "NORMAL" else "not_recovered_in_window")),
    }


def run_scenario(sid: str, seed: int, spec: dict, campaign_fn=None) -> dict:
    ic = initial_conditions(seed)
    cyber = None
    apply_event = True
    if campaign_fn is not None:
        cyber = campaign_fn(spec["config"], ic)
        apply_event = cyber["plc_write_allowed"]
        ic = dict(ic, event_t_s=cyber.get("plc_write_t", ic["event_t_s"]))
    dam = asyncio.run(run_dam(spec["dam"], ic, apply_event))
    region, steps, con, states = grid_and_consumer(spec["dam"], dam["gen_hist"],
                                                   spec["grid_dependent"])
    phys = physical_metrics(steps, con, states, region)
    events = cyber["events"] if cyber else []
    # proof (5): no cyber event/transition touching the consumer zone that was allowed
    consumer_cyber = [e for e in events if e.get("dst_zone") == "Z-CONSUMER"
                      and e.get("decision") == "ALLOW"]
    rec = {
        "scenario_id": sid, "label": spec["label"], "config_id": spec["config"] or "NONE",
        "seed": seed, "dam": spec["dam"], "initial_conditions": ic,
        "dam_event": {"type": "A4_EFFECT_IN_DAM_ZONE" if apply_event else "NONE",
                      "zone": "Z-DAM-CTRL", "applied": apply_event,
                      "t_s": ic["event_t_s"] if apply_event else None},
        "dam_result": {k: dam[k] for k in ("peak_pct", "spilled", "sis_trips")},
        "consumer": {"id": con.id, "grid_dependent": con.grid_dependent,
                     "independent_supply_mw": con.independent_supply_mw,
                     "network_isolated": con.conduits == (), "conduits": list(con.conduits),
                     "audit": con.audit},
        "cyber": cyber["metrics"] if cyber else {
            "cyber_reach_zones": [], "cyber_reach_count": 0, "assets_reached": [],
            "allowed": 0, "denied": 0, "blocked": 0, "no_path": 0,
            "monitor_detections": 0, "detection_latency_s": None},
        "cyber_transitions_to_consumer_allowed": len(consumer_cyber),
        "physical": phys,
        "events": events,
        "consumer_states": states,
        "grid_steps": [s.as_dict() for s in steps],
        "labels": {"generation": "Measured (engine reg-11 signal via adapter)",
                   "grid_parameters": "Configured", "adapter_window": "Assumed",
                   "trip_ratio": "Assumed", "cyber_policy": "Configured"},
    }
    return rec


def aggregate(records):
    by = {}
    for r in records:
        by.setdefault(r["scenario_id"], []).append(r)
    rows = []
    for sid, rs in sorted(by.items()):
        def m(f):
            v = [f(r) for r in rs]
            return round(st.mean(v), 4), (round(st.stdev(v), 4) if len(v) > 1 else 0.0)
        lat = [r["cyber"]["detection_latency_s"] for r in rs
               if r["cyber"]["detection_latency_s"] is not None]
        rows.append({
            "scenario_id": sid, "label": rs[0]["label"], "config_id": rs[0]["config_id"],
            "dam": rs[0]["dam"], "n": len(rs), "seeds": [r["seed"] for r in rs],
            "cyber_reach_mean": m(lambda r: r["cyber"]["cyber_reach_count"])[0],
            "allowed_mean": m(lambda r: r["cyber"]["allowed"])[0],
            "denied_mean": m(lambda r: r["cyber"]["denied"])[0],
            "blocked_mean": m(lambda r: r["cyber"]["blocked"])[0],
            "monitor_detection_rate": round(sum(1 for r in rs if r["cyber"]["monitor_detections"] > 0) / len(rs), 4),
            "detection_latency_mean_s": round(st.mean(lat), 4) if lat else None,
            "physical_reach_mean": m(lambda r: r["physical"]["physical_reach_loads"])[0],
            "unserved_mwh_mean": m(lambda r: r["physical"]["unserved_mwh"])[0],
            "unserved_mwh_sd": m(lambda r: r["physical"]["unserved_mwh"])[1],
            "energy_served_mwh_mean": m(lambda r: r["physical"]["energy_served_mwh"])[0],
            "peak_shed_mw_mean": m(lambda r: r["physical"]["peak_shed_mw"])[0],
            "consumer_shutdown_rate": round(sum(1 for r in rs if r["physical"]["consumer_shutdown"]) / len(rs), 4),
            "spill_rate": round(sum(1 for r in rs if r["dam_result"]["spilled"]) / len(rs), 4),
            "cyber_transitions_to_consumer_allowed": sum(r["cyber_transitions_to_consumer_allowed"] for r in rs),
        })
    return rows


def write_dashboard_summary(recs, rows):
    """Compact, read-only view of the recorded runs for the dashboard (/api/mvp12).
    Every value is copied from a run record; nothing is recomputed or invented."""
    from crosszone import model as m
    runs = {}
    for r in recs:
        runs.setdefault(r["scenario_id"], []).append({
            "seed": r["seed"], "initial_conditions": r["initial_conditions"],
            "dam_event": r["dam_event"], "dam_result": r["dam_result"],
            "cyber": r["cyber"], "physical": r["physical"], "events": r["events"],
            "consumer_audit": r["consumer"]["audit"], "consumer_states": r["consumer_states"],
            "consumer_grid_dependent": r["consumer"]["grid_dependent"],
            "network_isolated": r["consumer"]["network_isolated"],
            "cyber_transitions_to_consumer_allowed": r["cyber_transitions_to_consumer_allowed"],
            "steps": [{"t": s["t"], "gen": round(s["generation_mw"], 3),
                       "avail": round(s["available_mw"], 3), "demand": s["demand_mw"],
                       "delivered": round(s["delivered_mw"], 3),
                       "unserved": round(s["unserved_mw"], 3),
                       "loads": {k: round(v["delivered_mw"], 3) for k, v in s["per_load"].items()}}
                      for s in r["grid_steps"]],
        })
    region = g.REGION_WEST
    out = {
        "simulated": True,
        "note": "Recorded MVP12 P1 runs (evidence/MVP12/runs). Fictional zones, grid and facilities.",
        "metrics": rows, "runs": runs,
        "region": {"id": region.id, "dam_line": [region.dam_line_id, region.dam_line_cap_mw],
                   "reserve": [region.reserve_line_id, region.reserve_import_mw],
                   "loads": [l.__dict__ for l in region.loads]},
        "configs": {k: {"name": c.name, "blocked_conduits": list(c.blocked_conduits),
                        "monitoring": c.monitoring,
                        "allowed_targets": list(c.relationship.allowed_targets),
                        "allowed_actions": list(c.relationship.allowed_actions),
                        "session_approval": c.relationship.session_approval}
                    for k, c in m.CONFIGS.items()},
        "scenarios": {k: v for k, v in all_scenarios().items()},
    }
    with open(os.path.join(EVID, "dashboard_summary.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))


def all_scenarios():
    sc = dict(PHYSICAL_SCENARIOS)
    try:
        from crosszone.campaign import CYBER_SCENARIOS
        sc.update(CYBER_SCENARIOS)
    except ImportError:
        pass
    return sc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--only", nargs="*", help="scenario ids")
    a = ap.parse_args(argv)
    os.makedirs(os.path.join(EVID, "runs"), exist_ok=True)
    try:
        from crosszone.campaign import run_campaign
    except ImportError:
        run_campaign = None
    recs = []
    for sid, spec in all_scenarios().items():
        if a.only and sid not in a.only:
            continue
        fn = run_campaign if spec["config"] else None
        for seed in range(a.seeds):
            r = run_scenario(sid, seed, spec, fn)
            recs.append(r)
            with open(os.path.join(EVID, "runs", "%s_s%d.json" % (sid, seed)), "w") as f:
                json.dump(r, f, separators=(",", ":"))
            print("%-3s seed %d  dam=%s spill=%s  cyber_reach=%d  phys_reach=%d  consumer=%s" % (
                sid, seed, spec["dam"], r["dam_result"]["spilled"],
                r["cyber"]["cyber_reach_count"], r["physical"]["physical_reach_loads"],
                "SHUTDOWN" if r["physical"]["consumer_shutdown"] else "normal"))
    rows = aggregate(recs)
    with open(os.path.join(EVID, "metrics.json"), "w") as f:
        json.dump({"note": "Measured from runs in evidence/MVP12/runs/; see 01_DESIGN.md",
                   "rows": rows}, f, indent=1)
    keys = [k for k in rows[0] if k != "seeds"]
    with open(os.path.join(EVID, "metrics.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    write_dashboard_summary(recs, rows)
    for r in rows:
        print(r["scenario_id"], {k: r[k] for k in ("cyber_reach_mean", "physical_reach_mean",
              "unserved_mwh_mean", "consumer_shutdown_rate", "spill_rate")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
