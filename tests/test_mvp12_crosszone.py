"""MVP12 P1 — cross-zone trust model, policy configs, campaign, per-event ATT&CK."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crosszone import model as m  # noqa: E402
from crosszone.campaign import run_campaign  # noqa: E402

IC = {"event_t_s": 75.3}
VND = "svc-corvane-ra"


def _dec(cfg, src, tgt, act, ident=VND):
    return m.PolicyEngine(m.CONFIGS[cfg]).evaluate(m.Request(ident, src, tgt, act)).decision


def _by_type(c):
    return {e["type"]: e for e in c["events"] if e["type"] != "MONITOR_ALERT"}


def test_permitted_access_accepted():
    assert _dec("A-PERMISSIVE", "VND-WS-01", "GW-RA-01", "logon") == "ALLOW"
    assert _dec("A-PERMISSIVE", "GW-RA-01", "PLC-01", "write_parameter") == "ALLOW"


def test_unapproved_denied_and_least_privilege_restricts_scope():
    assert _dec("B-LEAST-PRIV", "GW-RA-01", "HIS-01", "read_telemetry") == "ALLOW"
    assert _dec("B-LEAST-PRIV", "GW-RA-01", "EWS-01", "session") == "DENY"
    assert _dec("B-LEAST-PRIV", "GW-RA-01", "PLC-01", "write_parameter") == "DENY"
    assert _dec("B-LEAST-PRIV", "GW-RA-01", "HIS-01", "write_parameter") == "DENY"
    assert _dec("A-PERMISSIVE", "GW-RA-01", "PLC-01", "write_parameter", "someone-else") == "DENY"


def test_segmentation_blocks_and_is_recorded():
    assert _dec("C-SEGMENTED", "GW-RA-01", "PLC-01", "write_parameter") == "BLOCK"
    c = run_campaign("C-SEGMENTED", IC)
    ev = _by_type(c)
    assert ev["WRITE_PARAMETER"]["decision"] == "BLOCK" and "segmentation" in ev["WRITE_PARAMETER"]["reason"]
    assert not c["plc_write_allowed"]
    assert c["metrics"]["cyber_reach_zones"] == ["Z-DMZ"]


def test_monitoring_records_but_does_not_prevent():
    a, d = run_campaign("A-PERMISSIVE", IC), run_campaign("D-MONITORED", IC)
    strip = lambda c: [(e["type"], e["decision"]) for e in c["events"] if e["type"] != "MONITOR_ALERT"]
    assert strip(a) == strip(d)                    # identical decisions
    assert d["plc_write_allowed"] and a["plc_write_allowed"]
    assert d["metrics"]["monitor_detections"] > 0 and a["metrics"]["monitor_detections"] == 0
    assert all(x["prevention"] is False for x in d["events"] if x["type"] == "MONITOR_ALERT")
    assert d["metrics"]["monitoring_prevented"] is False
    assert 0 < d["metrics"]["detection_latency_s"] <= 2.0


def test_shared_vendor_identity_creates_no_connectivity():
    topo = m.topology()
    # Corvane is vendor-of-record for Lowmarsh (business dependency) ...
    assert any(b.id == "BIZ-VENDOR-LOWMARSH" for b in topo.business)
    # ... yet there is no cyber path from the vendor or the DMZ to the consumer zone
    assert topo.cyber_path("Z-VENDOR", "Z-CONSUMER") is None
    assert topo.cyber_path("Z-DAM-CTRL", "Z-CONSUMER") is None
    assert topo.cyber_path("Z-VENDOR", "Z-DAM-SAFETY") is None
    for cfg in m.CONFIGS:
        d = m.PolicyEngine(m.CONFIGS[cfg]).evaluate(
            m.Request(VND, "GW-RA-01", "LOW-PCS-01", "session"))
        assert d.decision == "NO_PATH" and "business dependency only" in d.reason


def test_physical_dependency_is_not_a_cyber_edge():
    topo = m.topology()
    assert all(isinstance(e, m.CyberDependency) for e in topo.cyber)
    assert {p.id for p in topo.physical} == {"PHY-DAM-GRID", "PHY-WEST-LOWMARSH"}
    # adding more physical/business facts never changes reachability
    topo.physical.append(m.PhysicalDependency("PHY-X", "Z-DAM-CTRL", "Z-CONSUMER", "electricity", "x"))
    topo.business.append(m.BusinessDependency("BIZ-X", "VND-CORVANE", "CON-LOWMARSH", "same_vendor", "x"))
    assert topo.cyber_path("Z-DMZ", "Z-CONSUMER") is None


def test_per_event_attack_attribution():
    a = _by_type(run_campaign("A-PERMISSIVE", IC))
    ids = lambda e: {x["id"]: x["status"] for x in e["attack"]}
    assert ids(a["INITIAL_ACCESS"]) == {"T0822": "achieved", "T0859": "achieved"}
    assert ids(a["SESSION"]) == {"T0886": "achieved"}
    assert ids(a["WRITE_PARAMETER"]) == {"T0836": "achieved"}
    assert ids(a["READ"]) == {}
    assert ids(a["SESSION_SHARED_VENDOR_PROBE"]) == {"T0886": "attempted"}
    c = _by_type(run_campaign("C-SEGMENTED", IC))
    assert ids(c["WRITE_PARAMETER"]) == {"T0836": "attempted"}
    banned = {"T0862", "T0867", "T0866", "T1694.001"}
    for cfg in m.CONFIGS:
        for e in run_campaign(cfg, IC)["events"]:
            assert not banned & {x["id"] for x in e.get("attack", [])}


def test_every_transition_has_required_fields():
    for cfg in m.CONFIGS:
        for e in run_campaign(cfg, IC)["events"]:
            if e["type"] == "MONITOR_ALERT":
                continue
            for k in ("seq", "t", "src_asset", "dst_asset", "src_zone", "dst_zone", "type",
                      "decision", "reason", "result", "evidence_ref"):
                assert k in e, (cfg, k)
