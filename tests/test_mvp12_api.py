"""MVP12 P1 — the dashboard summary is a faithful copy of the recorded runs and
/api/mvp12 serves it read-only."""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVID = os.path.join(ROOT, "evidence", "MVP12")
sys.path.insert(0, ROOT)


def _summary():
    with open(os.path.join(EVID, "dashboard_summary.json")) as f:
        return json.load(f)


def test_summary_matches_raw_run_records():
    s = _summary()
    files = glob.glob(os.path.join(EVID, "runs", "*.json"))
    assert len(files) == sum(len(v) for v in s["runs"].values()) and files
    for path in files:
        with open(path) as f:
            r = json.load(f)
        d = next(x for x in s["runs"][r["scenario_id"]] if x["seed"] == r["seed"])
        assert d["physical"] == r["physical"] and d["cyber"] == r["cyber"]
        assert d["events"] == r["events"] and d["consumer_states"] == r["consumer_states"]
        assert [x["t"] for x in d["steps"]] == [x["t"] for x in r["grid_steps"]]
        for a, b in zip(d["steps"], r["grid_steps"]):
            assert abs(a["delivered"] - b["delivered_mw"]) < 1e-3


def test_summary_marked_simulated_and_metrics_present():
    s = _summary()
    assert s["simulated"] is True
    assert {m["scenario_id"] for m in s["metrics"]} == set(s["runs"])


def test_api_endpoint_serves_summary():
    import app as dash  # dashboard/app.py (on sys.path via run_all)
    c = dash.app.test_client()
    r = c.get("/api/mvp12")
    assert r.status_code == 200 and r.get_json()["simulated"] is True
