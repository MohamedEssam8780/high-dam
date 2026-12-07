# MVP12 P1 — PROGRESS log
Branch `feature/mvp12-cross-zone-grid` (from `98ab085`). Baseline: 32/32 tests pass.

| # | UTC time | Task | Result | Next |
|---|---|---|---|---|
| 0 | 2026-12-07 | Phase 0 inspection + Phase 1 design → `00_INSPECTION.md`, `01_DESIGN.md`; ATT&CK v20.1 IDs checked (T0859/T0862 fetch refused → marked unverified) | docs only; suite 32/32 | MVP 1 grid model |
| 1 | 2026-12-07 | MVP1 grid model: `crosszone/grid.py` (aggregate supply/demand, priority shedding, invariants), real-signal adapter `generation_intervals`, `crosszone/consumer.py` (isolated consumer, protective state); `tests/test_mvp12_grid.py` (8) | suite 40/40 | MVP2 physical-only experiment |
| 2 | 2026-12-07 | MVP2 `crosszone/experiments.py` (real engine in-process, seeded ICs, P1 physical-only / N1 negative control / P2 HIGH+SIS); `tests/test_mvp12_physical.py` (3: all 7 proof points + negative control). Fixed: off-grid consumer was still counted as a grid load. Finding: P2 SIS prevents spill but A4's forced gate-shut stops the turbine → consumer still shuts down (honest). | suite 43/43 | MVP3 cross-zone trust |
| 3 | 2026-12-07 | MVP3 `crosszone/model.py` (zones, 3 dependency types, RemoteAccessRelationship, 5 policy configs, PolicyEngine) + `crosszone/campaign.py` (5-step campaign, monitor that never blocks, per-event ATT&CK v20.1) + `tests/test_mvp12_crosszone.py` (8) | suite 51/51 | MVP4 full experiments |
| 4 | 2026-12-07 | Dashboard: new tabs Cross-zone (#xzone) + Grid consequence (#gridc) — `templates/mvp12.html`, `static/mvp12.{css,js}`, read-only `/api/mvp12`; 3-line tab patch in dashboard.js. dataviz validator run (light+dark, Chromium) → `palette_validation.txt`. 8 headless-Chromium screenshots, 0 console errors; fixed after critique: label collisions, SVG text scaling, split heading, 390px overflow, 3.2:1 subtitle contrast | suite 51/51 | evidence docs + review |
| 5 | 2026-12-07 | Per-event real-world analogues (§14) on campaign ATT&CK tags; `tests/test_mvp12_api.py` (3: summary == raw runs, /api/mvp12); screenshots + metrics.csv un-ignored; baseline diff vs 98ab085 for data/ engine/ attacker/ defense/ impact/ metrics/ figures/ old tests = **empty** | suite 54/54 | security review |
| 6 | 2026-12-07 | Security self-review (securitymaxxing:diff) → `SECURITY_REVIEW.md`: safe to merge, 1 informational finding (unescaped numeric fields) fixed | suite 54/54, 8 screenshots 0 errors | evidence docs |
| 7 | 2026-12-07 | Evidence README; README/REPORT §5.5 + §14 analogues; CLAUDE.md entry (after verification). Reproducibility: full re-run of 80 runs → **0 files changed** (byte-identical) | suite 54/54 | — |

## Final report (P1)
- **Implemented:** grid model + adapter + isolated consumer (MVP1); physical-only experiment + negative control + HIGH/SIS variant (MVP2); cross-zone model, 5 policy configs, campaign, per-event ATT&CK + analogues (MVP3); 8×10 comparative runs, reach-by-defense chart + grid views, palette validation, screenshots (MVP4).
- **Verified:** `venv/bin/python tests/run_all.py` → 54 passed / 0 failed (32 baseline + 22 new). `venv/bin/python crosszone/experiments.py` → 80 runs, byte-identical on re-run. 8 headless-Chromium screenshots, 0 console errors. dataviz validator pass (light: relief → labels + table; dark: full pass).
- **Baseline:** `git diff 98ab085` over data/, high_dam.py, grand_dam.py, attacker/, defense/, impact/, metrics/, figures/, pre-existing tests → empty. 160-trial dataset untouched. Existing dashboard: 7-line additive patch (tab list + hook) + 1 include + 1 route.
- **Measured vs assumed:** see README §4/§8 (grid limits, adapter window, trip ratio, monitor rules = Configured/Assumed; every result value = Measured from runs/).
- **Not done / open:** T0859 not re-verified (fetch refused); dark mode only on the MVP12 views; Red-vs-Blue scorecard (legacy tab) not tagged with the new analogues (they live in the campaign events, Cross-zone timeline and README/REPORT); offshore oil = future work; D8 two-VM still pending; CI not run remotely (no push).
- **Note:** an earlier testbed (`run_dashboard.py` :8080, demo mode) was already running when this session began. It was left untouched; the :8091 screenshots show its live banner because both tail `dashboard/_run/`.
- **Next:** review the branch, then merge/push when you choose (nothing pushed).
