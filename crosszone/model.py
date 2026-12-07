"""MVP12 P1 — cross-zone dependency + third-party trust model (fictional, in-process).

Three structurally distinct dependency types. ONLY `CyberDependency` edges whose
conduit is open AND that are backed by an explicit `RemoteAccessRelationship`
can ever carry access. Physical and business dependencies live in separate lists
and are never consulted by `cyber_path()` — so a shared vendor (a business fact)
or an electrical supply (a physical fact) can never create a network path.

Nothing here opens a socket or touches a real system: a "session" is a recorded
state transition in this Python object graph.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Tuple

ACTIONS = ("logon", "session", "read_telemetry", "write_parameter")


@dataclass(frozen=True)
class Zone:
    id: str
    name: str
    purdue: str
    owner: str


@dataclass(frozen=True)
class Asset:
    id: str
    name: str
    zone: str


@dataclass(frozen=True)
class CyberDependency:
    id: str
    src_zone: str
    dst_zone: str
    conduit_id: str
    relationship_id: str


@dataclass(frozen=True)
class PhysicalDependency:
    id: str
    supplier: str
    consumer: str
    medium: str
    via: str


@dataclass(frozen=True)
class BusinessDependency:
    id: str
    party_a: str
    party_b: str
    kind: str
    note: str


@dataclass(frozen=True)
class RemoteAccessRelationship:
    id: str
    provider: str
    service_identity: str
    src_zone: str
    dst_zone: str
    conduit_ids: Tuple[str, ...]
    allowed_targets: Tuple[str, ...]
    allowed_actions: Tuple[str, ...]
    privilege: str
    access_state: str = "enabled"        # enabled | disabled
    session_approval: str = "not_required"   # not_required | approved | pending
    approved_scope: Tuple[Tuple[str, str], ...] = ()   # (target, action) pairs approved
    audit: bool = True


@dataclass(frozen=True)
class PolicyConfig:
    id: str
    name: str
    relationship: RemoteAccessRelationship
    blocked_conduits: Tuple[str, ...] = ()
    monitoring: bool = False
    monitor_poll_s: float = 2.0


@dataclass
class Topology:
    zones: Dict[str, Zone]
    assets: Dict[str, Asset]
    conduits: Dict[str, Tuple[str, str]]          # conduit id -> (zone a, zone b)
    cyber: List[CyberDependency]
    physical: List[PhysicalDependency]
    business: List[BusinessDependency]
    relationships: Dict[str, RemoteAccessRelationship] = field(default_factory=dict)

    def cyber_path(self, src_zone: str, dst_zone: str,
                   blocked: Tuple[str, ...] = ()) -> Optional[List[CyberDependency]]:
        """BFS over CyberDependency edges only (open conduits, existing relationship)."""
        if src_zone == dst_zone:
            return []
        frontier = [(src_zone, [])]
        seen = {src_zone}
        while frontier:
            z, path = frontier.pop(0)
            for e in self.cyber:
                if e.src_zone != z or e.dst_zone in seen:
                    continue
                if e.conduit_id in blocked or e.relationship_id not in self.relationships:
                    continue
                if self.relationships[e.relationship_id].access_state != "enabled":
                    continue
                if e.dst_zone == dst_zone:
                    return path + [e]
                seen.add(e.dst_zone)
                frontier.append((e.dst_zone, path + [e]))
        return None


# --- the fictional lab topology ---------------------------------------------
ZONES = {z.id: z for z in [
    Zone("Z-VENDOR", "Corvane Field Automation Services (third party)", "external", "VND-CORVANE"),
    Zone("Z-DMZ", "Meridian remote-access DMZ", "L3.5", "OP-MERIDIAN"),
    Zone("Z-DAM-CTRL", "Dam control zone", "L0-L2", "OP-MERIDIAN"),
    Zone("Z-DAM-SAFETY", "Dam safety zone (independent SIS)", "L1-L2", "OP-MERIDIAN"),
    Zone("Z-GRID", "REGION WEST grid (energy only)", "physical", "OP-MERIDIAN"),
    Zone("Z-CONSUMER", "Lowmarsh Fuel Processing Facility OT", "L0-L2", "CON-LOWMARSH"),
]}
ASSETS = {a.id: a for a in [
    Asset("VND-WS-01", "Corvane support workstation", "Z-VENDOR"),
    Asset("GW-RA-01", "Remote-access gateway (jump host)", "Z-DMZ"),
    Asset("EWS-01", "Engineering workstation", "Z-DAM-CTRL"),
    Asset("HIS-01", "Process historian", "Z-DAM-CTRL"),
    Asset("HMI-01", "Operator HMI", "Z-DAM-CTRL"),
    Asset("PLC-01", "Dam PLC (Modbus :5020)", "Z-DAM-CTRL"),
    Asset("SIS-01", "Independent SIS", "Z-DAM-SAFETY"),
    Asset("LOW-PCS-01", "Lowmarsh process controller", "Z-CONSUMER"),
]}
CONDUITS = {
    "C-VND-DMZ": ("Z-VENDOR", "Z-DMZ"),          # vendor remote-access service
    "C-DMZ-CTRL": ("Z-DMZ", "Z-DAM-CTRL"),       # jump host -> control zone
}
# NOTE: no conduit touches Z-DAM-SAFETY, Z-GRID or Z-CONSUMER.

RA_BASE = RemoteAccessRelationship(
    id="RA-CORVANE-DAM", provider="VND-CORVANE", service_identity="svc-corvane-ra",
    src_zone="Z-VENDOR", dst_zone="Z-DAM-CTRL", conduit_ids=("C-VND-DMZ", "C-DMZ-CTRL"),
    allowed_targets=("GW-RA-01", "EWS-01", "HIS-01", "HMI-01", "PLC-01"),
    allowed_actions=ACTIONS, privilege="engineer", session_approval="not_required")

CYBER_DEPS = [
    CyberDependency("CY-VND-DMZ", "Z-VENDOR", "Z-DMZ", "C-VND-DMZ", "RA-CORVANE-DAM"),
    CyberDependency("CY-DMZ-CTRL", "Z-DMZ", "Z-DAM-CTRL", "C-DMZ-CTRL", "RA-CORVANE-DAM"),
]
PHYSICAL_DEPS = [
    PhysicalDependency("PHY-DAM-GRID", "GRAND DAM generator", "Z-GRID", "electricity", "TL-W1"),
    PhysicalDependency("PHY-WEST-LOWMARSH", "Z-GRID", "CON-LOWMARSH", "electricity", "SS-W2"),
]
BUSINESS_DEPS = [
    BusinessDependency("BIZ-VENDOR-DAM", "VND-CORVANE", "OP-MERIDIAN", "service_contract",
                       "Corvane maintains the dam EWS/PLC under contract (backs RA-CORVANE-DAM)"),
    BusinessDependency("BIZ-VENDOR-LOWMARSH", "VND-CORVANE", "CON-LOWMARSH", "vendor_of_record",
                       "Lowmarsh runs a Corvane-supplied controller; NO remote-access relationship"),
    BusinessDependency("BIZ-PRIORITY-LOWMARSH", "OP-MERIDIAN", "CON-LOWMARSH", "priority_class",
                       "HIGH priority supply class in REGION WEST"),
]


def topology(relationship: RemoteAccessRelationship = RA_BASE) -> Topology:
    return Topology(ZONES, ASSETS, dict(CONDUITS), list(CYBER_DEPS), list(PHYSICAL_DEPS),
                    list(BUSINESS_DEPS), {relationship.id: relationship})


# --- the four policy configurations (Configured) ----------------------------
RA_LEAST = replace(RA_BASE, allowed_targets=("GW-RA-01", "HIS-01"),
                   allowed_actions=("logon", "read_telemetry"), privilege="read_only",
                   session_approval="approved",
                   approved_scope=(("GW-RA-01", "logon"), ("HIS-01", "read_telemetry")))
CONFIGS = {c.id: c for c in [
    PolicyConfig("A-PERMISSIVE", "Permissive vendor access", RA_BASE),
    PolicyConfig("B-LEAST-PRIV", "Least privilege", RA_LEAST),
    PolicyConfig("C-SEGMENTED", "Segmentation enforced", RA_BASE, blocked_conduits=("C-DMZ-CTRL",)),
    PolicyConfig("D-MONITORED", "Monitoring enabled", RA_BASE, monitoring=True),
    PolicyConfig("CD-SEG+MON", "Segmentation + monitoring", RA_BASE,
                 blocked_conduits=("C-DMZ-CTRL",), monitoring=True),
]}


@dataclass(frozen=True)
class Request:
    identity: str
    src_asset: str
    target: str
    action: str


@dataclass(frozen=True)
class Decision:
    decision: str        # ALLOW | DENY | BLOCK | NO_PATH
    reason: str
    path: Tuple[str, ...] = ()


class PolicyEngine:
    def __init__(self, config: PolicyConfig, topo: Optional[Topology] = None):
        self.cfg = config
        self.topo = topo or topology(config.relationship)

    def evaluate(self, req: Request) -> Decision:
        ra = self.cfg.relationship
        src_z = self.topo.assets[req.src_asset].zone
        dst_z = self.topo.assets[req.target].zone
        if req.action not in ACTIONS:
            return Decision("DENY", "unknown action %r" % req.action)
        # 1) structural reachability over CYBER dependencies only (no blocked filter)
        if self.topo.cyber_path(src_z, dst_z) is None:
            owner = self.topo.zones[dst_z].owner if dst_z in self.topo.zones else None
            biz = [b.id for b in self.topo.business
                   if b.party_b == owner and b.kind == "vendor_of_record"]
            return Decision("NO_PATH", "no modeled cyber dependency %s to %s%s" % (
                src_z, dst_z, ("; shared vendor %s is a business dependency only and carries no access"
                               % ", ".join(biz)) if biz else ""))
        # 2) segmentation: is the path cut by a blocked conduit?
        path = self.topo.cyber_path(src_z, dst_z, self.cfg.blocked_conduits)
        if path is None:
            return Decision("BLOCK", "segmentation: conduit %s blocked" %
                            ",".join(self.cfg.blocked_conduits))
        # 3) relationship + least-privilege scope
        if req.identity != ra.service_identity:
            return Decision("DENY", "identity %s not bound to %s" % (req.identity, ra.id))
        if ra.access_state != "enabled":
            return Decision("DENY", "relationship disabled")
        if req.target not in ra.allowed_targets:
            return Decision("DENY", "target %s outside allowed targets" % req.target)
        if req.action not in ra.allowed_actions:
            return Decision("DENY", "action %s outside allowed actions" % req.action)
        if ra.session_approval == "pending":
            return Decision("DENY", "session approval pending")
        if ra.session_approval == "approved" and (req.target, req.action) not in ra.approved_scope:
            return Decision("DENY", "(%s,%s) not in approved session scope" % (req.target, req.action))
        return Decision("ALLOW", "permitted by %s (%s)" % (ra.id, ra.privilege),
                        tuple(e.conduit_id for e in path))
