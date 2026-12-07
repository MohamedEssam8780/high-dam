#!/usr/bin/env python3
"""MVP13 W2.2 — confirmatory run against the pre-registered expectations.

Reads evidence/MVP13/PREREGISTRATION.json (committed BEFORE this run), then for each scenario
logs its expectation, runs seeds 0-9 with the unmodified experiment code, and evaluates every
expectation in every seed. Writes evidence/MVP13/confirmatory/{run_log.txt, runs/, results.json,
results.md}. It does not touch evidence/MVP12 (the exploratory runs).

Also computes two documented secondary metrics per run (no invented numbers):
  * unserved energy by priority class, MWh = sum over steps of unserved MW x 10 s / 3600
    (a business-impact indicator: which priority class lost service; no money is attached)
  * recovery = Lowmarsh back to NORMAL within the 300 s window after a protective shutdown
"""
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crosszone import experiments as ex  # noqa: E402

PRE = os.path.join(ROOT, "evidence", "MVP13", "PREREGISTRATION.json")
OUT = os.path.join(ROOT, "evidence", "MVP13", "confirmatory")
REQ = ("seq", "t", "src_asset", "dst_asset", "src_zone", "dst_zone", "type", "decision", "reason", "evidence_ref")


def cyber_events(r):
    return [e for e in r["events"] if e.get("type") != "MONITOR_ALERT"]


def write_dec(r):
    w = [e for e in cyber_events(r) if e["type"] == "WRITE_PARAMETER"]
    return w[0]["decision"] if w else None


PRED = {
    "all_transitions_logged": lambda r: len(cyber_events(r)) == 5 and all(
        all(e.get(k) not in (None, "") for k in REQ) and e["decision"] in ("ALLOW", "DENY", "BLOCK", "NO_PATH")
        for e in cyber_events(r)),
    "plc_write_allowed": lambda r: write_dec(r) == "ALLOW" and r["dam_event"]["applied"],
    "plc_write_denied": lambda r: write_dec(r) == "DENY" and not r["dam_event"]["applied"],
    "plc_write_blocked": lambda r: write_dec(r) == "BLOCK" and not r["dam_event"]["applied"],
    "cyber_reach_gt_0": lambda r: r["cyber"]["cyber_reach_count"] > 0,
    "no_cyber_into_consumer": lambda r: r["cyber_transitions_to_consumer_allowed"] == 0 and all(
        e["dst_zone"] in ("Z-DMZ", "Z-DAM-CTRL") for e in cyber_events(r) if e["decision"] == "ALLOW"),
    "monitor_detected": lambda r: r["cyber"]["monitor_detections"] > 0,
    "monitor_never_prevents": lambda r: r["cyber"]["monitoring_prevented"] is False and all(
        e.get("prevention") is False for e in r["events"] if e.get("type") == "MONITOR_ALERT"),
    "reach_within_least_privilege_scope": lambda r: set(r["cyber"]["assets_reached"]) <= {"GW-RA-01", "HIS-01"},
    "physical_reach_0": lambda r: r["physical"]["physical_reach_loads"] == 0,
    "consumer_shutdown": lambda r: r["physical"]["consumer_shutdown"],
    "no_consumer_shutdown": lambda r: not r["physical"]["consumer_shutdown"],
    "no_cyber_events": lambda r: r["events"] == [] and r["cyber"]["cyber_reach_count"] == 0,
    "shutdown_cause_physical": lambda r: bool(r["consumer"]["audit"]) and all(
        a["cause_type"] == "PHYSICAL_DEPENDENCY" and a["cyber_event"] is False for a in r["consumer"]["audit"]),
    "consumer_network_isolated": lambda r: r["consumer"]["network_isolated"] and r["consumer"]["conduits"] == [],
    "no_spill": lambda r: not r["dam_result"]["spilled"],
    "consumer_shutdown_informed": lambda r: r["physical"]["consumer_shutdown"],
    "consumer_recovers_informed": lambda r: r["physical"]["recovery_state"] == "recovered",
}


def unserved_by_class(r):
    h = ex.INTERVAL_S / 3600.0
    out = {"CRITICAL": 0.0, "HIGH": 0.0, "STANDARD": 0.0}
    for s in r["grid_steps"]:
        for p in s["per_load"].values():
            out[p["priority"]] += p["unserved_mw"] * h
    return {k: round(v, 4) for k, v in out.items()}


def main():
    pre = json.load(open(PRE))
    os.makedirs(os.path.join(OUT, "runs"), exist_ok=True)
    scen = ex.all_scenarios()
    log = open(os.path.join(OUT, "run_log.txt"), "w")
    results = {}
    for sid, exp in pre["expectations"].items():
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        log.write("%s EXPECT %s (%s): %s\n" % (stamp, sid, exp["config"], ", ".join(exp["expect"])))
        log.flush()
        spec = scen[sid]
        assert (spec["config"] or "none") == exp["config"], \
            "%s: runs config %r but pre-registered %r" % (sid, spec["config"], exp["config"])
        fn = None
        if spec["config"]:
            from crosszone.campaign import run_campaign
            fn = run_campaign
        per = {k: [] for k in exp["expect"]}
        extra = []
        for seed in range(10):
            r = ex.run_scenario(sid, seed, spec, fn)
            with open(os.path.join(OUT, "runs", "%s_s%d.json" % (sid, seed)), "w") as f:
                json.dump(r, f, separators=(",", ":"))
            for k in exp["expect"]:
                per[k].append(bool(PRED[k](r)))
            extra.append({"seed": seed, "unserved_mwh_by_class": unserved_by_class(r),
                          "recovery_state": r["physical"]["recovery_state"]})
        informed = set(exp.get("informed_by_exploratory", []))
        checks = {k: {"held_in": sum(v), "of": len(v), "pass": all(v), "informed_by_exploratory": k in informed}
                  for k, v in per.items()}
        # Pre-registered pass_rule: EVERY expectation (incl. exploratory-informed ones) must hold in all seeds.
        confirm = bool(checks) and all(c["pass"] for c in checks.values())
        results[sid] = {"config": exp["config"], "hypotheses": exp["hypotheses"], "checks": checks,
                        "confirmatory_pass": confirm,
                        "design_only_checks_pass": all(c["pass"] for c in checks.values() if not c["informed_by_exploratory"]),
                        "informed_checks_pass": all(c["pass"] for c in checks.values() if c["informed_by_exploratory"]),
                        "secondary": extra}
        log.write("%s RESULT %s: %s\n" % (datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                                         sid, "PASS" if confirm else "FAIL"))
        print("%-3s %s  %s" % (sid, "PASS" if confirm else "FAIL",
                               "  ".join("%s %d/%d" % (k, c["held_in"], c["of"]) for k, c in checks.items())))
    log.close()
    json.dump({"preregistration": "evidence/MVP13/PREREGISTRATION.json", "results": results},
              open(os.path.join(OUT, "results.json"), "w"), indent=1)
    lines = ["# Confirmatory run vs pre-registered expectations", "",
             "Pre-registration: `evidence/MVP13/PREREGISTRATION.json` (committed before this run). "
             "Seeds 0-9 per scenario. A check passes when it holds in all 10 seeds.", "",
             "| Scenario | Config | Hypotheses | Checks (held in / 10) | Result |", "|---|---|---|---|---|"]
    for sid, res in results.items():
        cs = "; ".join("%s %d/%d%s" % (k, c["held_in"], c["of"], " (exploratory-informed)" if c["informed_by_exploratory"] else "")
                       for k, c in res["checks"].items())
        lines.append("| %s | %s | %s | %s | **%s** |" % (sid, res["config"], ", ".join(res["hypotheses"]), cs,
                                                       "PASS" if res["confirmatory_pass"] else "FAIL"))
    lines += ["", "## Secondary metric: unserved energy by priority class, MWh (mean over 10 seeds)", "",
              "| Scenario | Critical | High (Lowmarsh) | Standard | Lowmarsh recovered in window |", "|---|---|---|---|---|"]
    for sid, res in results.items():
        sec = res["secondary"]
        m = lambda k: sum(x["unserved_mwh_by_class"][k] for x in sec) / len(sec)
        rec = sum(1 for x in sec if x["recovery_state"] == "recovered")
        aff = sum(1 for x in sec if x["recovery_state"] != "not_affected")
        lines.append("| %s | %.3f | %.3f | %.3f | %d recovered of %d shut down |" % (sid, m("CRITICAL"), m("HIGH"), m("STANDARD"), rec, aff))
    open(os.path.join(OUT, "results.md"), "w").write("\n".join(lines) + "\n")
    ok = all(r["confirmatory_pass"] for r in results.values())
    print("\nconfirmatory:", "ALL PASS" if ok else "SOME FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
