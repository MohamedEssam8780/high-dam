# MVP12 P1 — PROGRESS log
Branch `feature/mvp12-cross-zone-grid` (from `98ab085`). Baseline: 32/32 tests pass.

| # | UTC time | Task | Result | Next |
|---|---|---|---|---|
| 0 | 2026-12-07 | Phase 0 inspection + Phase 1 design → `00_INSPECTION.md`, `01_DESIGN.md`; ATT&CK v20.1 IDs checked (T0859/T0862 fetch refused → marked unverified) | docs only; suite 32/32 | MVP 1 grid model |
| 1 | 2026-12-07 | MVP1 grid model: `crosszone/grid.py` (aggregate supply/demand, priority shedding, invariants), real-signal adapter `generation_intervals`, `crosszone/consumer.py` (isolated consumer, protective state); `tests/test_mvp12_grid.py` (8) | suite 40/40 | MVP2 physical-only experiment |
| 2 | 2026-12-07 | MVP2 `crosszone/experiments.py` (real engine in-process, seeded ICs, P1 physical-only / N1 negative control / P2 HIGH+SIS); `tests/test_mvp12_physical.py` (3: all 7 proof points + negative control). Fixed: off-grid consumer was still counted as a grid load. Finding: P2 SIS prevents spill but A4's forced gate-shut stops the turbine → consumer still shuts down (honest). | suite 43/43 | MVP3 cross-zone trust |
| 3 | 2026-12-07 | MVP3 `crosszone/model.py` (zones, 3 dependency types, RemoteAccessRelationship, 5 policy configs, PolicyEngine) + `crosszone/campaign.py` (5-step campaign, monitor that never blocks, per-event ATT&CK v20.1) + `tests/test_mvp12_crosszone.py` (8) | suite 51/51 | MVP4 full experiments |
| 4 | 2026-12-07 | Dashboard: new tabs Cross-zone (#xzone) + Grid consequence (#gridc) — `templates/mvp12.html`, `static/mvp12.{css,js}`, read-only `/api/mvp12`; 3-line tab patch in dashboard.js. dataviz validator run (light+dark, Chromium) → `palette_validation.txt`. 8 headless-Chromium screenshots, 0 console errors; fixed after critique: label collisions, SVG text scaling, split heading, 390px overflow, 3.2:1 subtitle contrast | suite 51/51 | evidence docs + review |
