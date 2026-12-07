"""MVP12 P1 — Simplified Aggregate Supply-and-Demand Model (fictional grid).

NOT an AC power-flow, dispatch or stability model. Per step it computes an
aggregate MW balance under explicit constraints:

    avail_dam   = min(G_dam, cap of the dam's transmission line)
    avail_res   = min(reserve import, cap of the tie line)
    supply      = avail_dam + avail_res
    allocate supply to loads in priority order (CRITICAL > HIGH > STANDARD),
    pro-rata inside a class; delivered_i <= demand_i; unserved_i = demand_i - delivered_i

All shortfall is load shedding under this policy (shed_i == unserved_i).
Invariants are checked every step and raise on violation (never silently accepted).

The dam generation input comes from the REAL engine signal (`Dam.gen_hist`, the
same values published in reg 11) through `generation_intervals()`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional

PRIORITY_ORDER = ("CRITICAL", "HIGH", "STANDARD")
EPS = 1e-9


@dataclass(frozen=True)
class Load:
    id: str
    name: str
    demand_mw: float
    priority: str            # CRITICAL | HIGH | STANDARD
    substation: str

    def __post_init__(self):
        if self.priority not in PRIORITY_ORDER:
            raise ValueError("unknown priority %r" % self.priority)
        if not (self.demand_mw >= 0.0):          # also rejects NaN
            raise ValueError("demand must be >= 0 MW")


@dataclass(frozen=True)
class GridRegion:
    id: str
    dam: str
    dam_line_id: str
    dam_line_cap_mw: float
    reserve_line_id: str
    reserve_import_mw: float
    reserve_line_cap_mw: float
    loads: tuple
    # Optional per-substation transformer limits {substation_id: MW}. None (the configured
    # REGION_WEST) = substations are not a constraint; the recorded MVP12 runs use None.
    # Stored as a sorted tuple of (id, MW) pairs so the frozen region stays hashable and immutable.
    substation_caps: Optional[tuple] = None

    def __post_init__(self):
        for v in (self.dam_line_cap_mw, self.reserve_import_mw, self.reserve_line_cap_mw):
            if not (v >= 0.0):
                raise ValueError("capacities/imports must be >= 0 MW")
        if self.substation_caps is not None:
            pairs = tuple(sorted(dict(self.substation_caps).items()))
            for k, v in pairs:
                if not (v >= 0.0):
                    raise ValueError("substation cap %s must be >= 0 MW" % k)
            object.__setattr__(self, "substation_caps", pairs)

    @property
    def caps(self) -> Optional[Dict[str, float]]:
        return None if self.substation_caps is None else dict(self.substation_caps)

    @property
    def total_demand_mw(self) -> float:
        return sum(l.demand_mw for l in self.loads)


# --- Configured fictional region (see evidence/MVP12/01_DESIGN.md §7) -------
REGION_WEST = GridRegion(
    id="REG-WEST", dam="GRAND",
    dam_line_id="TL-W1", dam_line_cap_mw=70.0,
    reserve_line_id="TL-W2", reserve_import_mw=8.0, reserve_line_cap_mw=8.0,
    loads=(
        Load("LD-KESTREL", "Kestrel Ward critical services", 8.0, "CRITICAL", "SS-W1"),
        Load("CON-LOWMARSH", "Lowmarsh Fuel Processing Facility", 9.0, "HIGH", "SS-W2"),
        Load("LD-FENNICK", "Fennick residential district", 9.0, "STANDARD", "SS-W1"),
        Load("LD-ASHGROVE", "Ashgrove residential district", 8.0, "STANDARD", "SS-W2"),
    ),
)


def region_with_dam(region: GridRegion, dam: str) -> GridRegion:
    """Same configured topology (including any substation limits) fed by another dam."""
    return replace(region, id=region.id if dam == region.dam else region.id + "-" + dam, dam=dam)


def generation_intervals(gen_hist: List[float], dt: float,
                         interval_s: float = 10.0, window_s: float = 30.0):
    """Adapter: real per-tick MW -> per-dispatch-step available MW.

    Step k ends at t_k = (k+1)*interval_s; value = mean MW over the trailing
    `window_s` (energy-equivalent average). Returns [(t_end_s, mw), ...].
    The window is an ASSUMED balancing abstraction (reg 11 is bang-bang 0/~100 MW).
    """
    if dt <= 0 or interval_s <= 0 or window_s <= 0:
        raise ValueError("dt/interval/window must be > 0")
    per = int(round(interval_s / dt))
    win = int(round(window_s / dt))
    out = []
    for end in range(per, len(gen_hist) + 1, per):
        seg = gen_hist[max(0, end - win):end]
        mw = sum(seg) / len(seg)
        if mw < 0 or mw != mw:
            raise ValueError("invalid generation sample")
        out.append((round(end * dt, 6), mw))
    return out


@dataclass
class GridStep:
    t: float
    generation_mw: float          # available dam generation (adapter output)
    transfer_cap_mw: float        # dam line + tie line capacity
    available_mw: float           # what can actually reach loads
    demand_mw: float
    delivered_mw: float
    unserved_mw: float
    shed_mw: float
    per_load: Dict[str, dict] = field(default_factory=dict)

    def as_dict(self):
        return {k: (round(v, 4) if isinstance(v, float) else v)
                for k, v in self.__dict__.items()}


def solve_step(region: GridRegion, t: float, gen_mw: float) -> GridStep:
    if not (gen_mw >= 0.0):
        raise ValueError("generation must be >= 0 MW (got %r)" % gen_mw)
    avail_dam = min(gen_mw, region.dam_line_cap_mw)
    avail_res = min(region.reserve_import_mw, region.reserve_line_cap_mw)
    available = avail_dam + avail_res
    remaining = available
    per = {}
    if region.substation_caps is not None:
        return _solve_with_substations(region, t, gen_mw, available)
    for cls in PRIORITY_ORDER:
        members = [l for l in region.loads if l.priority == cls]
        want = sum(l.demand_mw for l in members)
        give = min(want, remaining)
        for l in members:
            share = (l.demand_mw / want * give) if want > 0 else 0.0
            per[l.id] = {"name": l.name, "priority": cls, "demand_mw": l.demand_mw,
                         "delivered_mw": share, "unserved_mw": l.demand_mw - share,
                         "shed_mw": l.demand_mw - share}
        remaining -= give
    delivered = sum(p["delivered_mw"] for p in per.values())
    demand = region.total_demand_mw
    step = GridStep(t=t, generation_mw=gen_mw,
                    transfer_cap_mw=region.dam_line_cap_mw + region.reserve_line_cap_mw,
                    available_mw=available, demand_mw=demand, delivered_mw=delivered,
                    unserved_mw=demand - delivered, shed_mw=demand - delivered,
                    per_load=per)
    check_invariants(region, step)
    return step


def _solve_with_substations(region: GridRegion, t: float, gen_mw: float, available: float) -> GridStep:
    """Same priority policy, plus per-substation limits (steps 3-4 of the documented algorithm).

    For each class in priority order: (a) every substation offers its class members at most
    its remaining capacity; (b) the class receives min(sum of those offers, remaining regional
    supply), scaled pro-rata across substations; (c) inside a substation the share is pro-rata
    by demand. A load short because its own substation is full does not block a lower class
    elsewhere (that energy cannot reach it)."""
    caps = region.caps
    sub_left = {l.substation: caps.get(l.substation, float("inf")) for l in region.loads}
    remaining = available
    per = {}
    for cls in PRIORITY_ORDER:
        members = [l for l in region.loads if l.priority == cls]
        groups = {}
        for l in members:
            groups.setdefault(l.substation, []).append(l)
        offer = {ss: min(sum(l.demand_mw for l in ls), sub_left[ss]) for ss, ls in groups.items()}
        total_offer = sum(offer.values())
        give = min(total_offer, remaining)
        scale = (give / total_offer) if total_offer > 0 else 0.0
        for ss, ls in groups.items():
            g = offer[ss] * scale
            want = sum(l.demand_mw for l in ls)
            for l in ls:
                share = (l.demand_mw / want * g) if want > 0 else 0.0
                per[l.id] = {"name": l.name, "priority": cls, "demand_mw": l.demand_mw,
                             "delivered_mw": share, "unserved_mw": l.demand_mw - share,
                             "shed_mw": l.demand_mw - share, "substation": ss}
            sub_left[ss] -= g
        remaining -= give
    delivered = sum(p["delivered_mw"] for p in per.values())
    demand = region.total_demand_mw
    step = GridStep(t=t, generation_mw=gen_mw,
                    transfer_cap_mw=region.dam_line_cap_mw + region.reserve_line_cap_mw,
                    available_mw=available, demand_mw=demand, delivered_mw=delivered,
                    unserved_mw=demand - delivered, shed_mw=demand - delivered, per_load=per)
    check_invariants(region, step)
    return step


def check_invariants(region: GridRegion, s: GridStep) -> None:
    assert s.delivered_mw <= s.available_mw + EPS, "delivered > available"
    assert s.delivered_mw <= s.demand_mw + EPS, "delivered > demand"
    assert s.available_mw <= s.transfer_cap_mw + EPS, "available > transfer capacity"
    assert min(s.generation_mw, region.dam_line_cap_mw) <= s.generation_mw + EPS
    assert abs(s.demand_mw - s.delivered_mw - s.unserved_mw) < 1e-6, "balance"
    for p in s.per_load.values():
        assert -EPS <= p["delivered_mw"] <= p["demand_mw"] + EPS, "load over-served"
    caps = region.caps
    sub_of = {l.id: l.substation for l in region.loads}
    used = {}
    for lid, p in s.per_load.items():
        used[sub_of[lid]] = used.get(sub_of[lid], 0.0) + p["delivered_mw"]
    if caps is not None:
        for ss, u in used.items():
            assert u <= caps.get(ss, float("inf")) + 1e-6, "substation %s over its limit" % ss
    full = lambda ss: caps is not None and ss in caps and used.get(ss, 0.0) >= caps[ss] - 1e-6
    rank = {c: i for i, c in enumerate(PRIORITY_ORDER)}
    # Priority: a lower class is never served while a higher class is short. The only exception:
    # the short higher-class load sits behind a FULL substation, and the lower-class load that was
    # served is on a DIFFERENT substation (energy could not have reached the short load anyway).
    for hid, h in s.per_load.items():
        if h["unserved_mw"] <= 1e-6:
            continue
        for lid, lo in s.per_load.items():
            if rank[lo["priority"]] <= rank[h["priority"]] or lo["delivered_mw"] <= 1e-6:
                continue
            excused = full(sub_of[hid]) and sub_of[lid] != sub_of[hid]
            assert excused, "priority violated: %s %s short while %s %s served" % (
                h["priority"], hid, lo["priority"], lid)


def run_grid(region: GridRegion, gen_series) -> List[GridStep]:
    return [solve_step(region, t, mw) for t, mw in gen_series]
