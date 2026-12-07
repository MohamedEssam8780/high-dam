# MVP14 — PROGRESS log
Branch `feature/mvp14-architecture` (from MVP13.1 head `c4ec4b4`). Baseline: unit 65/65, UI 174/174.

| # | Task | Result | Next |
|---|---|---|---|
| 0 | Inspection `00_INSPECTION.md`; before screenshots `screens/before/` (arch 1440/390, xzone S1) | docs | topology endpoint |
| 1 | Read-only `/api/topology` generated from `crosszone/model.py` + grid config; `tests/test_mvp14_topology.py` (2: equals the model; no conduit/cyber dependency into Lowmarsh/SIS/grid; Lowmarsh has only LOW-PCS-01) | unit 67/67 | page |
| 2 | Architecture tab rebuilt as "Architecture & attack visibility" (`templates/archview.html`, `static/archview.js`, CSS in `site.css`): cyber diagram from `/api/topology` + recorded events, energy diagram from recorded steps, 9-step walkthrough, six answers, transitions table, selected-element panel, Play/Step; live Purdue view kept below | 0 console errors | critique |
| 3 | Two critique passes: long model names collided → short display names (IDs kept); conduit labels moved; transitions table moved under the cyber diagram; energy z-order, label anchor, import join fixed | screenshots | tests |
| 4 | Tests: 79 new UI checks (all drawn elements backed by model/run) + full regression; one ordering artefact in the focus check fixed | UI 255/255, unit 67/67, recorded runs byte-identical | docs |
