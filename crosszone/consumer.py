"""MVP12 P1 — the isolated industrial consumer (Lowmarsh Fuel Processing Facility).

Generic fictional onshore facility. It has NO network interface in the model:
`conduits` is an empty tuple and it belongs to its own zone. Its only link to the
dam is a PHYSICAL (electrical) dependency through the grid model.

Protective-state abstraction (ASSUMED thresholds, generic under-supply trip):
    NORMAL --(supply ratio < TRIP_RATIO)--> PROTECTIVE_SHUTDOWN   (latched)
    PROTECTIVE_SHUTDOWN --(ratio >= 1.0 for RESTORE_STEPS)--> RESTART_PENDING
    RESTART_PENDING --(next step, ratio >= 1.0)--> NORMAL
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

TRIP_RATIO = 0.90
RESTORE_STEPS = 3


@dataclass
class IsolatedConsumer:
    id: str = "CON-LOWMARSH"
    name: str = "Lowmarsh Fuel Processing Facility"
    zone: str = "Z-CONSUMER"
    required_mw: float = 9.0
    grid_dependent: bool = True
    independent_supply_mw: float = 0.0     # on-site supply (negative control)
    physical_dependency_id: str = "PHY-WEST-LOWMARSH"
    conduits: tuple = ()                    # NETWORK ISOLATED by construction
    state: str = "NORMAL"
    _ok_streak: int = 0
    audit: List[dict] = field(default_factory=list)

    def supply_ratio(self, grid_delivered_mw: float) -> float:
        got = (grid_delivered_mw if self.grid_dependent else 0.0) + self.independent_supply_mw
        return got / self.required_mw if self.required_mw > 0 else 1.0

    def step(self, t: float, grid_delivered_mw: float) -> str:
        r = self.supply_ratio(grid_delivered_mw)
        prev = self.state
        if self.state == "NORMAL" and r < TRIP_RATIO:
            self.state = "PROTECTIVE_SHUTDOWN"
            self._ok_streak = 0
        elif self.state == "PROTECTIVE_SHUTDOWN":
            self._ok_streak = self._ok_streak + 1 if r >= 1.0 else 0
            if self._ok_streak >= RESTORE_STEPS:
                self.state = "RESTART_PENDING"
        elif self.state == "RESTART_PENDING":
            self.state = "NORMAL" if r >= 1.0 else "PROTECTIVE_SHUTDOWN"
            self._ok_streak = 0
        if self.state != prev:
            self.audit.append({
                "t": t, "consumer": self.id, "from": prev, "to": self.state,
                "supply_ratio": round(r, 4),
                "grid_delivered_mw": round(grid_delivered_mw, 4),
                "cause_type": "PHYSICAL_DEPENDENCY" if self.grid_dependent else "LOCAL_SUPPLY",
                "dependency_id": self.physical_dependency_id if self.grid_dependent else None,
                "cyber_event": False,
                "network_isolated": len(self.conduits) == 0,
            })
        return self.state
