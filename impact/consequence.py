#!/usr/bin/env python3
"""
IMPACT / AWARENESS LAYER (MVP 7) — the SIMPLIFIED CONSEQUENCE MODEL.

Naming (B6, honest): this is a **Simplified Consequence Model**, NOT a power-flow
or hydraulic-network model. The generation MW figure the dam publishes (reg 11)
IS a real hydropower equation P = rho*g*Q*H*eta (see high_dam.py), but the
Dam -> Generation -> Region *cascade state* below is derived by simple latching
thresholds on the measured level (unit trips at the DANGER line; the region is
"impacted" on a physical SPILL). It shows the direction and severity of the
downstream consequence from real plant data; it does not solve load flow, dispatch
or flood routing.

This module answers the "so what?" of the whole lab. It is neither red nor blue:
it adds NO new attack and NO new defense. It takes a REAL, measured true-level
trajectory of a dam (captured over Modbus by impact/capture.py, reg 0 = ground
truth, never the spoofable HMI reg 5) and DERIVES, deterministically, the
downstream consequence chain:

        Dam control  ->  Hydro generation  ->  Regional supply

Nothing here is fabricated. Every value is computed from the recorded level
trace by the fixed rules below. The only free parameters are a handful of
clearly-labelled engineering assumptions (trip/reset thresholds, nameplate),
chosen to mirror how a real hydro unit and grid would respond.

The cascade, stage by stage
---------------------------
1. DAM CONTROL. Classify each recorded sample against the plant's own
   thresholds (shared with high_dam.py): the operating band (sp_low..sp_high),
   DANGER (>=90 %, high-high alarm) and SPILL (>=99 %, physical overflow). A
   SPILL is the irreversible incident — the reservoir has overtopped.

2. HYDRO GENERATION. A hydro unit is dispatched at its scheduled output while
   the headwater is in a safe range, but it TRIPS OFFLINE on a high-high
   headwater excursion to protect the machine (overspeed / runaway on loss of
   load). Modelled as a latching trip with hysteresis:
     * available -> TRIP when level >= GEN_TRIP (the danger line)
     * tripped   -> re-dispatch only once level falls back below GEN_RESET
   Output is GEN_NAMEPLATE while available, 0 while tripped. This is derived
   purely from the measured level, so generation disruption is a *consequence*
   of the attack, not an asserted number.

3. REGIONAL SUPPLY. This unit serves a slice of regional demand. The region is
   impacted when the dam suffers the irreversible event — an overflow SPILL,
   which means a downstream flood AND the station lost. That is the red line
   between "attack contained" and "attack succeeded":
     * SPILL occurred  -> REGIONAL IMPACT (flood + generation lost)  [RED]
     * no SPILL         -> CONTAINED (supply maintained, even if the unit was
                           briefly disrupted while the safety system worked) [GREEN]

   Containment is honestly not the same as "no effect": we also report how much
   generation the attack knocked out (mean availability during the trace), so
   HIGH DAM's win reads as "no regional consequence", not "nothing happened".
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass, field
from typing import List

# ---- Plant thresholds (shared meaning with high_dam.py) ---------------------
DANGER_LEVEL = 90.0   # high-high headwater alarm
SPILL_LEVEL = 99.0    # physical overflow — the irreversible incident
BAND_LOW = 30.0       # nominal operating band low (sp_low default)
BAND_HIGH = 80.0      # nominal operating band high (sp_high default)

# ---- Engineering assumptions for the generation unit (labelled, not data) ---
GEN_TRIP = DANGER_LEVEL  # unit trips offline at the high-high line
GEN_RESET = 82.0         # unit may re-dispatch once headwater recovers below this
GEN_NAMEPLATE = 100.0    # MW, as a round nameplate for a % availability view

# ---- Regional model ---------------------------------------------------------
REGION_DEMAND = GEN_NAMEPLATE  # this station is the region's baseload slice here


@dataclass
class Cascade:
    """The derived consequence chain for one recorded scenario."""
    name: str
    t: List[float]
    level: List[float]              # TRUE level (reg 0), % full
    gen: List[float]                # derived generation output, % of nameplate
    gen_available: List[bool]       # derived unit state per sample
    peak: float
    spilled: bool                   # reached SPILL_LEVEL (overflow incident)
    danger: bool                    # reached DANGER_LEVEL
    gen_mean_avail: float           # mean generation availability over the trace (0..1)
    gen_trips: int                  # number of distinct unit trips
    region_impact: bool             # the red/green verdict
    verdict: str                    # one-line human verdict
    color: str = field(default="")  # "red" / "green" for the panel


def _generation_from_level(level: List[float]):
    """Derive the hydro unit's output (% nameplate) and state from the level
    trace, using the latching high-high trip with hysteresis described above.

    A SPILL is treated as a terminal incident, not a transient: once the
    reservoir overtops, the station is lost for the rest of the event and does
    NOT re-dispatch even as the level later drains. A plain high-high trip
    (danger reached but no spill) is recoverable via the hysteresis reset. This
    is why an undefended overflow reads as sustained generation loss, while the
    defended dam's brief safety-relief cycling reads as recoverable disruption.
    """
    gen = []
    avail = []
    available = True
    spilled = False
    trips = 0
    for lv in level:
        if lv >= SPILL_LEVEL:
            spilled = True  # terminal: the station is lost for the event
        if spilled:
            available = False
        elif available and lv >= GEN_TRIP:
            available = False
            trips += 1
        elif (not available) and lv < GEN_RESET:
            available = True
        gen.append(GEN_NAMEPLATE if available else 0.0)
        avail.append(available)
    return gen, avail, trips


def derive(name: str, t: List[float], level: List[float]) -> Cascade:
    """Build the full Dam -> Generation -> Region cascade from a level trace."""
    if not level:
        raise ValueError("empty level trace for %r" % name)

    gen, avail, trips = _generation_from_level(level)
    peak = max(level)
    spilled = peak >= SPILL_LEVEL
    danger = peak >= DANGER_LEVEL
    gen_mean_avail = sum(1 for a in avail if a) / len(avail)

    region_impact = spilled  # the irreversible overflow is the regional event

    if region_impact:
        verdict = ("REGIONAL IMPACT: reservoir overflowed (peak %.1f%%) -> "
                   "downstream flood and generation lost (unit available only "
                   "%.0f%% of the window before the station went offline)."
                   % (peak, gen_mean_avail * 100.0))
        color = "red"
    else:
        lost = (1.0 - gen_mean_avail) * 100.0
        verdict = ("CONTAINED: no overflow (peak %.1f%%); regional supply "
                   "maintained. Generation was disrupted %.0f%% of the window "
                   "(%d unit trip%s) while the safety system held the dam."
                   % (peak, lost, trips, "" if trips == 1 else "s"))
        color = "green"

    return Cascade(name=name, t=t, level=level, gen=gen, gen_available=avail,
                   peak=peak, spilled=spilled, danger=danger,
                   gen_mean_avail=gen_mean_avail, gen_trips=trips,
                   region_impact=region_impact, verdict=verdict, color=color)


def load_trace(path: str):
    """Read a capture CSV (t,true_level,...) -> (name, t[], level[]).

    Accepts the data/ capture format written by impact/capture.py, and also a
    bounded-run high_dam.py CSV (t,level,reported,pump,gate) for convenience.
    """
    t: List[float] = []
    level: List[float] = []
    name = path
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        # pick the true-level column across the two known header styles
        cols = reader.fieldnames or []
        level_col = ("true_level" if "true_level" in cols
                     else "level" if "level" in cols else None)
        if level_col is None:
            raise ValueError("no level column in %s (headers: %s)" % (path, cols))
        for row in reader:
            if "name" in row and row["name"]:
                name = row["name"]
            t.append(float(row["t"]))
            level.append(float(row[level_col]))
    return name, t, level


def main() -> int:
    ap = argparse.ArgumentParser(description="Derive the consequence cascade "
                                             "from a captured level trace.")
    ap.add_argument("csv", help="capture CSV from impact/capture.py (or a dam CSV)")
    ap.add_argument("--name", default=None, help="override the scenario label")
    args = ap.parse_args()

    name, t, level = load_trace(args.csv)
    c = derive(args.name or name, t, level)

    print("=" * 70)
    print(" SIMPLIFIED CONSEQUENCE MODEL (threshold-derived) — %s" % c.name)
    print("=" * 70)
    print(" Dam        : peak %.1f%%  danger=%s  spill=%s  (%d samples)"
          % (c.peak, c.danger, c.spilled, len(c.level)))
    print(" Generation : mean availability %.0f%%   unit trips %d"
          % (c.gen_mean_avail * 100.0, c.gen_trips))
    print(" Region     : %s" % ("IMPACT" if c.region_impact else "contained"))
    print("-" * 70)
    print(" -> %s" % c.verdict)
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
