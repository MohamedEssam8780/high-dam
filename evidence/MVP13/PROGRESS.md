# MVP13 — PROGRESS log
Branch `feature/mvp13-communicate-science` (from MVP12 P1 head `3f638c4`). Baseline: 54/54 tests.

| # | Task | Result | Next |
|---|---|---|---|
| 0 | Phase 0: before screenshots, all 6 tabs × 1440/390 (`screens/before/`, 0 console errors); UI/UX audit `01_UI_AUDIT.md` | docs | design system |
| 1 | Phase 1: visual direction, design system, IA, page plan `02_DESIGN_SYSTEM_IA_PLAN.md` | docs | implement |
| 2 | Global role tokens (`--cyber`, `--energy`, …) + selected dark palette for the whole site (theme switch in top bar, applied pre-paint); grouped nav in reading order (Start here / Recorded experiments / Live testbed); live-only banner + attack strip hidden on recorded pages; router supports `#view/arg` and `#gridc` alias | 54/54; 0 console errors | site drawing |
| 3 | Shared site drawing `static/site.js` (zones, vendor cyber path, single-line grid, P&ID fuel facility) + new **Overview** (`#overview`, default): drawing, how-to-read, live dam chips, findings ledger (6 rows, all numbers computed from `/api/mvp8` + `/api/mvp12`), detect/prevent/mitigate/recover matrix | screenshots 1440/390 light+dark, 0 errors; 2 critique passes fixed label collisions, a per-line-flow implication (backbone now energised whenever supply exists — the model is aggregate), nav collapse at 390 px, mobile overflow | experiment page |
| 4 | **Propagation experiment** (`#xzone`, merges Cross-zone + Grid consequence): scenario picker, drawing driven by the recorded run at a step, Play/scrubber, synced event list, chart cursor (click to move), load table, reach chart (click a row to open it) | 0 errors, all 6 views 390 px with no horizontal overflow | legacy pages |
| 5 | Legacy pages into one system: sentence case for headings (alarm states stay upper case per ISA-101), no tracked eyebrows, 12 px minimum; Defense evidence banner rewritten to 3 sentences from the same numbers, scorecard full-width below 1600 px (Plant outcome no longer clipped); Live operations: per-dam duplicate true/reported panel removed (Operator vs SOC strip is the canonical comparison), trends get a scale caption + gridlines; Live grid impact: labels ≥ 11 px rendered, light halos, colliding decorative captions hidden, model note + link to the supply/demand model, energy colours instead of green; dark mode tokenised for the architecture drawing (`AC` reads tokens) and 61 hard-coded map colours | 54/54; 0 console errors on all 6 views light+dark | whole-site review |
| 6 | Whole-site review: 22 after-shots (0 console errors), `03_REVIEW_BEFORE_AFTER.md`; UI interaction test `tests/ui/ui_smoke.py` → 133 passed, 0 failed; dataviz validator 4/4 surfaces pass (`palette_validation.txt`); scorecard headers sentence case; backend/physics/results diff since phase 1: none | unit 54 passed, 0 failed | W2 |
| 7 | W2.1 grid algorithm: optional per-substation limits (default None; original code path untouched), refined priority invariant, `W2_1_GRID_ALGORITHM.md`; `tests/test_mvp12_grid_edges.py` (8: gen>demand, gen<demand, transfer<gen, substation short, substation vs other class, total loss, non-binding = uncapped, invalid) | 62/62; re-run of 80 recorded runs → 0 files changed | pre-registration |
| 8 | W2.2 pre-registration written and committed BEFORE the confirmatory run: `PREREGISTRATION.json` (hypotheses A, B, B-control, C; per-scenario directional expectations; exploratory-informed ones flagged) | docs | confirmatory run |
| 9 | W2.2 confirmatory run `crosszone/prereg_check.py` → `confirmatory/results.{md,json}`, `run_log.txt`: **8/8 scenarios PASS** every pre-registered check in 10/10 seeds; run files byte-identical to MVP12 (80/80, hash manifest) so the value is the locked definition, not new sampling | 62/62 | W2.3-5 docs |
| 10 | W2.3 RQ wording (independent safety controls = dam SIS-01; Lowmarsh has no SIS) in `evidence/MVP12/README.md`; W2.4 single cyber path + analogue does/does-not-prove table; W2.5 access definition, cyber/physical reach definitions, unserved-energy-by-priority-class indicator (no money), recovery decision → `W2_RIGOR_CLOSEOUT.md` | docs | final review |
| 11 | Code review (code-review skill): 3 important + 7 nits, all fixed (`CODE_REVIEW.md`), incl. a misleading S4 drawing; 3 new unit tests + 2 UI checks | unit 65/65, UI 135/135, recorded runs byte-identical, confirmatory 8/8 PASS (strict rule) | docs + final report |
| 12 | README dashboard section (grouped tabs, Dark switch, UI test command) and CLAUDE.md MVP13 entry, written after verification | unit 65/65, UI 135/135 | — |

## Final report (MVP13)
**What changed (W1, frontend only).** New default **Overview**: the whole fictional site as one engineering drawing
(vendor zone, DMZ, dam control and safety zones, dam + generator, single-line grid with towers, substations and lit
or dark districts, Lowmarsh as a P&ID fuel facility), how-to-read guide, live HIGH/GRAND chips, a 6-row findings
ledger and a detect/prevent/mitigate/recover matrix, all computed from `/api/mvp8` + `/api/mvp12`. **Propagation
experiment** merges the two MVP12 tabs: the same drawing driven by a recorded run per 10 s step (scrubber, Play,
synced events, chart cursor, load table, reach comparison). Grouped navigation in reading order; live banner/strip
only on live pages; site-wide selected dark palette; legacy tabs brought into one system (sentence case, ≥ 12 px,
unclipped scorecard, legible live map with the same energy colours, tokenised architecture colours).
**What changed (W2).** Documented allocation algorithm + optional substation limits + 11 grid edge tests;
pre-registration committed before a confirmatory run (8/8 PASS under the strict rule); RQ wording (SIS-01 = the
independent safety control; Lowmarsh has none); single cyber path + analogue does/does-not-prove table; reach,
business-impact (unserved MWh by priority class, no money) and recovery definitions.

**Exact commands and raw results (last run).**
- `venv/bin/python tests/run_all.py` → 65 passed, 0 failed (`unit_results.txt`)
- `venv/bin/python tests/ui/ui_smoke.py --url http://127.0.0.1:8091` → 135 passed, 0 failed (`ui_smoke_results.txt`)
- `venv/bin/python crosszone/prereg_check.py` → 8/8 scenarios PASS (`confirmatory/results.md`)
- `venv/bin/python crosszone/experiments.py` → 0 files changed in `evidence/MVP12` (byte-identical)
- dataviz validator, 4 surfaces (light/dark × panel/panel2) → all ok (`palette_validation.txt`)
- `git diff 3f638c4 -- dashboard/app.py dashboard/attack_scenario.py dashboard/run_dashboard.py high_dam.py grand_dam.py attacker defense data impact metrics figures` → empty

**Evidence:** `01_UI_AUDIT.md`, `02_DESIGN_SYSTEM_IA_PLAN.md`, `03_REVIEW_BEFORE_AFTER.md`, `screens/before/` (12),
`screens/after/` (23), `W2_1_GRID_ALGORITHM.md`, `PREREGISTRATION.json`, `confirmatory/`, `W2_RIGOR_CLOSEOUT.md`,
`CODE_REVIEW.md`, `palette_validation.txt`.

**Remaining risks.** Live grid map is legible but still a legacy layout; "Fennick" names a district in both the
live map and the recorded model (separate fictional models, not renamed because W1 forbids changing results);
the confirmatory run is deterministic, so it locks definitions rather than adding samples; the UI test needs a
running dashboard and is not in CI; dark mode switches by reload (SVG mimics read tokens at build); nothing pushed.
