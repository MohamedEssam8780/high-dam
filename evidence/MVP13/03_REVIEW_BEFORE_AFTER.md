# MVP13 — Whole-site review: before vs after

Screens: `screens/before/<view>_<width>.png` (6 tabs, 1440 + 390) and `screens/after/` (22 shots: every
view at 1440 light, 6 at 1440 dark, 6 at 390, plus 5 experiment states). All captured live from the
running testbed in headless Chromium; 0 console errors in every after-shot.

## The two-minute test (success criterion), as an unfamiliar evaluator would meet it
| Second | What they see now | Before |
|---|---|---|
| 0–20 | **Overview** title says what the lab is about: a dam, its grid and a fuel facility, and what crosses from cyber to physical. The site drawing shows all three as engineering drawings: dam cross-section with a generator, a single-line grid (transformer, towers, substations, lit districts), and Lowmarsh as a P&ID (two fuel tanks, processing column, pump, controller). | "nominal — no active attack" and two percentages |
| 20–45 | "How to read the drawing", four sentences: vendor access (violet), electricity (aqua), Lowmarsh shares the vendor but has no network link, the question. Live HIGH vs GRAND chips. | Nothing explained the purpose |
| 45–90 | **Findings ledger**: six numbered claims, each with its measured number and a link that opens the evidence (`Step through it`, `Compare defenses`, `See the scorecard`). | Findings only in a paragraph on tab 4, and in the report |
| 90–120 | **Detect / prevent / mitigate / recover** matrix: which control did what, with the number for each. | Not shown anywhere |
| then | One click to **Propagation experiment**, opened on the cited run: press Play and watch the vendor path stop at the conduit (segmented) or reach the PLC (permissive), generation fall, districts go dark in priority order, and Lowmarsh trip with "Cyber reach so far: 0". | Two abstract tabs, the facility a grey box |

## Section-by-section changes
| Section | After | Evidence |
|---|---|---|
| Navigation | Grouped by reading order: Start here, Recorded experiments, Live testbed. Live banner and attack strip only on live pages. | `screens/after/overview_1440.png` |
| Overview (new) | Site drawing, how to read, live chips, findings ledger, role matrix | `overview_1440(.png/_dark.png)`, `overview_390.png` |
| Propagation experiment (merged) | Drawing driven by a recorded run per 10 s step, scrubber + Play, synced events, chart cursor, load table, reach comparison (click a row to open it) | `xzone-S1/S2/P1/P2/N1_1440.png`, `xzone-P2_1440_dark.png`, `xzone-S4_390.png` |
| Defense evidence | Three-sentence banner, scorecard full width (no clipping), sentence case, 12 px minimum | `redblue_1440(.png/_dark.png)`, `redblue_390.png` |
| Live operations | One canonical Operator view and SOC view comparison; the duplicate per-dam panel is gone; trends have a scale caption | `ops_1440(.png/_dark.png)` |
| Dam architecture | Sentence case; colours from tokens, so dark mode works | `arch_1440(.png/_dark.png)` |
| Live grid impact | Labels legible (≥ 11 px rendered), energy colours (lit vs dark districts) matching the site drawing, note explaining the live threshold model vs the supply-and-demand model | `grid_1440(.png/_dark.png)` |

## Critique against the frontend-design skill's generic tells
- Cream and terracotta, neon on black, broadsheet hairlines: not used. The ISA-101 grey yard stays, and colour is spent on one idea, cyber vs energy.
- Identical rounded cards with soft shadows: the new pages use a drawing, a ledger, a matrix and a timeline, not a card grid. Shadows are off in dark mode.
- ALL-CAPS eyebrows, middle-dot meta strings, monospace decoration, "→" on buttons: removed from headings and new UI. Two exceptions are deliberate. Upper case stays for ISA-101 alarm annunciation (DANGER, SPILL, TRIPPED, ATTACK ACTIVE). The live attack strip still joins its meta fields with middle dots (data, live-only).
- Numbered markers: used only where the content is a sequence or an argument (the campaign steps; findings cited by number).
- Motion: no decorative motion. Play is user-triggered. With reduced motion, no animation runs on the Overview (UI test).

## Remaining weaknesses (honest)
- The live grid map is still a busy, legacy layout. It is now legible and consistent, but not redrawn as a single-line diagram (it keeps its existing live functionality: clickable districts, flood layer).
- The live map names a district "Fennick" in its LOWER EAST service, and the recorded model has a "Fennick residential district" in REGION WEST. They are separate fictional models; the recorded names are part of the committed results and were not renamed (W1 forbids changing results).
- The site drawing's reservoir is schematic: recorded runs do not carry the level series, so the experiment view shows state text instead of a level.
