"""MVP12 P1 — simulated third-party-pivot campaign (event-driven, NO real movement).

initial access -> relationship evaluation -> policy decision -> allowed/denied
transition -> destination access state -> monitoring/audit event -> final reach.

A "session" or "write" here is a recorded state transition in the in-process
model. If (and only if) the policy ALLOWS the PLC parameter write, the experiment
runner applies the existing A4 register effect to the in-process dam engine.

ATT&CK for ICS attribution is stored PER EVENT (ATT&CK v20.1). Denied/blocked
attempts record the technique as `attempted`, never as achieved.
"""
from __future__ import annotations

from typing import List

from crosszone.model import CONFIGS, PolicyEngine, Request

ATTACK_REF = "https://attack.mitre.org/techniques/%s/"
TECH = {
    "T0822": ("External Remote Services", True,
              "entry through the externally reachable remote-access service (GW-RA-01)"),
    "T0859": ("Valid Accounts", False,
              "logon uses the provider's legitimate service identity; ID not re-verified this run"),
    "T0886": ("Remote Services", True,
              "remote engineering session used to move from the DMZ to an asset in another segment"),
    "T0836": ("Modify Parameter", True,
              "write to PLC reg 6 (safety-trip enable) — the existing A4 mapping (MVP 11 A2)"),
}

# Real-world analogue per technique (generic framing; the lab models no real facility).
ANALOGUE = {
    "T0822": "Ukraine 2015 grid (VPN remote access into SCADA); Target/Fazio 2013 (vendor portal)",
    "T0859": "Ukraine 2015 (stolen legitimate credentials); Target/Fazio 2013 (stolen vendor credentials)",
    "T0886": "Ukraine 2015 (remote sessions to SCADA/DMS operator hosts)",
    "T0836": "Triton/TRISIS 2017 and Industroyer (safety/protection functions targeted); lab A4",
}

# (offset s relative to the dam event time, step name, request, techniques)
STEPS = [
    (-20.0, "INITIAL_ACCESS", Request("svc-corvane-ra", "VND-WS-01", "GW-RA-01", "logon"), ["T0822", "T0859"]),
    (-15.0, "SESSION", Request("svc-corvane-ra", "GW-RA-01", "EWS-01", "session"), ["T0886"]),
    (-10.0, "READ", Request("svc-corvane-ra", "GW-RA-01", "HIS-01", "read_telemetry"), []),
    (0.0, "WRITE_PARAMETER", Request("svc-corvane-ra", "GW-RA-01", "PLC-01", "write_parameter"), ["T0836"]),
    (5.0, "SESSION_SHARED_VENDOR_PROBE", Request("svc-corvane-ra", "GW-RA-01", "LOW-PCS-01", "session"), ["T0886"]),
]


def _monitor_alerts(events: List[dict], poll_s: float) -> List[dict]:
    """Monitoring (Configured rules) evaluates the audit log on a fixed poll grid.
    It OBSERVES — it never changes a decision. Rules: third-party write, third-party
    session outside the minimal (historian) scope, and any DENY/BLOCK/NO_PATH."""
    out = []
    for e in events:
        if e["type"] == "MONITOR_ALERT":
            continue
        hit = None
        if e["decision"] != "ALLOW":
            hit = "attempt %s by third-party identity (%s)" % (e["decision"], e["reason"])
        elif e["action"] == "write_parameter":
            hit = "third-party identity wrote a PLC parameter"
        elif e["action"] == "session" and e["dst_asset"] != "HIS-01":
            hit = "third-party session to %s outside minimal scope" % e["dst_asset"]
        if hit:
            k = int(e["t"] // poll_s) + 1
            t_alert = round(k * poll_s, 3)
            out.append({"t": t_alert, "type": "MONITOR_ALERT", "ref_seq": e["seq"],
                        "reason": hit, "latency_s": round(t_alert - e["t"], 3),
                        "prevention": False})
    return out


def run_campaign(config_id: str, ic: dict) -> dict:
    cfg = CONFIGS[config_id]
    eng = PolicyEngine(cfg)
    base = ic["event_t_s"]
    events, logged_on = [], False
    for seq, (off, name, req, techs) in enumerate(STEPS, 1):
        t = round(base + off, 3)
        src_z = eng.topo.assets[req.src_asset].zone
        dst_z = eng.topo.assets[req.target].zone
        if name != "INITIAL_ACCESS" and not logged_on:
            d_dec, d_reason = "DENY", "no foothold: initial access was not permitted"
        else:
            d = eng.evaluate(req)
            d_dec, d_reason = d.decision, d.reason
        if name == "INITIAL_ACCESS":
            logged_on = d_dec == "ALLOW"
        achieved = d_dec == "ALLOW"
        events.append({
            "seq": seq, "t": t, "type": name, "identity": req.identity,
            "src_asset": req.src_asset, "src_zone": src_z,
            "dst_asset": req.target, "dst_zone": dst_z, "action": req.action,
            "decision": d_dec, "reason": d_reason,
            "result": ("access granted to %s" % req.target) if achieved else "no access",
            "evidence_ref": "%s#seq%d" % (config_id, seq),
            "dependency_type": "CYBER",
            "attack": [{"id": tid, "name": TECH[tid][0], "status": "achieved" if achieved else "attempted",
                        "verified_v20_1": TECH[tid][1], "rationale": TECH[tid][2],
                        "analogue": ANALOGUE[tid],
                        "ref": ATTACK_REF % tid} for tid in techs],
        })
    alerts = _monitor_alerts(events, cfg.monitor_poll_s) if cfg.monitoring else []
    for i, a in enumerate(alerts):
        a["seq"] = len(events) + i + 1
    allowed = [e for e in events if e["decision"] == "ALLOW"]
    zones = sorted({e["dst_zone"] for e in allowed})
    assets = sorted({e["dst_asset"] for e in allowed})
    write = next(e for e in events if e["type"] == "WRITE_PARAMETER")
    return {
        "config_id": config_id,
        "plc_write_allowed": write["decision"] == "ALLOW",
        "plc_write_t": write["t"],
        "events": events + alerts,
        "metrics": {
            "cyber_reach_zones": zones, "cyber_reach_count": len(assets),
            "assets_reached": assets,
            "allowed": len(allowed),
            "denied": sum(1 for e in events if e["decision"] == "DENY"),
            "blocked": sum(1 for e in events if e["decision"] == "BLOCK"),
            "no_path": sum(1 for e in events if e["decision"] == "NO_PATH"),
            "monitor_detections": len(alerts),
            "detection_latency_s": alerts[0]["latency_s"] if alerts else None,
            "monitoring_enabled": cfg.monitoring,
            "monitoring_prevented": False,
        },
    }


CYBER_SCENARIOS = {
    "S1": dict(config="A-PERMISSIVE", dam="GRAND", grid_dependent=True,
               label="Permissive vendor access (no segmentation)"),
    "S2": dict(config="C-SEGMENTED", dam="GRAND", grid_dependent=True,
               label="Segmentation enforced"),
    "S3": dict(config="CD-SEG+MON", dam="GRAND", grid_dependent=True,
               label="Segmentation + monitoring"),
    "S4": dict(config="B-LEAST-PRIV", dam="GRAND", grid_dependent=True,
               label="Least privilege"),
    "S5": dict(config="D-MONITORED", dam="GRAND", grid_dependent=True,
               label="Monitoring only (permissive access)"),
}
