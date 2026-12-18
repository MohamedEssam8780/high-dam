# MVP14 — Architecture & attack visibility

**Where:** the existing **Architecture** tab (`#arch`, deep link `#arch/<scenario>`). As requested, an existing tab was
improved and the old content merged in, rather than a new page added. The old "Dam architecture" live Purdue drawing
is kept on the same page, below the new diagrams, labelled "Inside the dam: live Purdue view". The tab moved into the
"Recorded experiments" group, since its new top half is driven by recorded runs.

## Cyber path versus electrical path (the short explanation)
- **Cyber path** (violet): the only modeled trust relationship is RA-CORVANE-DAM. A request starts at the Corvane
  support workstation (VND-WS-01), crosses conduit **C-VND-DMZ** into the remote-access DMZ (jump host GW-RA-01), then
  conduit **C-DMZ-CTRL** into the dam control zone (EWS-01, HIS-01, HMI-01, PLC-01). These two conduits are the only
  places a cyber path can cross a boundary. **No conduit enters the Lowmarsh zone, the dam safety zone or the grid.**
  The one recorded attempt toward Lowmarsh (the shared-vendor probe) ends at its boundary with "no path".
- **Electrical path** (aqua): the dam generator G1 feeds TL-W1 into the REGION WEST backbone (plus an 8 MW import on
  TL-W2), then substations SS-W1 and SS-W2, then the loads. Lowmarsh, a petroleum facility, sits on SS-W2. This is a
  physical dependency (PHY-WEST-LOWMARSH): it carries electricity, never access.
- **Why Lowmarsh can shut down with zero cyber reach:** the cyber path can reach the dam PLC. A PLC write
  (A4, unauthorized PLC parameter write, T0836) closes the gate and generation falls to 0 MW. The grid then sheds load
  by priority and Lowmarsh's supply drops below 90 %. Nothing on the cyber side ever touches Lowmarsh.
- **Does a petroleum cyber path exist in this model?** No. Lowmarsh is a separate OT environment with one modeled
  asset (LOW-PCS-01) and 0 conduits. A vendor relationship to Lowmarsh appears only as a box marked **"Not modeled
  (proposed only)"**: no line, no event.
- **The modeled weakness** is a *policy* assumption: permissive vendor access lets the vendor identity reach 4
  control-zone assets with write rights and no approval, while the minimum maintenance scope (least privilege) is a
  historian read. The campaign assumes the vendor session is abused with its own valid account (T0859). **No software
  vulnerability or CVE is modeled.**

## What is on the page (all driven by data)
| Part | Source |
|---|---|
| Zones, assets, conduits, dependencies, policy configs | `/api/topology` (new, read-only, generated from `crosszone/model.py` + grid config) |
| Request edges, decisions, reasons, times, ATT&CK tags | recorded campaign events of the selected run (`/api/mvp12`) |
| Generator MW, available supply, delivered and unavailable MW per load, Lowmarsh state | recorded grid steps and consumer states |
| Six answers (the Definition of Done questions), 9-step walkthrough, transitions table, weakness note | computed from the above per run and step |
| Selected-element panel (role, zone, connections, recorded events) | topology + run |
Controls: scenario, seed, Play, Pause, Step back, Step forward, a time slider, and clicking a walkthrough step to jump to
it. Energy lines animate only where the run delivers power; with reduced motion they stay still.

## Screens
- before: `screens/before/arch_1440.png`, `arch_390.png`, `xzone-S1_1440.png`
- after: `screens/after/arch-S1_1440.png` (Permissive), `arch-S4_1440.png` (Least privilege), `arch-P1_1440.png`
  (Physical only), `arch-S2_1440_dark.png`, `arch-P2_1440_dark.png`, `arch-S1_390.png`. 0 console errors in all.

## Verification (exact commands, raw results)
- `venv/bin/python tests/run_all.py` → **67 passed, 0 failed** (`unit_results.txt`). This includes 2 new
  `/api/topology` tests: it equals the model, and no conduit or cyber dependency reaches Lowmarsh, the SIS or the grid.
- `venv/bin/python tests/ui/ui_smoke.py --url http://127.0.0.1:8091` → **255 passed, 0 failed** (`ui_smoke_results.txt`).
  The 79 new checks cover, for 6 scenarios: conduits drawn equal the model's conduits; every drawn asset is in the
  model; exactly one edge per recorded event and none invented; any edge toward Lowmarsh is the recorded no-path attempt
  and uses no conduit; the "No configured cyber path" and "Not modeled" labels are shown; 9 walkthrough steps; 6
  answers; the Lowmarsh feeder animates only when power is delivered; generator MW equals the recorded step. Also:
  S1 PLC reached, S4 PLC denied, P1 no edges, step controls, asset selection by mouse and keyboard, walkthrough jump,
  and the live Purdue view still present. The full-site regression covers every tab in light and dark, at 1440 and
  390 px, with 0 console errors and no horizontal overflow.
- `venv/bin/python crosszone/experiments.py` → **0** files changed in `evidence/MVP12` (results byte-identical).
- `git diff c4ec4b4 -- high_dam.py grand_dam.py attacker defense crosszone data impact metrics evidence/MVP12 dashboard/attack_scenario.py`
  → empty. Backend change: one additive read-only route in `dashboard/app.py` (+30 lines).
- Colour: no new colours. The page reuses the validated cyber/energy role tokens and the reserved alarm red.

## Limits
- The cyber diagram's coordinates are a layout map in the frontend. If a new asset is added to the model, the test
  still lists it, but it is not drawn until a position is added.
- The grid is an aggregate balance: lines show *available* power, feeders show *delivered* power; no per-line flow.
- MVP13.1 behaviour of the Propagation experiment page is unchanged; its tests still pass.
