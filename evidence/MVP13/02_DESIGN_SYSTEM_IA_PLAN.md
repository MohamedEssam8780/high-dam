# MVP13 — Visual direction, design system, information architecture, page plan

Written before any code (Phase 1). Constraint: frontend only — no backend, physics, detection or
result changes. Data sources allowed: live `/stream`, `/api/mvp8` (90-trial aggregate), `/api/mvp12`
(80 recorded propagation runs), and clearly labeled Configured constants already in the model.

## 1. Visual direction: "the control-room drawing set"
The subject is an operator's and an engineer's world: P&IDs, electrical single-line diagrams, Purdue
zone drawings, ISA-101 HMIs. The lab should read like a **drawing set for one fictional site** — the
same symbols an OT engineer would use — not like a SaaS dashboard.
- Physical things are drawn with **engineering symbols**: the dam as a cross-section (existing); the grid
  as a **single-line diagram** (generator ⊕~, step-up transformer ⧀ double circle, breakers ▫, bus bars,
  transmission towers along the line, feeders to districts); the fuel facility as a **P&ID mimic**
  (vertical storage tanks, centrifugal pump symbol, process column/heater, controller bubble).
- Zones are drawn as **dashed boundary envelopes** (IEC 62443 zone convention) with conduits as the only
  crossings.
- **One bold idea:** two link languages that never mix — **violet solid = simulated cyber path**,
  **aqua double line = energy (physical dependency)** — everywhere: on the system map, in legends, charts,
  tables and the timeline. Everything else stays ISA-101 quiet grey; red/amber only for alarm states.

Review against generic defaults (what I changed before coding):
- First instinct was a "KPI card row" of findings → replaced by a **findings ledger**: numbered rows (the
  findings are an ordered argument) with the claim, the measured number, n, and a link to the evidence view.
- First instinct for the grid was coloured region tiles (current map) → replaced by the single-line chain,
  which is what grid engineers actually draw and which shows *why* a district loses power.
- Considered a dark "SOC" theme as default (neon tell) → light ISA-101 stays default; dark is a selected
  palette for night shift, not neon.

## 2. Design system
**Type** (Barlow + Barlow Semi Condensed, vendored, tabular figures for numbers):
| Role | Size / weight |
|---|---|
| Page title | 26 px / 600 |
| Section title | 18 px / 600 |
| Panel title | 13 px / 600, sentence case, no tracking |
| Body | 14 px / 400, line-height 1.45, max ~75 ch |
| Data label / caption | 12 px / 400 (never below 11 px rendered) |
| Critical value | 28–32 px / 600 tabular |
| Alert text | 13 px |
No ALL-CAPS eyebrows, no middle-dot meta strings in new UI, no monospace decoration, no "→" on buttons.

**Spacing:** 4 · 8 · 12 · 16 · 24 · 32 (existing `--space-*`), panels 12–16 px padding, 1 px hairline borders,
radius 4 px for panels / 2 px for chips; no drop-shadow stacks.

**Colour roles** (light / dark — dark is selected steps, validated separately):
| Role | Light | Dark |
|---|---|---|
| Canvas / panel / well | #d4d8dc / #eceef0 / #c7ccd1 | #161b20 / #1f252b / #272e35 |
| Ink / dim / mute | #1b2127 / #49535b / #656e77 | #e8ecef / #b9c1c8 / #9aa3ab |
| Water / process | #3e6076 | #7fa3b8 |
| **Cyber path** (series A) | #6a4ce2 | #9887ef |
| **Energy / physical** (series B) | #00b894 (text #006b57) | #00a888 (text #3fd1b0) |
| Business tie | #656e77 dotted | #9aa3ab dotted |
| Warning (amber) / critical (red) — reserved | #b26a00 / #b01722 | #f0a531 / #ff6b6b |
| Blackout (no energy) | #2b3238 fill | #0e1215 fill |
Powered districts are tinted with the energy colour (energy present); at-risk = amber outline + label;
blacked-out = dark fill + red outline + "no supply" label. Every state carries a text label.

**Components:** zone envelope; conduit crossing (with allow / deny / block / no-path marker);
equipment symbols (generator, transformer, breaker, tower, district, tank, pump, column, controller,
PLC, workstation); findings ledger row; defense-role matrix; step scrubber (play/pause, arrow keys);
chart (one axis, legend + selective direct labels, tooltip, table view); provenance tag
(`Live` / `Recorded run` / `Measured, n = 10` / `Configured` / `Assumed`).

## 3. Information architecture (navigation grouped by reading order)
| Group | Tab (hash) | Purpose |
|---|---|---|
| Start here | **Overview** (`#overview`, new default) | What the lab is, the whole site in one drawing, the measured findings, where to look next |
| Experiments (recorded) | **Propagation experiment** (`#xzone`, alias `#gridc`) | Cyber path vs energy path to the fuel facility, step through any of 80 runs, compare defenses |
| | **Defense evidence** (`#redblue`, was Security analysis) | Detection vs prevention scorecard, early warning, 90-trial aggregate |
| Live testbed | **Live operations** (`#ops`, was Overview) | Operator view vs SOC view, attack console, alerts |
| | **Dam architecture** (`#arch`) | Purdue drawing of one dam, attack targets |
| | **Live grid impact** (`#grid`) | Live threshold consequence model for both regions |
The global incident banner + attack strip appear only on Live testbed tabs (recorded pages must not look live).

## 4. Page-by-page plan
1. **Overview (new).** Title + one-sentence purpose. Hero: the **site drawing** — zones, vendor → DMZ →
   dam control → PLC cyber path (violet), dam → TL-W1 → substations → districts + Lowmarsh fuel facility
   (aqua energy path), business tie (dotted), safety zone; live chips on both dams (level, SIS, generation
   from `/stream`). Beside it a 4-step "how to read this" legend. Below: **findings ledger** (5 rows, every
   number from `/api/mvp8` or `/api/mvp12`) and a **defense-role matrix** (detect / prevent / mitigate /
   recover × IDS, Physics Detector, Honeypot, Monitor, Segmentation, Least privilege, SIS, Priority
   shedding) with the measured evidence per cell.
2. **Propagation experiment (merges Cross-zone + Grid consequence).** Scenario picker (grouped), **the
   same site drawing driven by the recorded run at the selected step** (districts light/dim, Lowmarsh
   running / shutdown, cyber hops allowed/denied/blocked as of that step), step scrubber; right: campaign
   timeline synced to the scrubber; below: supply/demand chart with the scrubber cursor, load table at the
   step; then reach-by-defense comparison + table.
3. **Defense evidence (Security analysis).** Banner rewritten as a 3-line statement with numbers; fix
   clipped scorecard (fit at 1366 px); sentence-case headers, drop eyebrows; red/blue columns lighter.
4. **Live operations.** Remove the duplicated "glance" truth/report blocks (Operator vs SOC strip stays
   as the canonical comparison), console kept, level trends get axes, sentence case.
5. **Dam architecture.** Sentence-case titles, larger notes, energy/cyber colour roles applied to
   conduits; content unchanged.
6. **Live grid impact.** Make labels legible (≥ 11 px rendered), remove green, add a note that this is the
   live threshold model and point to the Propagation experiment for the supply/demand model.
7. **Global:** dark theme (selected tokens) for every tab, focus rings, reduced motion, 1366 + 390 checks.
