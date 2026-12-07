# HIGH DAM dashboard — visual redesign (MVP 12)

Presentation-layer redesign of the live dashboard. **Backend, APIs, the SSE
stream, the attack-console logic, every detector and all 32 tests are unchanged.**
Only the template, stylesheet and the SVG/markup builders in `dashboard.js` change.

Hard scope (unchanged): generic, fictional, isolated, educational testbed. No real
places or infrastructure. Every value on screen comes from the live `/stream`; the
lab is offline, so every font is vendored locally.

---

## Direction

A real **ISA-101 high-performance HMI**, not a dark "cyber" dashboard. The current
UI (see `docs/screens/before/`) is the thing to leave behind: navy canvas, neon
green/cyan/red used decoratively, monospace numerals, ALL-CAPS labels on every box,
and the TRUE-vs-reported divergence buried in two small side-by-side numbers.

The redesign inverts that. A calm, light instrument panel where **nothing is
coloured until something is wrong**, so an alarm is the only thing that pops. The
one memorable element is a large dam cross-section on the Overview showing the
**true** reservoir level and the **reported (HMI)** level as two water lines — during
a view-manipulation attack (A2/A3/A5) the two lines pull apart and the gap between
them *is* the attack, legible across the room.

Why this fits the brief specifically (not a generic restyle): the lab's whole thesis
is ISA-101 / IEC 62443 defence-in-depth, so making the HMI itself a faithful
ISA-101 panel is a content choice, not decoration — the look argues the point. And
"colour reserved for abnormal" lets the attack be the only saturated thing on a grey
screen, which no neon dashboard can do.

---

## Tokens

### Colour — a grey instrument yard, colour only for abnormal state

| token | hex | role |
|-------|-----|------|
| `--bg` | `#D4D8DC` | canvas — cool concrete grey, the panel yard |
| `--panel` | `#ECEEF0` | instrument face (raised) |
| `--panel2` | `#E0E3E6` | secondary face |
| `--well` | `#C6CBD0` | recessed well behind a readout |
| `--line` | `#9AA2AA` | hairline / border |
| `--line-soft` | `#BCC2C8` | faint divider |
| `--ink` | `#1B2127` | primary text, near-black warm-neutral |
| `--ink-dim` | `#49535B` | secondary text |
| `--ink-mute` | `#737C85` | labels, captions |
| `--water` | `#3E6076` | **the only non-alarm colour** — reservoir, flows, HIGH process |
| `--water-fill` | `#6E8EA2` | water surface fill tint |
| `--warn` | `#B26A00` | alarm priority 2 — warning / at-risk (amber, AA on light) |
| `--warn-fill`| `#F0C97B` | amber fill (dark ink sits on it) |
| `--crit` | `#B01722` | alarm priority 1 — critical / spill / missed (signal red) |
| `--crit-fill`| `#F2C4C7` | red wash behind a critical panel |

No green. "Safe / held / detected / prevented" is shown with quiet ink + a small ✓
glyph, never a colour — colour is spent only on `--warn` and `--crit` (and `--water`,
which is the process, not a status). This is the disciplined ISA-101 move and the
one worth defending in the viva.

HIGH vs GRAND are told apart by **label, position and a shape marker** (HIGH = filled
square ▣, GRAND = open square ▢), never by colour.

### Type — industrial signage, tabular numerals

- **Barlow** (sans) — all UI text. Vendored woff2, weights 400/500/600/700.
- **Barlow Semi Condensed** — large live values and the hero readouts (600/700).
- All live numbers use `font-variant-numeric: tabular-nums` so digits don't jump.
- Base 14px / 1.45. Labels 11–12px. Critical values 28–32px. Hero value 40px.
- **Sentence case** for labels ("What's happening now", not "WHAT'S HAPPENING NOW").
  Reserve uppercase for short status chips only (SPILL, ARMED, MISSED).
- `.mono` is redefined to Barlow + tabular-nums (keeps the markup, drops the
  typewriter look) — one token flip restyles every live number on every page.

### Space / form

- Spacing scale 4 / 8 / 12 / 16 / 24 / 32.
- Radius: 3px (controls), 5px (panels). Hierarchy comes from **elevation and a 3px
  left status-rail**, not from one rounded-card radius on everything.
- Panels sit on the canvas with a 1px `--line` border + a faint top highlight; a
  panel in alarm gets a `--crit`/`--warn` left rail and a tinted header only.
- One shadow, used sparingly for the raised instrument face; recessed wells use an
  inset. No drop-shadow under every card.

### Alarm priority scheme (ISA-101 §annunciation)

| priority | colour | used for |
|----------|--------|----------|
| P1 critical | `--crit` red | spill ≥ 99%, SIS tripped, a detector that MISSED, region blackout |
| P2 warning | `--warn` amber | danger ≥ 90%, unit at risk, HMI/true divergence (the lie) |
| none (normal) | ink + ✓ | in band, held, detected, prevented, powered |

Motion only when a state changes: an alarm rail fades in, the spill banner is the
only blink, the hero's divergence gap grows. No idle/decorative animation;
`prefers-reduced-motion` removes all of it.

---

## Layout wireframes

### Shell (all pages)
```
┌───────────────────────────────────────────────────────────────────────────┐
│ ▣ HIGH DAM  ICS / OT operations        [mode: Demo·Manual·Monitor]  ●live  │  top bar
│                                         isolated educational testbed  12:04 │
├───────────────────────────────────────────────────────────────────────────┤
│ ▌No active attack · last A2 → HIGH · detected (IDS +0.4s, Physics +2.4s)   │  status rail
├───────────────────────────────────────────────────────────────────────────┤
│  Overview    Architecture    Grid impact    Security analysis              │  nav (underline active)
└───────────────────────────────────────────────────────────────────────────┘
```
Left-aligned throughout. The status rail is grey when idle and grows a coloured
left edge (amber/red) only while an attack is live or a dam is in alarm.

### Overview — hero first
```
┌─ Is there danger? ─────────────────────────────────────────────────────────┐
│  HIGH  held · peak 90%            GRAND  SPILL · 100%   ← the 2-second read  │
├─────────────────────────────────── HERO ───────────────────────────────────┤
│  HIGH DAM — reservoir section          │  GRAND DAM — reservoir section      │
│  ┌──────────────────────────────┐      │  ┌──────────────────────────────┐   │
│  │░░░░░░░░ reported ─ ─ ─ ─ ░░░░ │ 79.0 │  │▓▓▓▓▓▓▓▓▓▓▓▓▓▓ SPILL ▓▓▓▓▓▓▓▓│100.0│
│  │▓▓▓▓▓▓▓▓ true ─────────── ▓▓▓▓ │ true │  │  (true == reported, no lie) │     │
│  │  gap = the lie  ◣amber◢      │ 79.0 │  │                             │     │
│  │  ▓▓reservoir▓▓▓▓▓▓▓▓█gate█▶  │ rep  │  │  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█gate█▶     │     │
│  └──────────────────────────────┘      │  └──────────────────────────────┘   │
│  pump · gate · SIS armed · setpoints   │  pump · gate · no independent SIS    │
├─────────────────────────────────────────────────────────────────────────────┤
│ Operator view (reg5)   │ SOC view (true vs reported — the gap is T0832)      │
├─────────────────────────────────────────────────────────────────────────────┤
│ Attack console:  target[HIGH|GRAND]  attack[▾]   ▶Launch  ■Stop  ⚡Campaign   │
│                  ───●───────●────────●  campaign timeline                     │
├─────────────────────────────────────────────────────────────────────────────┤
│ Consequence  Dam→Gen→Region   │  ATT&CK coverage grid  │  SOC alert feed      │
└─────────────────────────────────────────────────────────────────────────────┘
```
The hero replaces the old small mimic + gauge + sparkline. The reservoir is drawn
in section; the **true** surface is a solid steel line, the **reported** surface a
dashed line; when they separate the wedge between them is filled amber and labelled
"the lie: +X%". Gauge is demoted to the numeric readout at right.

### Attack console (detail)
```
 Target   ▐HIGH DAM▌ GRAND DAM          one obvious primary action
 Attack   [ A4 — Disable safety trip (T0836 → T0837/T0880)      ▾ ]
          ▶ Launch        ■ Stop        ⚡ Campaign
 Status   A4 → HIGH running 4s · reg 6 inhibited · SIS armed
 Campaign ──●Recon──●A1──●A2──○A3──○A4   (filled = done, ring = pending)
```

### Architecture — Purdue L0–L3 (keep structure, restyle)
```
 L3 monitoring   [IDS] [Physics det] [SOC dashboard]        source: HIGH (defended)
 L2 supervisory  ┌control zone────────────────┐   ║  ┌safety zone (isolated)──┐
                 │[HMI/SCADA T0832] [ctrl host]│   ║  │[Independent SIS :5021] │
 L1 control      │[setpoints][outputs][trip r6]│  ─╫─ │  armed                 │
                 │   Modbus :5020 (cleartext)  │ no  ║  safety conduit :5021   │
 L0 field        │ intake→reservoir→gate→turbine   route │ SIS sensor · relief │
                 └────────────────────────────┘   ║  └────────────────────────┘
```
Attack targets get a red outline **only while that attack is live**; the two
conduits read as a solid steel line (:5020) vs an isolated double line (:5021) with
an explicit "no route" break — form, not just colour.

### Grid impact — fictional map (restyle Leaflet to the palette)
```
 Grid impact — fictional regional energy system   [FICTIONAL SIMULATION badge]
 ┌───────────────────────────────┐  ┌ live signal ─────────────────┐
 │ Region east (HIGH): powered   │  │ HIGH  held · true 89.6%       │
 │  ░░ districts neutral ░░       │  │ GRAND spill-related impact    │
 │ ───river (steel)───           │  │ cause: true reg0, reg11 MW    │
 │ Region west (GRAND): ▓blackout▓│  │ data honesty note            │
 └───────────────────────────────┘  └──────────────────────────────┘
```
Powered = neutral concrete (NOT green); at-risk = amber; blackout = red; river =
steel. Flood-hazard stays a separate toggle that only shows on a real spill.

### Security analysis — the headline finding
```
 ┌ Detection ≠ prevention ───────────────────────────────────────────────────┐
 │ IDS +0.3s and Physics det +5.3s SAW A4 — the level still climbed to 90.7%. │
 │ Only the independent SIS PREVENTED the spill. GRAND: nothing saw it → 100%.│
 └────────────────────────────────────────────────────────────────────────────┘
 Early-warning timeline  ●honeypot +1.5s  ────21s lead────  ●first write (A1)
 ┌ Red · offense ─┐ ┌ Scorecard  attack × layer ────────┐ ┌ Blue · defence ─┐
 │ attacker       │ │       HP  IDS  PhysD  Alarm  SIS   │ │ ⓪ deception     │
 │ A1 cards…      │ │ A1    —   ✓.5  ✓5.5    —    held   │ │ ① write IDS     │
 │ A2 …           │ │ A4    —   ✓.3  ✓5.3    —   TRIP    │ │ ② physics det   │
 │                │ │ GRAND no defence deployed          │ │ ③ independent SIS│
 └────────────────┘ └────────────────────────────────────┘ └─────────────────┘
```
The matrix becomes a clean table. "Held / detected" cells stay quiet ink + ✓;
"MISSED / SPILL" cells are the only red. The 90-trial aggregate line stays as the
grey sub-line in each cell.

---

## Review against the brief (what I changed from the obvious default)

Working the brief cold, the generic output would be: flip the dark theme to a light
grey, keep the same cards, add a system font, call it ISA-101. I pushed past that on
four axes:

1. **No green for "good".** The default ISA-101 restyle keeps green = safe. I dropped
   green entirely: safe is quiet ink + ✓, so the only saturated things on screen are
   the water (process) and the alarms. This is more disciplined than the typical
   "muted-but-still-three-status-colours" dashboard and directly stages the attack.
2. **The hero is a real section drawing, not a KPI.** The brief's default hero
   treatment (big number + sparkline) is explicitly what exists now. The two-water-line
   cross-section makes the attack a *spatial gap*, which a number can't.
3. **Hierarchy by elevation + a 3px status rail, not by card radius.** Avoids the
   SaaS-card kit (identical rounded cards + one grey shadow) the skill flags.
4. **Barlow Semi Condensed for values + sentence-case labels.** Kills two AI tells at
   once: the monospace-for-data look and ALL-CAPS-label-on-every-box.

Token colours were nudged from the brief's starting palette for WCAG AA on the light
canvas (amber `#E8A317`→`#B26A00` and red `#C8102E`→`#B01722` for text contrast; water
deepened to `#3E6076`). HIGH/GRAND differentiation moved off colour onto shape+label,
per the brief.

Deliberately **not** done: a second display typeface (one family, two widths is
enough); numbered 01/02/03 markers (the content isn't a sequence except the campaign
timeline, where they earn their place); any idle motion.

---

## Build order (one commit each)

1. Shared tokens + fonts + shell (top bar, status rail, nav, panel/chip/button base).
2. Overview — hero cross-section + operator/SOC + cascade/coverage/feed restyle.
3. Attack console — clear target/attack, one primary action, campaign timeline.
4. Architecture — restyle Purdue diagram + conduits.
5. Grid impact — restyle Leaflet map + side panel to the palette.
6. Security analysis — scorecard table, detection≠prevention headline, early-warning.
7. Presentation mode — projector toggle that scales the whole UI up.

Quality floor throughout: visible keyboard focus, `prefers-reduced-motion`, AA
contrast, works at 1366 wide, zero console errors. Verified each step with real
headless-Chromium screenshots (normal + under attack) against the live stream.
