# MVP13 — UI/UX audit of the whole dashboard (before)

Inspected live at 1440 px and 390 px, all six tabs, on the running testbed (both dams streaming,
demo attack loop active). Screenshots: `screens/before/<view>_<width>.png`. 0 console errors.

## What the project actually has that deserves emphasis (strongest features → findings)
| Feature / finding | Evidence source | Currently visible? |
|---|---|---|
| Two dams, one engine: HIGH (IDS + Physics Detector + Honeypot + Alarm monitor + independent SIS) vs GRAND (none) | live `/stream` | Yes (Overview), but as two long identical columns |
| Detection ≠ prevention: HIGH detects A1–A5 (IDS 100 %, PD 90–100 %), only the independent SIS prevents the A4 spill (GRAND 10/10 spill, HIGH 0/10) | `data/mvp8_results.json` | Only as a paragraph on Security analysis |
| Manipulation of view (true vs reported) | live reg 0 vs reg 5 | Yes, but shown 3 times on Overview (glance, Operator/SOC strip, per-dam "Sensor vs operator") |
| Early warning: honeypot sees recon ~22 s before the first write | live logs | Security analysis timeline — good, but low contrast |
| **Cyber vs physical propagation** (MVP12): the fuel facility shuts down with 0 cyber transitions; negative control 0/10 | `/api/mvp12` | Two abstract tabs; the facility is a grey box |
| Segmentation / least privilege prevent; monitoring only detects | `/api/mvp12` | Bar chart on Cross-zone, at the bottom |
| SIS bounds the duration of the grid consequence (P2 recovers 10/10) | `/api/mvp12` | Only by picking a scenario and reading the chart |

## Findings by criterion
**Information hierarchy.** The landing tab opens on "nominal — no active attack" and live percentages; nothing
says what the lab is, what the three physical systems are, or what was found. The headline research
result (cyber vs physical) lives on tab 5 of 6. The global spill banner and attack strip dominate every
page, including pages showing recorded results (they read as if the recorded data were live).

**Navigation.** Six peer tabs with no grouping or order of reading. Two grid views (Grid impact = live
threshold model; Grid consequence = recorded supply/demand model) carry similar names and no explanation
of how they differ. Cross-zone and Grid consequence share one scenario selector but are split across tabs.

**Tangibility.** The dam is drawn well (reservoir cross-section, Purdue mimic). The electrical system on
Grid impact is a map whose labels render at ~5–7 px (unreadable) and whose clusters/workstations are
static décor. The Lowmarsh fuel-processing facility is a labeled rectangle; nothing reads "petroleum".
Generation → transmission → substation → district never appears as a chain.

**Readability / density.** Security analysis: the scorecard's "Plant outcome" column is clipped at 1440 px;
headers are ALL-CAPS tracked eyebrows (RED · OFFENSE, SCORECARD · attack × defense layer); the banner is a
6-line paragraph. Architecture: uppercase titles on every box, 11 px grey notes on grey. Overview: the
ATT&CK coverage tiles carry state only in small text.

**Consistency.** Legacy tabs use uppercase titles and middle-dot meta strings; MVP12 tabs use sentence
case. Dark mode exists only on the two MVP12 tabs. Status colours: legacy grid map uses a green
(#65b985) for "powered", contradicting the system rule "no green for good".

**Charts.** Level trends on Overview are tiny sparklines without axes. Reach chart (MVP12) is correct
(validated palette, table view) but disconnected from the system picture. Grid consequence chart is good.

**Workflows.** "Follow a scenario" is not supported: there is no way to step through a recorded run and
see the system state change over time. The Attack console sits mid-page on the landing view.

**Accessibility.** Focus rings present on new tabs, partially on legacy controls; reduced motion is
respected; 390 px is usable but long (Overview ≈ 7 screens). Legacy grid labels fail legibility outright.

## Priorities
1. A landing page that explains the lab in one picture + measured findings (2-minute test).
2. One "Propagation experiment" page that joins the cyber path, the electrical chain and a tangible fuel
   facility, driven step-by-step by the recorded runs.
3. Make detection vs prevention vs mitigation vs recovery explicit, with the measured evidence for each.
4. Consistency pass on legacy tabs (case, eyebrows, clipped scorecard, unreadable grid labels, global dark).
