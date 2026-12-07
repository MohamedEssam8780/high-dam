# MVP12 P1 — Phase 0 Inspection Report

Date: 2026-12-07. Scope: MVP12 P1 (Cross-Zone Security & Grid Consequence Modeling).

## Repository state at start
- Branch at start: `feature/premium-industrial-dashboard-redesign` (HEAD `98ab085`), working tree clean.
- Work branch created: `feature/mvp12-cross-zone-grid` (from `98ab085`).
- Baseline suite: `venv/bin/python tests/run_all.py` → **32 passed, 0 failed** (Measured).
- CI: `.github/workflows/ci.yml` runs `python tests/run_all.py` on push/PR to `main`.

## Naming collision (recorded, safe reading taken)
`CLAUDE.md` already contains a section "MVP 12 — dashboard visual redesign (presentation
layer only)" and commits tagged `redesign(mvp12)`. The work order also calls this work
"MVP12". Safe reading: this work is **MVP12 P1 — Cross-Zone & Grid Consequence**, evidence
goes to `evidence/MVP12/` as instructed, and the earlier redesign stays as-is (it is the
visual baseline this work extends, §11).

## Generation signal (traced in code)
- `high_dam.py` `Dam.tick()` computes `gen_mw = ρ·g·Q_turbine·H·η / 1e6` while
  `generating = level < DANGER (90 %) and not spilled`; publishes reg 11 (MW×10) and
  appends to `Dam.gen_hist` (one sample per tick).
- `Q_turbine = min(gate_outflow, TURBINE_CAP_PCT)` → the turbine only runs while the
  spillway gate is releasing. Under the bang-bang PLC the gate is closed during FILL, so the
  instantaneous signal alternates **0 MW / ~100 MW** (Measured, probe below).
- Probe (`dt=0.1`, 1200 ticks, start 55 %, river_amp 0):
  normal → mean 37.2 MW, max 100.9, 602/1200 ticks at 0 MW; 30-s window means 34.7/41.2/38.5/34.3 MW.
  A4-emulated on an undefended dam from tick 300 → 30-s means 34.7 / 0.0 / 0.0 / 0.0 MW, spilled (Measured).
- Consequence: feeding instantaneous MW to a grid model would shed load every FILL half-cycle.
  The dashboard already uses a 30-s delivered average (`gen_mw_avg`). **Integration point:**
  an additive adapter that converts `Dam.gen_hist` into a per-dispatch-interval mean MW
  (energy-equivalent). No change to the dam.

## Existing grid-impact code
- `impact/consequence.py` — "Simplified Consequence Model": latching trip on level, region
  impacted on SPILL. Threshold-based, no supply/demand. Kept untouched.
- `dashboard/app.py` `_derive` + `dashboard.js` Grid Impact tab (Leaflet, REGION WEST served by
  GRAND, REGION EAST by HIGH, invented districts). Kept untouched; MVP12 adds a separate model.

## Zones (reused from STANDARDS.md §3)
Control zone (L0–L2, Modbus conduit :5020), Safety zone (isolated SIS conduit :5021),
Monitoring/SOC zone (L3). No enterprise/DMZ/vendor zone exists → MVP12 adds the minimum:
a third-party vendor zone, a remote-access DMZ (L3.5), a grid zone (physical only) and one
isolated industrial-consumer zone.

## Event / attribution schemas
- `dashboard/app.py` `STATE["events"]` per-event attribution (scenario, attack_id,
  technique_id, detector, dam, latency, timestamp) — MVP12 campaign events follow the same
  per-event principle but live in their own records (no change to app.py's attribution).

## In-process engine harness
`Dam(..., port=0).start(listen=False)` + `_write_regs` emulation (used by
`tests/test_attack_regression.py`) runs the real engine with no sockets → MVP12 experiments
use exactly this, so every generation value is produced by the unmodified dam physics.

## Historical data (must stay untouched)
`data/mvp8_*` (90 matrix trials) + `data/mvp11_ablation*` (70 trials) = the 160-trial
evaluation. MVP12 writes only under `evidence/MVP12/`.

## Smallest additive integration points
1. New package `crosszone/` (grid model, consumer, dependency/policy model, campaign, experiments).
2. New tests `tests/test_mvp12_*.py` (picked up automatically by `tests/run_all.py`).
3. Dashboard: one new read-only endpoint serving recorded MVP12 records + new tab(s); existing
   tabs untouched.
