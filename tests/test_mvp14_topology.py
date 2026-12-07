"""MVP14 — /api/topology is exactly the crosszone model (the Architecture view draws only from it)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crosszone import model as m  # noqa: E402
from crosszone import grid as g  # noqa: E402


def _api():
    import app as dash  # dashboard/app.py (on sys.path via run_all)
    r = dash.app.test_client().get("/api/topology")
    assert r.status_code == 200
    return r.get_json()


def test_topology_matches_the_model():
    t = _api()
    model = m.topology()
    assert {z["id"] for z in t["zones"]} == set(model.zones)
    assert {a["id"] for a in t["assets"]} == set(model.assets)
    assert {c["id"]: tuple(c["zones"]) for c in t["conduits"]} == model.conduits
    assert {e["id"] for e in t["cyber_dependencies"]} == {e.id for e in model.cyber}
    assert {e["id"] for e in t["physical_dependencies"]} == {e.id for e in model.physical}
    assert set(t["configs"]) == set(m.CONFIGS)
    assert t["grid"]["dam_line"]["cap_mw"] == g.REGION_WEST.dam_line_cap_mw
    assert t["grid"]["substation_caps"] is None        # no substation limit configured


def test_no_conduit_or_cyber_dependency_reaches_lowmarsh_or_the_sis():
    t = _api()
    for c in t["conduits"]:
        assert "Z-CONSUMER" not in c["zones"] and "Z-DAM-SAFETY" not in c["zones"] and "Z-GRID" not in c["zones"]
    for e in t["cyber_dependencies"]:
        assert e["dst_zone"] not in ("Z-CONSUMER", "Z-DAM-SAFETY", "Z-GRID")
    lowmarsh_assets = [a["id"] for a in t["assets"] if a["zone"] == "Z-CONSUMER"]
    assert lowmarsh_assets == ["LOW-PCS-01"]           # no engineering/programming host is modeled
    biz = {b["id"]: b for b in t["business_dependencies"]}
    assert "BIZ-VENDOR-LOWMARSH" in biz                # the shared vendor exists only as a business tie
