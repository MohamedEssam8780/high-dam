# D1 — Physical model: a gated hydro dam (Purdue component map + register map)

*Deliverable D1 made the simulated dam physically recognizable to a control
engineer — additively, without rebuilding what works. The A/B design, the
meanings of registers 0–6, the four attacks, and the three defenses are all
unchanged; everything new is read-only field telemetry or a derived
engineering/generation layer. Generic, fictional, isolated educational testbed.*

---

## 1. What changed (and what deliberately did not)

**Reframed (same numbers, truer meaning).**
- The always-present baseline inflow (`BASE_INFLOW`, 0.30 %/tick) is now the
  **river / catchment inflow** that fills the reservoir, and in live runs it is
  gently **variable** (`--river-var`, a slow bounded drift around the nominal).
  Control acts on **outflow** — the spillway gate — exactly as a real gated dam:
  *level rises when inflow > outflow.* ([high_dam.py](high_dam.py) `DamPhysics`.)
- The `pump` (reg 1) is retained as a **secondary actuator** (an auxiliary /
  recirculation inflow) rather than removed. This is a deliberate *reuse*
  decision: `attacker/attack3_stealth_drift.py` (`gate_for_drift`) and
  `defense/physics_detector.py` both read `BASE_INFLOW`/`PUMP_RATE`/`GATE_RATE`
  as the known plant model, so keeping them keeps the attacks and the detector
  valid unchanged.

**Added (additive, read-only / derived — never alters the water balance).**
- A **turbine → generation** loop: generation (MW) from turbine discharge × head
  within the operating band; it **trips to 0 on loss of control (≥ DANGER) or a
  spill**. (Feeds the later geographic/impact map.)
- **Engineering units** alongside %: reservoir **elevation (m)** via a stage
  curve, and **flows (m³/s)** for river inflow / turbine / total outflow.
- Real **field signals**: spillway **gate position feedback** (actual % open,
  distinct from the command) and **limit switches** (fully-open / fully-closed).

**Unchanged (hard constraints honored).**
- Registers **0–6 keep their exact meanings**; new signals use registers 7–13.
- The **water balance is identical** to the original model when the river is
  constant (`--river-var 0`): the turbine/generation/engineering layer is purely
  *derived* from the level/flow the sim already computes.
- `defense/sweep_drift.py` builds `DamPhysics()` with the default (constant)
  inflow, so its published detection boundary (~3.33 %/s) is unaffected.
- The dashboard was **not** touched (that is D3–D6).

---

## 2. Extended register map (control context `:5020`)

Registers **0–6 are unchanged** (meanings, scaling, attack surface). Registers
**7–13 are new, read-only measured field signals + engineering units**; attacks
never write them.

| reg | meaning | units / scaling | role | status |
|----:|---------|-----------------|------|--------|
| 0 | TRUE level | % ×10 | ground truth (physics); defenders & SIS read this | unchanged |
| 1 | pump | 0/1 | **secondary** actuator (auxiliary inflow) | unchanged* |
| 2 | spillway gate command | 0–100 % | the **controlled variable** (outflow) | unchanged |
| 3 | setpoint_low | % ×10 | control parameter (falsifiable) | unchanged |
| 4 | setpoint_high | % ×10 | control parameter (falsifiable) | unchanged |
| 5 | reported/HMI level | % ×10 | operator view — **falsifiable** (A2/A3) | unchanged |
| 6 | safety_inhibit | 0/1 | PLC software-trip enable — **defeatable** (A4) | unchanged |
| **7** | river / catchment inflow | m³/s ×10 | measured natural inflow (variable) | **new** |
| **8** | gate position feedback | % (0–100) | **actual** spillway position (field) | **new** |
| **9** | gate limit switches | bitfield | bit0 = fully-CLOSED, bit1 = fully-OPEN | **new** |
| **10** | turbine discharge | m³/s ×10 | flow through the turbine (generating) | **new** |
| **11** | generation | MW ×10 | generator output (0 when tripped) | **new** |
| **12** | reservoir elevation | m ×10 | engineering unit (stage curve) | **new** |
| **13** | total outflow | m³/s ×10 | spillway + turbine (+ relief) | **new** |
| **16** | danger alarm | 0/1 | high-high alarm annunciator; Attack 5 (T0878) suppresses it | **F1** |

\* reg 1's *meaning* in the map is unchanged ("pump 0/1") and its physical effect
(auxiliary inflow) is unchanged; only its narrative role is clarified as a
secondary actuator behind the river inflow.

Safety channel (`127.0.0.1:5021`, isolated) is unchanged: `S0` true level → SIS,
`S1` SIS trip. Thresholds: band 30–80 %, DANGER 90 %, SPILL 99 %.

Engineering mapping constants ([high_dam.py](high_dam.py)): elevation 100 m (0 %)
→ 150 m (crest, 100 %); tailwater 92 m; flow scale 40 (%/s → m³/s, so nominal
river ≈ 120 m³/s); turbine capacity 0.60 %/tick; generation `P = ρ·g·Q·H·η`
(ρ=1000, g=9.81, η=0.9) → ~0–100 MW across the band.

> The generation MW above is a **real hydropower equation**. The separate
> downstream **Dam → Generation → Region** cascade in `impact/consequence.py`
> (and the dashboard Grid Impact map) is a **Simplified Consequence Model**:
> threshold-derived (unit trips at DANGER, region impacted on SPILL), not a
> power-flow, dispatch or flood-routing model. It shows direction and severity
> of consequence from real data, not a quantitative grid solution.

---

## 3. Purdue component map

How each component sits in the Purdue Enterprise Reference Architecture / ISA-95
levels (this is the structure IEC 62443 zones later build on — see ROADMAP MVP 11).

```
 Level 2  SUPERVISORY / SCADA · HMI
   - Operator HMI (reads reg 5, the reported level)                 [high_dam.py HMI]
   - SIS logic / interlock controller (isolated safety zone)        [defense/sis.py]
   - (SOC / dashboard sits above at L3 — not part of D1)

 Level 1  CONTROL
   - PLC: bang-bang level control (pump/gate), setpoints reg 3/4    [high_dam.py PLC]
   - PLC software safety trip (reg 6, BPCS interlock — defeatable)  [high_dam.py tick()]

 Level 0  FIELD / PROCESS  (sensors, actuators, process)
   - Reservoir / tank (the process, true level reg 0)              [DamPhysics]
   - River / catchment intake (inflow, reg 7)                       [DamPhysics river]
   - Auxiliary pump (actuator, reg 1)
   - Spillway gate (final control element; command reg 2,          [DamPhysics gate]
     position feedback reg 8, limit switches reg 9)
   - Turbine + generator (reg 10 flow, reg 11 MW)                   [tick() generation]
   - Level / elevation sensor (reg 0 / reg 12)
   - Emergency relief / spillway (safety final element)             [EMERGENCY_DRAIN]
```

The **independent SIS** spans its own isolated safety path: an L0 true-level
sensor feed + L1/L2 trip logic on the loopback safety channel (`:5021`),
deliberately **separate** from the control-network PLC — the BPCS-vs-SIS
separation the project's results turn on.

---

## 4. How this maps to a real gated-hydro dam

- A real reservoir is filled by its **river / catchment** (variable with weather
  and season) and emptied through **spillway gates** and **turbines**. Operators
  hold the reservoir in a band by **modulating the gates** (outflow); they cannot
  control the river (inflow). Our model now does exactly this: variable river
  inflow fills the tank; the PLC opens the gate to drain and shuts it to let the
  reservoir refill. Level rises whenever inflow exceeds outflow.
- **Controlled release passes through the turbines to generate**, up to turbine
  capacity; excess goes over the spillway. **Head** (reservoir elevation minus
  tailwater) sets the power, so `P = ρ·g·Q·H·η`. When the process loses control
  (danger level) or overtops (spill), **generation trips** — the operational
  consequence a SOC and a regional operator care about.
- Real field devices expose **position feedback and limit switches** on the
  gate, not just a command — so SCADA can tell the commanded position from the
  achieved one. We now publish both (reg 2 command vs reg 8 feedback, reg 9
  limit switches), which is also why a forced-shut gate under attack asserts the
  "fully-closed" limit switch — a real, observable field signal.
- **Engineering units** (metres, m³/s, MW) are what a control engineer actually
  reads on an HMI; the lab now carries them alongside the normalized 0–100 %.

What is still intentionally abstract (honest scope): the stage curve, flow
scale, and turbine capacity are plausible but not calibrated to any real
structure; there is no permanent-damage or flood physics after a spill (a spill
remains an incident flag, as in `REPORT.md` §7); one reservoir, one gate, one
unit.

---

## 5. Reproduce

```bash
# live defended dam — now prints ELEV (m) + GEN (MW) alongside level
venv/bin/python high_dam.py                 # control :5020 + SIS :5021
venv/bin/python defense/sis.py --port 5021

# bounded run -> PNG + CSV (CSV now carries elev_m, river_m3s, turbine_m3s, gen_mw)
venv/bin/python high_dam.py --steps 700 --dt 0.01
venv/bin/python high_dam.py --steps 700 --river-var 0   # constant inflow (old balance)

# inspect the new field/engineering registers over Modbus
venv/bin/python - <<'PY'
from pymodbus.client import ModbusTcpClient
c=ModbusTcpClient("127.0.0.1",port=5020); c.connect()
r=c.read_holding_registers(address=0,count=14,device_id=1).registers
print("true%%=%.1f gate_cmd=%d | river=%.1f m3/s gate_fb=%d limits=%d "
      "turb=%.1f m3/s gen=%.1f MW elev=%.1f m outflow=%.1f m3/s"
      %(r[0]/10,r[2],r[7]/10,r[8],r[9],r[10]/10,r[11]/10,r[12]/10,r[13]/10))
PY

# full regression (all 4 attacks x {GRAND,HIGH} x N=10 + FP cell) — regenerates data/mvp8_*
sudo venv/bin/python metrics/run_trials.py --trials 10 --fresh
venv/bin/python metrics/aggregate.py
venv/bin/python metrics/navigator_layer.py
```

---

## 6. Regression results

The realism change left the control dynamics, the four attacks, and the three
defenses working; the detection story is unchanged. Headline cells from the
re-run N=10 harness (real runs; full table in `data/mvp8_results.csv`):

- Normal control still **oscillates in band** (~29–81 %), generation pulses
  0–~100 MW on controlled release and is 0 while filling.
- **HIGH DAM detection remains 100 %** on all four attacks (IDS sub-second,
  Physics Detector within a few seconds); **0 % false positives** on normal ops.
- **A1–A3**: impact still capped ~90–91 % on **both** dams by the BPCS trip.
- **A4**: **GRAND DAM still spills (100 %)**, **HIGH DAM still holds (~91 %, 0 %
  spill)** via the independent SIS.

The committed dataset `data/mvp8_*` was regenerated from these real runs
(the model now varies river inflow, so the numbers are re-measured, not reused);
`defense/sweep_drift.py`'s detection boundary is model-intrinsic and unchanged.
