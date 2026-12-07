# MVP13 — PROGRESS log
Branch `feature/mvp13-communicate-science` (from MVP12 P1 head `3f638c4`). Baseline: 54/54 tests.

| # | Task | Result | Next |
|---|---|---|---|
| 0 | Phase 0: before screenshots, all 6 tabs × 1440/390 (`screens/before/`, 0 console errors); UI/UX audit `01_UI_AUDIT.md` | docs | design system |
| 1 | Phase 1: visual direction, design system, IA, page plan `02_DESIGN_SYSTEM_IA_PLAN.md` | docs | implement |
| 2 | Global role tokens (`--cyber`, `--energy`, …) + selected dark palette for the whole site (theme switch in top bar, applied pre-paint); grouped nav in reading order (Start here / Recorded experiments / Live testbed); live-only banner + attack strip hidden on recorded pages; router supports `#view/arg` and `#gridc` alias | 54/54; 0 console errors | site drawing |
| 3 | Shared site drawing `static/site.js` (zones, vendor cyber path, single-line grid, P&ID fuel facility) + new **Overview** (`#overview`, default): drawing, how-to-read, live dam chips, findings ledger (6 rows, all numbers computed from `/api/mvp8` + `/api/mvp12`), detect/prevent/mitigate/recover matrix | screenshots 1440/390 light+dark, 0 errors; 2 critique passes fixed label collisions, a per-line-flow implication (backbone now energised whenever supply exists — the model is aggregate), nav collapse at 390 px, mobile overflow | experiment page |
| 4 | **Propagation experiment** (`#xzone`, merges Cross-zone + Grid consequence): scenario picker, drawing driven by the recorded run at a step, Play/scrubber, synced event list, chart cursor (click to move), load table, reach chart (click a row to open it) | 0 errors, all 6 views 390 px with no horizontal overflow | legacy pages |
