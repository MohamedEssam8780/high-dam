# HIGH DAM / GRAND DAM — ICS/OT security lab

A generic, fictional, isolated **educational** ICS lab: a water-control dam
simulated with real physics + a PLC + a Modbus/TCP server, attacked with real
Modbus traffic, and defended with real detectors and an independent safety
system. It is **not** any real facility. The whole point is contrast:

- **HIGH DAM** = the **defended** plant (IDS + physics detector + independent SIS).
- **GRAND DAM** = the **undefended** twin (same engine, no defenses enabled).

Run the *same* attack against both: on GRAND DAM it succeeds; on HIGH DAM each
stage is caught or contained. Every attack maps to MITRE ATT&CK for ICS.

## Conventions (keep these)
- **One MVP at a time:** implement → verify step → commit. Report honestly; note
  any artifacts/limitations. Never fabricate detections or metrics.
- **Real data only.** Detections and telemetry come from actual sniffed/simulated
  runs, never invented numbers.
- **Attacker scripts stay Python 3.6.3-compatible** (stdlib + raw-socket Modbus) —
  they run on the ControlThings VM. The dam/defense/impact code runs on the lab
  host under `venv/` (Python 3.12 + pymodbus 3.16.2).
- **pymodbus is 3.16.2** (rewrote the datastore): use the `SimData`/`SimDevice`
  server API and the `ModbusTcpClient(...).read_holding_registers(address=,
  count=, device_id=)` client API. Older `ModbusSequentialDataBlock` /
  `StartTcpServer` patterns are deprecated and return `DEVICE_BUSY` server-side.

## Register map (holding registers, control context on :5020)
| reg | meaning | notes |
|-----|---------|-------|
| 0 | TRUE level ×10 | ground truth (physics); defenses/observers read this |
| 1 | pump 0/1 | PLC output |
| 2 | gate 0–100% | PLC output |
| 3 | setpoint_low ×10 | default 30.0% |
| 4 | setpoint_high ×10 | default 80.0% |
| 5 | reported/HMI level ×10 | what the operator sees; Attack 2/3 falsify this |
| 6 | safety_inhibit 0/1 | Attack 4 (T0836 Modify Parameter) sets 1 to disable the **PLC** trip |
| 7 | river inflow m³/s ×10 | **D1** measured catchment inflow (variable); read-only field |
| 8 | gate position feedback % | **D1** actual spillway position (vs reg 2 command); field |
| 9 | gate limit switches | **D1** bit0 = fully-closed, bit1 = fully-open |
| 10 | turbine discharge m³/s ×10 | **D1** flow through the turbine (generating) |
| 11 | generation MW ×10 | **D1** generator output; 0 when tripped (≥DANGER or spill) |
| 12 | reservoir elevation m ×10 | **D1** engineering unit (stage curve 100–150 m) |
| 13 | total outflow m³/s ×10 | **D1** spillway + turbine (+ relief) |
| 14–15 | maintenance status words | **D7** honeytokens HT-3 (bait; no legit reader) |
| 16 | danger alarm 0/1 | **F1** high-high alarm; Attack 5 (T0878) holds it 0 while in danger |

Regs 0–6 are unchanged (meanings, scaling, attack surface); regs 7–13 are
**additive, read-only** field/engineering telemetry (attacks never write them).
See [MODEL.md](MODEL.md) for the physical model + Purdue component map.

Safety channel (HIGH DAM only, loopback **127.0.0.1:5021**, isolated from the
control net): S0 = TRUE level ×10 (published to the SIS), S1 = SIS trip command.
Thresholds: operating band 30–80%, DANGER 90%, SPILL/overflow 99%.

## Layout
- `high_dam.py` — the simulation engine (physics + PLC + Modbus server + HMI +
  plotting). `grand_dam.py` reuses it with no defenses (label/port only).
- `attacker/` — `recon_read.py`, `attack1`..`attack5` (Py3.6, raw-socket Modbus).
- `defense/` — `modbus_ids.py`, `physics_detector.py`, `sis.py`, `sweep_drift.py`,
  `honeypot.py` (D7 honeytoken sensor), `alarm_monitor.py` (F1 Alarm-Integrity monitor).
- `impact/` — consequence/awareness layer (MVP 7): `capture.py` (Modbus observer
  + scenario orchestrator), `consequence.py` (derivation model), `impact_panel.py`.
- `metrics/` — metrics & evaluation (MVP 8): `run_trials.py` (real-run harness),
  `ids_probe.py` (de-duplicated Scapy sniff), `aggregate.py` (mean±sd table/plot),
  `navigator_layer.py` (ATT&CK for ICS layer), `README.md` (reproduce + two-VM).
- `dashboard/` — live web dashboard (MVP 10): `run_dashboard.py` (one-command
  launcher for the whole testbed + the app), `app.py` (Flask + SSE backend;
  polls both dams' Modbus registers + HIGH's SIS channel, tails the real
  IDS/Physics/SIS + attack logs), `attack_scenario.py` (real attacks on a timed
  loop + event log + allow-listed EWS restores), `templates/` + `static/` (ISA-101 HMI frontend: OPERATIONS
  tab + D3 ARCHITECTURE tab `/#arch` + D5 GRID IMPACT tab `/#grid` + D6 RED vs BLUE tab `/#redblue`). Runtime
  logs under `dashboard/_run/` are scratch (gitignored).
- `data/` — **committed** dataset of real runs (CSV/JSON). This is the one
  deliberate exception to "run artifacts aren't committed"; `.png` plots,
  `data/_logs/` and `data/trials/` (bulky per-trial traces) stay ignored.

## How to run
```bash
# defended dam (binds control :5020 + isolated SIS :5021) + independent SIS
venv/bin/python high_dam.py                 # forever mode for the attacker/HMI
venv/bin/python defense/sis.py --port 5021  # the preventing safety interlock
# undefended twin
venv/bin/python grand_dam.py
# bounded run -> PNG + CSV artifacts
venv/bin/python high_dam.py --steps 700 --dt 0.01

# MVP 7 end-to-end: capture both scenarios then render the cascade panel
venv/bin/python impact/capture.py grand
venv/bin/python impact/capture.py high
venv/bin/python impact/impact_panel.py data/grand_attack4_*.csv data/high_attack4_*.csv
```
Attacks (from the ControlThings VM, target = the dam host IP):
```bash
python3 attacker/attack4_inhibit_safety.py <dam-ip>            # T0836 (disable trip) + overflow
python3 attacker/attack4_inhibit_safety.py <dam-ip> --drift 1.0 --spoof  # stealthy
```

## Progress (MVP 1–10 done — project complete)
- **MVP 1** — HIGH DAM sim: physics + hysteresis PLC + Modbus/TCP server (:5020)
  + HMI + level plot.
- **MVP 2** — GRAND DAM undefended twin + read-only attacker recon (`recon_read.py`).
- **MVP 3** — Attack 1 unauthorized write (T0831/T0836) + Modbus IDS
  (`defense/modbus_ids.py`).
- **MVP 4** — Attack 2 manipulation of view (T0832) + Physics Detector
  (`defense/physics_detector.py`).
- **MVP 5** — Attack 3 stealthy slow drift: found the detection boundary
  (~3.33%/s). The rate-based detector is robust in-lab, blinded only when the
  attacker also silences the PLC and owns the data path.
- **MVP 6** — Attack 4 disable-safety-trip (T0836 Modify Parameter → impact
  T0837 Loss of Protection / T0880 Loss of Safety) + **independent SIS**
  (`defense/sis.py`) on isolated loopback :5021. Trips at absolute ≥90%,
  prevented overflow even against stealth — closing the MVP 5 gap. Verified:
  GRAND DAM spilled to 100%; HIGH DAM held peak 91.0%, no spill.
- **MVP 7** — Impact/awareness layer (`impact/`): derived **consequence** cascade
  Dam → Generation → Region from real captured traces (not a new attack).
  Verified from live captures: GRAND DAM → overflow → generation lost (available
  15%) → **REGIONAL IMPACT (red)**; HIGH DAM → no overflow, supply maintained
  (generation disrupted but recovered) → **CONTAINED (green)**. Panel:
  `impact_panel.py`; dataset accumulates under `data/`.

- **MVP 8** — Metrics & evaluation (`metrics/`): each attack 1–4 × {GRAND, HIGH}
  × N=10 real runs + a normal-op false-positive cell. Measured (mean ± sd):
  detection rate, detection latency, FP rate, peak level, overflow prevented.
  **Results (90 real trials):** on HIGH, IDS 100% (0.3–0.5 s) and Physics
  Detector 100% (1.3–4.0 s); 0% false positives on 10 normal trials. Two
  framed contrasts: **attacks 1–3 = detection** (HIGH sees it, GRAND blind;
  impact capped ~90–91% on *both* by the PLC's control-layer software limit);
  **attack 4 = prevention** (attacker modifies that limit off via T0836 → GRAND
  spills 100%, only HIGH's independent SIS holds, spill 0%). Lesson: BPCS-vs-SIS
  separation (IEC 61511/ISA 84; cf. Triton/TRISIS 2017). Navigator layer: 5
  techniques detected, 3 recon techniques missed by design (write-IDS silent on
  reads). Dataset: `data/mvp8_trials.csv`, `data/mvp8_results.{csv,json}`,
  `data/mvp8_attack_ics_navigator.json`. **Two-VM (ens33) validation not run
  from here** (can't drive the ControlThings VM) — procedure in `metrics/README.md`.

- **MVP 9** — Final packaging. `REPORT.md` (thesis-style: architecture, threat
  model + ATT&CK chain, defenses, methodology, results with embedded MVP 8 table
  + ATT&CK coverage + cascade panel, the two-contrast/BPCS-vs-SIS/Triton
  discussion, honest limitations, threat-informed context). `README.md` (front
  page: generic/educational description, ASCII architecture diagram, quickstart,
  results summary + figures, disclaimer). `demo.py` (one-command end-to-end:
  Phase 1 live cascade, Phase 2 metrics from the committed dataset; `--full`
  re-runs 90 trials, `--metrics-only`, `--quick`). `figures/` committed (scoped
  .gitignore exception) so the docs render on GitHub; regenerated by `./demo.py`.
  Verified clean end-to-end.

- **MVP 10** — Live web dashboard (`dashboard/`): Flask + SSE operations HMI
  reading **only real data** (live Modbus registers from both dams + HIGH's
  isolated SIS channel; tails the real IDS/Physics/SIS alert logs + the
  attack-scenario event log). ISA-101 high-performance-HMI styling (muted base,
  saturated color reserved for alarms): SVG process mimic, analog gauge, TRUE
  (sensor) vs HMI-reported level, live SOC alert feed with ATT&CK-for-ICS IDs,
  GRAND-vs-HIGH split, Dam→Generation→Region cascade, ATT&CK coverage mini-map.
  **Honest attribution fix:** the write-IDS tags the Attack-4 reg-6 inhibit write
  with its generic write set (T0831/T0836/T0855); A4 is **T0836 Modify Parameter**,
  so the IDS detects that reg-6 write directly. Per-event attribution (A3) credits a
  technique *only when a real detector alert tied to that attack fires inside its
  window* (no fabricated detection; impacts T0837/T0880 are shown prevented).
  One launch command: `./dashboard/run_dashboard.py` → **http://127.0.0.1:8080**
  (`--no-ids` to skip the sudo Scapy IDS; `--port` to move it). Verified live
  end-to-end: real IDS alert on the reg-6 inhibit write (e.g. `ALERT ... reg 6
  <- 1 [T0831/T0836/T0855]`) credits T0836; GRAND spilled to 100%, HIGH held
  peak 91.0% with the independent SIS tripping at ≥90%; recon techniques stay
  missed by design. Runtime logs under `dashboard/_run/` are gitignored scratch.

### Realism track (post-MVP-10 deliverables)
- **D1** — Physical realism: made the dam a recognizable **gated hydro dam**,
  additively (no rebuild). Baseline inflow reframed as variable **river/catchment
  inflow** (`--river-var`); control stays on the **spillway gate** (outflow).
  Added, as read-only telemetry in **regs 7–13** (0–6 unchanged): river inflow,
  gate **position feedback** + **limit switches**, a derived **turbine→generation
  loop** (MW from flow×head within band; trips on ≥DANGER/spill), and
  **engineering units** (elevation m, flows m³/s). The generation/EU layer is
  *derived* and never touches the water balance, so the 4 attacks, 3 defenses and
  A/B design are unchanged; `pump` (reg 1) retained as a secondary actuator so
  `attack3.gate_for_drift` + the Physics Detector stay valid; `sweep_drift` uses
  constant inflow (`DamPhysics()` default) so its boundary is unchanged.
  Regression (re-run N=10, real): HIGH detection 100 % all attacks, 0 % FP; A1–3
  capped ~90–91 % both dams; A4 GRAND spills 100 %, HIGH holds ~91 %. Dataset
  `data/mvp8_*` regenerated. Docs: [MODEL.md](MODEL.md). Dashboard untouched
  (that's D3–D6). Files: `high_dam.py` (DamPhysics + tick telemetry), `MODEL.md`.
- **D2** — Standards mapping (docs only, no code change): [STANDARDS.md](STANDARDS.md)
  maps the lab **as built** onto **IEC 62443** (the 7 Foundational Requirements
  FR1–FR7 + zones/conduits from -3-2) and **NIST SP 800-82 Rev.3** (as an OT
  overlay of 800-53 Rev.5 control families). Tables: (1) recon+4 attacks → FR
  undermined + ATT&CK id; (2) the 3 defenses + the *planned* deception layer → FR
  / zone-conduit control + 800-53 family; (3) every component → Purdue level
  (reusing MODEL.md §3) + its zone (control zone vs the isolated **safety
  conduit** :5021 for the SIS). Plus a gaps-&-recommendations section (FR1 auth,
  FR2 use control, FR5 segmentation, recon detection, SL assessment) framed as
  recommendations, not built features. Clause-level SR numbers/SL claims
  deliberately not invented (accuracy note in the doc).
- **D3** — Dashboard **ARCHITECTURE view** (additive; the operations view is
  untouched). Tab nav (OPERATIONS / ARCHITECTURE; deep-link
  `http://127.0.0.1:8080/#arch`). An SVG cyber-physical diagram of HIGH DAM by
  **Purdue level**: L0 field (river intake, aux pump, reservoir with live level +
  elevation, level transmitter, spillway gate with live command vs **position
  feedback** + limit switches, turbine/generator, downstream outflow); L1 PLC
  (setpoints, outputs, **reg-6 BPCS safety trip**); L2 HMI/SCADA + a
  "control-net host" (the attacker's reach); L3 monitoring (IDS, Physics
  Detector, dashboard) as passive taps. Draws the **control zone** with the
  unauthenticated **Modbus control conduit :5020** and, separately, the
  **isolated safety zone** (independent SIS + its own sensor + emergency relief)
  on the **safety conduit :5021**, with a "no route" mark between them. Attack
  targets are outlined in red and tagged with their ATT&CK-for-ICS ids
  (STANDARDS.md §1): HMI reg 5 → **T0832**; setpoints, outputs and spillway gate →
  **T0831/T0836**; reg-6 trip → **T0836** (→ impact T0837/T0880). Live values (level, elevation, setpoints,
  gate cmd/feedback/limits, river, turbine/MW, outflow, reg-6 state, SIS trip,
  relief) come only from `/stream`; missing data shows "—". Backend change:
  `app.py` polls regs **0–13** (was 0–6) and adds `sp_low/sp_high/river/gate_fb/
  limits/turbine/gen_mw/elev_m/outflow` keys (existing keys unchanged). Verified
  with headless-Firefox screenshots on live data: the view tracked a real Attack 1
  (setpoints forced to 90/99.9) and Attack 4 (reg 6 INHIBITED → SIS TRIPPED →
  relief OPEN at 90 %). Also fixed the launcher's venv re-exec guard
  (`run_dashboard.py` now compares `sys.prefix`; `venv/bin/python` is a symlink to
  the system python, so the old interpreter-path check never re-exec'd and the
  dams crashed on `import matplotlib`).
- **D4** — **Attack-state layer + deception view** (additive, on the existing
  dashboard/SSE stream). Everything derives from real signals only:
  (1) **ATTACK STATUS strip** under the top bar — active attack (name + ATT&CK
  ids), target dam, **source IP** (the route source the runner actually used,
  plus any `src=` the IDS really observed), start / stop / running time, and the
  real detector alerts that fell inside its window (+3 s grace) with first-alert
  latency; "NO ACTIVE ATTACK" + last attack when idle; a timeline of the last
  real launches (✓ detected / ✗ missed / ∅ no detectors on GRAND).
  (2) **Live target highlighting** on BOTH views: the attacked dam's panel pulses
  red with an "UNDER ATTACK · … · detected (IDS + Physics Detector) / undetected
  (no IDS)" chip and the exact touched elements (HMI reading, pump/gate, setpoints,
  safety) pulse; the Architecture diagram **auto-follows the target dam** (GRAND
  shows the SIS/relief/IDS/PD dimmed as "NOT DEPLOYED") and pulses the targeted
  components, the conduit and the attacker host ("ACTIVE: A2 from 127.0.0.1").
  Which components each attack touches is a static map of the registers each
  attacker script writes (`ATK` in `dashboard.js`) — never a timeline.
  (3) **DECEPTION MONITOR** (Ops view, T0832): side-by-side "◉ OPERATOR IS
  LOOKING HERE — looks benign" (reg 5 HMI value, in-band status, flat trend) vs
  "⚠ THE REAL INCIDENT IS HERE" (reg 0 true level, rise rate, ETA to DANGER),
  the lie (true − displayed), the freeze mechanic, and the Physics Detector's real
  divergence alert (+ first-alert latency); IDS caveat (sees writes, not the lie).
  Episodes are tracked in `app.py` from the registers (open at |gap| ≥ 3 %, close
  < 1.5 % for 1 s); idle shows "operator view = sensor" + the last real episode.
  The Architecture view marks "◀ OPERATOR IS LOOKING HERE" on the HMI and "REAL
  INCIDENT ▶" on the reservoir during an episode.
  **Scenario-runner change (honest, additive):** previously A1's setpoint tamper
  and A4's reg-6 inhibit persisted forever, so after cycle 1 HIGH sat near 90 %
  with its trip inhibited even when idle and A2 lasted ~1 s. Now, after each step,
  an allow-listed **engineering workstation** (source `127.0.0.2`; IDS started
  with `--allow 127.0.0.2`) restores setpoints 30/80 + clears reg 6 and waits for
  < 60 % — logged as `RESTORE`, never as an attack, and produces 0 IDS alerts.
  `attack.log` lines now carry `src=` and epoch `t=` (format in
  `attack_scenario.py` docstring). Verified live (full testbed incl. IDS): A1
  IDS +0.3 s / PD +3.5 s; A2 5.0 s window, IDS +0.2 s, PD +1.2 s; A3 16.2 s
  window, IDS +1.0 s, PD +3.4 s, real episode HMI 40.8 % vs true 80.9 % (lie
  +39.6 %, 13.6 s); a later A2 frame: HMI frozen 39.7 % "looks NORMAL" while true
  72.1 % rising 11.7 %/s (lie +32.4 %), PD alert +1.3 s; A4-GRAND no alerts ("unseen").
  Because the PLC re-mirrors reg 5 every scan, the instantaneous gap can flicker
  to 0 between attacker writes — the panel then shows the episode's peak lie and
  says so rather than hiding it. Screenshots taken with a
  Marionette-driven headless Firefox (verification helper not committed).
- **D5** — **GRID IMPACT map** (own tab, deep-link `http://127.0.0.1:8080/#grid`):
  attacker → dam → transmission → distribution station → a region of 37 hex
  districts (invented names; REGION WEST served by GRAND, REGION EAST by HIGH).
  Power state is **derived live** from each dam's snapshot using the MVP 7
  consequence model already mirrored in `app.py` (`gen_avail` latching trip at
  ≥ 90 %, reset < 82 %; `region_impact` = spill ≥ 99 %, terminal for the session):
  available → GREEN powered; unit tripped → AMBER at risk (on reserve,
  recoverable); spill → station lost → RED blackout, spreading outward ring by
  ring from the **real spill time** (`spill_t`) at an *illustrative* 2 s/ring
  (labelled as a visual assumption). Live generation is **reg 11** (MW ×10 — not
  reg 12, which is elevation) shown as "MW now" + a 30 s delivered average
  (`gen_mw_avg`); it is not used to black out districts because storage hydro
  legitimately sits at 0 MW while refilling. A downstream flood band appears on a
  real spill. Attacker reach: ① compromise the dam (lit by an active attack on
  that dam or a spill), ② reach the energy station (lit by unit trip/loss), ③ the
  whole region at the attacker's mercy (lit ONLY by the real spill) — otherwise
  shown as "potential". Backend: `_derive` adds `spill_t`, `gen_lost_t`,
  `gen_mw_avg`. Verified on a fresh live run: baseline both POWERED 37/37; A4 on
  GRAND → unit tripped at 93.8 % → WEST AT RISK 37/37 → real spill 07:17:38 →
  "BLACKOUT SPREADING 1/37" → "BLACKOUT 37/37 — REGIONAL DISASTER"; A4 on HIGH
  → peak 91.0 %, SIS armed/tripping, EAST stays POWERED 37/37.
- **D6** — **RED vs BLUE view** (own tab, deep-link `http://127.0.0.1:8080/#redblue`).
  RED column: attacker node (source addresses actually used, + IDS-observed),
  A1–A4 cards (ATT&CK ids, target registers — a static description of what each
  attacker script writes — last run time/target/source), live FIRING highlight.
  BLUE column: the three layers as a stack — ① Modbus write IDS (DETECT · FR6),
  ② Physics Detector (DETECT falsified view · FR3), ③ independent SIS (PREVENT ·
  isolated :5021, FR5/FR7) — each with what it really did this session (✓ +Xs per
  attack, alert/trip events attributed to attacks, SIS state now) and "seen, not
  stopped" vs "STOPS it". CENTRE: scorecard matrices (rows A1–A4 × IDS / Physics
  Det. / Ind. SIS / plant outcome) for HIGH — live cell = the latest real run of
  that attack (DETECTED +Xs / MISSED / watching…; SIS TRIPPED +Xs / no trip
  needed / FAILED·SPILL; HELD/SPILL with the real peak) — each backed by a grey
  90-trial line from the committed aggregate served at **`/api/mvp8`**
  (`data/mvp8_results.json`: rate, mean ± sd latency; the SIS column is backed by
  the measured spill rate since the aggregate does not log SIS trips); and the
  same matrix for GRAND with every layer cell "no defense deployed". A banner
  states DETECTION ≠ PREVENTION with the live numbers (falls back to 90-trial
  figures until the live A4 has run) and the honest caveat that A1–A3 are capped
  by the PLC trip on both dams (GRAND 0/10 spill), so A4 is where only the
  independent layer matters. Backend: attack records now carry the target dam's
  real `peak`/`spilled` during the window (+3 s grace); history 20 records.
  Verified live (fresh run): HIGH A1 IDS +0.4 / PD +3.4 / SIS +2.9 → held 90.3 %;
  A2 +0.2 / +0.8 / +4.9 → 89.3 %; A3 +0.3 / +13.7 / no trip needed → 77.5 %;
  A4 +0.2 / +4.6 / SIS +4.1 → held 90.8 %; GRAND all layers empty, A4 SPILL peak
  99.2 % (90-trial 10/10). No detector or trial was re-run or modified.
- **D7** — **Deception layer: honeypot + honeytokens** (early warning for recon).
  HIGH DAM runs with `--decoy` and serves bait nothing legitimate ever touches
  (verified: the highest register any legit reader polls is 13, every legit client
  uses unit 1): **HT-1** any unit id ≠ 1 on :5020 → T0846; **HT-2** a decoy
  "engineering/maintenance" block, regs **100–107**, served only by HIGH → T0888;
  **HT-3** regs **14–15** (maintenance status words) at the tail of the process
  image → T0801. `defense/honeypot.py` is a passive Scapy sensor (sudo, like the
  IDS) on HIGH :5020 that alerts on ANY request touching a honeytoken — reads
  included — with the real source IP, de-duplicating the loopback double capture;
  writes `hp.log`. No allow-list needed: zero false positives by construction
  (verified: 0 alerts over 50 s of legit-only traffic). GRAND: no decoy block, no
  sensor. **Recon change (documented, Py3.6-safe, stdlib):** `recon_read.py` gained
  a Phase 1 device/register-map discovery — unit-id sweep `1,2,3,10,247` and a
  register-block sweep `0,16,32,64,100,128,256,1000` ×8 — as real Modbus recon
  tools do (`--no-map` skips it); its existing 0..15 live poll trips HT-3 unchanged.
  **Gotcha fixed:** pymodbus 3.16 `SimData(count=N, values=[list])` REPEATS the
  list N times — the decoy must use `count=1` (else regs 100..163 answered).
  Dashboard: `hp.log` tailed as source "Honeypot"; recon techniques count as
  DETECTED only if a real honeypot alert carried that id (`hp_techs`), coverage
  is tracked per dam (`fired_on`) and each card shows "GRAND: missed (no
  defenses)"; the runner now also runs **recon-GRAND** every cycle; RED vs BLUE
  gains a Recon row + a HONEYPOT column (attacks A1–A4 honestly "not touched"),
  a "⓪ DECEPTION · EARLY WARNING" layer card, and an **early-warning timeline**
  built from the latest cycle's real record timestamps stating the lead time.
  Launcher: `--no-honeypot` (or `--no-ids`) skips the sensor. STANDARDS.md row
  updated planned → built (D7). Verified live: HIGH recon → honeypot +0.3 s (all
  three honeytokens, src 127.0.0.1); IDS MISSED recon (reads); GRAND recon at
  T+11.0 s → silent; recon cells flipped to DETECTED on HIGH, "missed" on GRAND;
  lead time **21.7 s** before the first process write (A1) and **24.3–25.2 s**
  before the Physics Detector first saw divergence (two cycles).
  Next: **D8** two-VM real validation (ControlThings + PCAP).

**Project complete (MVP 1–10).** Repo is ready to publish; see REPORT.md + README.md.
Optional future work (REPORT.md §7): deception/honeytoken layer for recon
detection; executed two-VM validation; authenticated Modbus / segmentation.

## MVP 11 — consolidation pass (in progress)
Foundation fixes, stronger evidence, dashboard redesign, Attack Console, fictional
GIS grid map, a new attack (A5) + motivation docs. One commit per task; REAL DATA
ONLY. Hard scope reaffirmed: HIGH DAM / GRAND DAM are **fictional** dams; all
geography (rivers, regions, districts, stations) is **invented** (REGION WEST /
REGION EAST style) — no real country, coordinates, cities or facilities.

- **A1** — confirmed D1–D7 committed and **pushed** to `origin/main` (through
  `3f48929`). Main contains MVP 1–10 + realism track D1–D7.
- **A2** — fixed the **Attack-4 MITRE mapping everywhere**. "Inhibit Response
  Function" is a *tactic* and T0878 is *Alarm Suppression* — neither is A4's
  technique. A4 (writing reg 6 to switch the PLC safety-trip *enable* off) is now
  **T0836 Modify Parameter** achieving impact **T0837 Loss of Protection /
  T0880 Loss of Safety**. Analogues: A4 ~ Industroyer (Loss of Protection); the
  independent-SIS lesson ~ Triton (Loss of Safety). T0878 is freed for **A5**
  (Alarm Suppression, added in F1). Changed consistently across `attacker/
  attack4_*.py`, `dashboard/{app.py,attack_scenario.py,static/dashboard.js}`,
  `defense/sis.py`, `high_dam.py`, `impact/*`, `metrics/{navigator_layer.py,
  aggregate.py}`, and docs (README, REPORT, STANDARDS, OVERVIEW, ROADMAP, MODEL,
  this file). Navigator layer regenerated: T0836 detected; T0837/T0880 shown
  **prevented** (amber) by the SIS, not "detected". Verified live: the remapped
  `attack4` ran against the live HIGH DAM, disabled reg 6, and the independent
  SIS held the reservoir (peak 87.4 %, no spill) — new T0836 text printed.
- **A3** — **per-event ATT&CK coverage attribution** (`dashboard/app.py`). Replaced
  the session-global `ids_fired`/`pd_fired`/`hp_techs` ever-fired flags in
  `_coverage()` with a real per-event map `STATE["detected_techs"]` + an audit
  trail `STATE["events"]` (each: scenario, attack_id, technique_id, detector,
  dam, latency, timestamp). A technique is credited **detected** only when a real
  alert from the *right* detector (`SRC2DET`/`DETECTOR_FOR`; recon→honeypot only,
  SIS→never) is attributed to an attack that actually used that technique, inside
  its window (`_owning_attack`, +3 s grace). Coverage rows now carry a `by`
  attribution; snapshot exposes `detected_events`. Extracted the log handlers to
  module level (`handle_attack_line`, `handle_alert_line`) so they are unit-
  testable. New `tests/test_coverage_attribution.py` proves A4 (T0836) is **not**
  marked detected by A1's earlier IDS alert, that the IDS never credits recon
  (honeypot does), and GRAND has no detection. All tests pass.
- **B1** — **SIS honesty + fail-safe + failure tests**. Docs/UI now state the SIS
  is a **logical/process separation inside a software simulation** (separate
  Modbus context, isolated loopback port, separate sensor path + decision
  process) illustrating the IEC 61511/ISA 84 BPCS-vs-SIS principle — **not**
  physical/certified SIL independence (README, REPORT §3, STANDARDS, dashboard
  RED-vs-BLUE SIS card). Refactored `defense/sis.py` into a pure, testable
  `SISLogic` + CLI. Added **fail-safe**: a safety measurement lost for
  `--stale-timeout` (default 1 s) forces a trip (danger assumed) instead of
  holding the last-good value. New `tests/test_sis.py`: hysteresis, fail-safe on
  lost measurement, "never reports safe on a dead sensor", and an **engine
  integration** proving that with the BPCS trip failed (reg-6 inhibited) and the
  PLC hung filling, the independent SIS still drives safe-state (no spill) while
  the control case spills. Verified live: rewritten SIS CLI trips at 90 % / resets
  < 80 % on the running channel.
- **B2** — **Physics Detector hardening** (`defense/physics_detector.py`).
  Refactored into a stateful, testable `PhysicsDetector` that SEPARATES the four
  signal classes — commanded (reg 1/2), actuator feedback (reg 8/9), process
  (reg 7/13) and HMI telemetry (reg 5) — so the attacker can't feed the model the
  values it falsifies. Three divergence checks: (1) VIEW LIE (commanded
  prediction vs reported reg 5) — math + thresholds UNCHANGED from MVP 4, so the
  live T0832 detection and B5 numbers are unaffected; (2) COMMAND vs EXECUTION
  (gate cmd reg 2 vs position feedback reg 8); (3) COMMAND vs PROCESS (expected
  vs measured outflow reg 13, one-directional so relief never alerts). Checks 2–3
  are **debounced** (must persist `persist_s`, default 3 s) so a one-tick feedback
  lag during a normal gate transition never fires — honest: they don't trip on
  the current 4-attack suite, they add robustness vs a sustained actuator/process
  spoof + sensor faults. `tests/test_physics_detector.py` (6 cases) exercises all
  three + the transient-no-fire + relief-no-fire guards. Verified live on an
  isolated dam: real A2 → 11 T0832 alerts, **0** T0831 false positives.
- **B3** — **IDS robustness** (`defense/modbus_ids.py`). Replaced the
  one-ADU-per-packet `payload[7]` assumption with a **per-flow MBAP-framed stream
  parser** (`ModbusIDS.feed`): buffers bytes per (src, sport) and extracts every
  complete ADU, handling one ADU/segment, **multiple pipelined ADUs**, an ADU
  **split across segments**, a **malformed MBAP** header (proto≠0/implausible len
  → resync), and an **unsupported FC** (counted, not alerted). Added
  `others_seen`/`malformed_seen` + reg names (5 reported_hmi, 6 safety_inhibit).
  `tests/test_modbus_ids.py` (6 cases). Documented limitation honestly: in-order
  per-flow reassembly only (no TCP reorder/retransmit, plain Modbus/TCP);
  `metrics/ids_probe.py` keeps its simple loopback dedup probe. Verified live
  under sudo: real A4 writes detected (reg 6 safety_inhibit), 0 read/other/
  malformed false alerts.
- **B4** — **real false-positive test**. The MVP 8 "normal" cell measured 0 % FP
  but against an empty allow-list with no network writes (weak). New
  `metrics/fp_test.py` drives genuine authorised writes from an **allow-listed
  engineering workstation** (127.0.0.2) — setpoint change (FC16 3/4), maintenance
  (pump off, re-arm trip), normal gate commands — past the real sudo Scapy IDS,
  plus a rogue source doing the same. Real result `data/mvp11_fp.json`: **0 FP
  alerts on allow-listed writes (fp_rate 0.0)**, rogue detected. Unit counterpart
  `tests/test_fp.py` (allow-listed→0, rogue→5/5). Verified live under sudo.
- **B5** — **trial rigor + ablation** (`metrics/run_trials.py`, `metrics/aggregate.py`).
  Rewrote the harness: every trial draws a SEED → randomised initial conditions
  (start level, river-inflow variation) + attack timing (start delay, hold);
  HIGH and GRAND are **paired** on the same seed (identical ICs, only defenses
  differ). New per-trial measurements: **SIS safety-intervention** (did the SIS
  trip?) and **recovery time** (s back to band after attack end). Metrics now
  separated into Detection rate/latency, Prevention rate, Containment
  (contained-below-spill + peak), Safety-intervention rate, Recovery time.
  Added a **defense ABLATION** study (`--ablation`): HIGH:A4 across
  none/ids/pd/sis/combos → `data/mvp11_ablation.csv` + `mvp11_ablation_results.json`.
  **Regenerated committed data from REAL runs** (90 matrix + 70 ablation trials):
  HIGH detection 100 % (A3 PD 90 %), 0 % FP; A1–3 capped ~90–91 % both dams; A4
  GRAND spills 100 % / HIGH held 91 % (SIS 100 %). Ablation shows the lesson
  quantified: **IDS/PD-only → attack detected but 100 % spill; SIS present →
  0 % spill** (detection ≠ prevention). Navigator layer + `figures/mvp8_summary.png`
  regenerated. Datasets: `data/mvp8_{trials,results}.{csv,json}`,
  `data/mvp8_attack_ics_navigator.json`, `data/mvp11_ablation*`.
- **B6** — **impact model naming**. Confirmed `gen_mw` in `high_dam.py` IS the
  real hydropower equation **P = ρ·g·Q·H·η**. But the Dam → Generation → Region
  *cascade state* (`impact/consequence.py`, dashboard Grid Impact) is
  threshold-derived (unit trips at DANGER, region impacted on SPILL), so it is now
  labelled a **"Simplified Consequence Model"** (not a power-flow / dispatch /
  flood-routing model) in `consequence.py`, README, REPORT, MODEL.md and the
  dashboard template.
- **B7** — **tests/ suite + CI**. Added engine (`test_engine.py`), register-map
  (`test_register_map.py`) and attack-regression (`test_attack_regression.py`)
  tests to the suite that B1–B4 started (SIS, detectors, IDS, FP, dashboard
  attribution). All run **in-process** (`listen=False`, no ports) so they work in
  CI. Stdlib runner `tests/run_all.py` (no pytest needed) + `conftest.py`.
  GitHub Actions workflow `.github/workflows/ci.yml` installs `requirements.txt`
  and runs the suite on push/PR to main. **28/28 tests pass.**

- **C** — **dashboard redesign for clarity & control** (`dashboard/`). (C1) 4-page
  nav relabelled **Overview · Architecture · Grid Impact · Security Analysis**
  (data-view ids kept). (C2) Overview opens with an **AT A GLANCE** strip
  answering three questions live — what's happening now, is there danger, HIGH vs
  GRAND. (C3) An **OPERATOR view** (reported HMI reg 5 only) sits beside a **SOC
  view** (true reg 0 next to reported, with the gap flagged) so Manipulation of
  View is obvious at a glance. (C4) Readability pass (base 14 px, titles 12 px,
  critical values 28–30 px, alerts 13 px) + a **data-freshness** chip in the top
  bar (age of the last live update; per-channel stale flags in its tooltip; red
  when > 2 s). (C5) a **MODE** selector — **Demo** (auto scenario), **Manual**
  (you trigger), **Monitoring** (never self-triggers); `app.py` holds the mode
  and writes `mode.txt`, and `attack_scenario.py` only auto-fires in demo.
  Backend: `app.py` snapshot gains `mode`, `console`, `freshness`; `/api/mode`.
- **D** — **Attack Console** (on Overview). Target (HIGH/GRAND) + attack
  (Recon, A1–A4, A5) selectors, **LAUNCH / STOP / CAMPAIGN**. `app.py` runs the
  **real attacker scripts** with the chosen `--target` and logs FIRING/DONE to
  `attack.log` (so the whole dashboard reacts exactly as to the demo scenario);
  STOP kills the process and runs the allow-listed `127.0.0.2` restore; one
  attack at a time (LAUNCH disabled while running, 409 otherwise; blocked in
  Monitoring). (D2) the live response — true vs falsified, detector/SIS/honeypot
  alerts — is the same real stream/logs. (D3) **CAMPAIGN** chains
  Recon→A1→A2→A3→A4 with a real stage-by-stage ATT&CK timeline. Endpoint
  `/api/attack {launch|stop|campaign}`. Verified live against the running
  testbed: mode switches, manual launch + single-attack 409 guard, STOP+restore,
  monitoring-block, and a real campaign (stage=recon, FIRING recon-GRAND). NOTE:
  headless-browser *render capture* is unavailable in this sandbox (no X/GL/xvfb),
  so the UI was verified via the live `/api/*` endpoints, the served DOM/JS, and
  code review rather than a screenshot.

- **E** — **fictional GIS grid-impact map (Leaflet)**. Rebuilt the Grid Impact
  tab as an interactive **Leaflet** map (vendored locally,
  `static/vendor/leaflet/`) on an **abstract, non-geographic plane**
  (`L.CRS.Simple`) drawn from **synthetic GeoJSON** — no real coordinates,
  countries or places. Two invented regions: **REGION WEST** (served by GRAND
  DAM) and **REGION EAST** (served by HIGH DAM), each with a dam, a distribution
  station, two invented substations, a transmission line, a meandering river and
  12 invented districts. (E2) District power is **derived live** from the real
  snapshot (Simplified Consequence Model: `gen_avail`/`region_impact`/`spill_t`):
  powered(green)/at-risk(amber)/blackout(red), with the illustrative 2 s/ring
  spread; the **Flood-hazard** layer is a SEPARATE Leaflet overlay (toggle
  top-right) that highlights only on a real spill. (E3) Clicking a district opens
  a side panel: district name, feeding station, fed-from dam, connection state,
  impact level, and the **CAUSE** (the real signal — true level reg 0, reg-11 MW,
  spill time). Persistent **"FICTIONAL SIMULATION — not real infrastructure"**
  badge. Replaced the old `#gridSvg` block in `dashboard.js` (`buildGrid`/
  `updateGrid` now Leaflet). Verified: leaflet.js/css serve, the new template
  renders the map container, grid code is bracket-balanced and uses the Leaflet
  1.9 API, and the live state fields flow. (Headless render capture remains
  unavailable in this sandbox — no X/GL/xvfb — so visual confirmation is by
  asset/DOM/code review, as for C/D.)

- **F1** — **Attack 5: Alarm Suppression (T0878) + Alarm-Integrity monitor**. A
  NEW, distinct attack: it drives the level into danger while continuously
  holding the high-high **danger-alarm register (reg 16)** at 0, so the alarm
  never annunciates — different from A2 (which falsifies the level value; A5
  leaves the level truthful and hides only the alarm). Engine: added **reg 16**
  (danger alarm; `N_REGS` 16→17), re-asserted each scan from the TRUE level,
  placed AFTER the honeytoken tail (14-15) so a lone read never trips HT-3.
  Attacker `attacker/attack5_alarm_suppression.py` (Py3.6, raw socket). Blue:
  `defense/alarm_monitor.py` (Modbus client, no sudo) reads reg 0 and reg 16 as
  TWO single-register reads and alerts T0878 over a sliding window when danger is
  reached but the alarm stayed dark. Dashboard: `DETECTOR_FOR["T0878"]="am"` (the
  alarm monitor, NOT the IDS, credits T0878); tails `alarm.log`; polls reg 16
  separately (never 0..16, which would hit HT-3); launcher runs the monitor;
  console + demo scenario gained A5; RED-vs-BLUE got an A5 row + an ALARM INTEG.
  column; coverage shows T0878. `tests/test_alarm.py` (4) + updated register-map
  test (N_REGS 17). Verified live end-to-end: A5 drove HIGH to 90.5 %, alarm held
  dark, the Alarm-Integrity monitor fired T0878 (+6.3 s) and the dashboard
  credited **T0878 detected → a5 via Alarm Monitor** (the IDS correctly credited
  only T0831/T0836/T0855 in the same window — per-event attribution intact).
  32 tests pass.
- **F2** — **Real-World Motivation** section in README (concise table) and REPORT
  (§8 expanded into full case studies + mapping table): **Stuxnet** (2010, hide
  the process → A2/A3), **Ukraine 2015** (unauthorized commands → A1),
  **Industroyer** (2016/22, disable protection → A4/T0837), **Triton/TRISIS**
  (2017, attack the SIS → A4 impact T0880 + the SIS), **Oldsmar** (2021, setpoint
  tampering → A1), **Pipedream/INCONTROLLER** (2022, full toolkit → recon→A1–A5),
  **FrostyGoop** (2024, raw Modbus/TCP → every attack). Generic framing throughout:
  explicit statement that the lab models no specific real facility/incident;
  sources cited (MITRE ATT&CK for ICS, CISA, Dragos, Mandiant, ESET, SANS/E-ISAC,
  Symantec/Langner).

**MVP 11 status:** A1–A3, B1–B7, C, D, E, F1, F2 all done, committed and (to be)
pushed. Dashboard render-capture was unavailable in this sandbox (no X/GL/xvfb);
UI changes verified via live `/api/*` endpoints, served DOM, backend fields and
code review. Launch: `./dashboard/run_dashboard.py` → http://127.0.0.1:8080
(Overview · Architecture · Grid Impact · Security Analysis; MODE demo/manual/
monitoring; Attack Console with Recon/A1–A5 + CAMPAIGN).

## MVP 12 — dashboard visual redesign (presentation layer only)
Full ISA-101 high-performance HMI restyle of `dashboard/` — backend, `/api/*`,
SSE, attack-console logic, detectors and the 32 tests all UNCHANGED (still pass).
Design: grey instrument yard, colour reserved for alarm state only (amber warn /
red critical) + steel water; Barlow (vendored woff2, offline) with tabular figures;
no green for "good"; sentence-case labels. **Hero:** per-dam reservoir cross-section
drawing TRUE (reg 0) vs REPORTED (reg 5) water lines — the amber band between them
IS the view-manipulation attack. All 4 pages restyled + Attack console (solid-red
Launch), + Presentation-mode toggle (zoom, persisted) + quality floor (focus,
`prefers-reduced-motion`, AA contrast, 1366px). Plan: [docs/DESIGN.md](docs/DESIGN.md).
**This time the UI WAS verified by eye** — real headless-Chromium screenshots on the
live stream, zero console errors: `docs/screens/{before,after}/` (after/01–06 are
the report set; 06 = `tests/run_all.py` output). One commit per page; files:
`dashboard/{templates/index.html,static/dashboard.css,static/dashboard.js,static/vendor/fonts*}`.

## MVP12 P1 — Cross-zone security & grid consequence (branch `feature/mvp12-cross-zone-grid`)
(Distinct from the "MVP 12 — dashboard visual redesign" entry above; the work order reused the name.)
`crosszone/` (in-process only, no sockets): `model.py` (zones Z-VENDOR/Z-DMZ/Z-DAM-CTRL/Z-DAM-SAFETY/
Z-GRID/Z-CONSUMER; Cyber/Physical/Business dependency classes, only cyber edges walk; RemoteAccessRelationship
RA-CORVANE-DAM; configs A-PERMISSIVE/B-LEAST-PRIV/C-SEGMENTED/D-MONITORED/CD-SEG+MON; PolicyEngine),
`campaign.py` (5-step vendor campaign, monitor never blocks, per-event ATT&CK v20.1 + analogues),
`grid.py` (Simplified Aggregate Supply-and-Demand Model, invariants, adapter = 30 s mean of real reg-11
gen_hist per 10 s step), `consumer.py` (Lowmarsh, 0 conduits, trip < 0.90 supply ratio),
`experiments.py` (8 scenarios x 10 seeds → `evidence/MVP12/runs/`, `metrics.*`, `dashboard_summary.json`).
Dashboard tabs `/#xzone` + `/#gridc` (`templates/mvp12.html`, `static/mvp12.{css,js}`, `/api/mvp12`).
Headline (measured): physical-only → isolated consumer shutdown 10/10 with 0 cyber transitions; negative
control 0/10; segmentation/least-privilege → physical reach 0; monitoring detects 10/10 @0.85 s but same
consequence as permissive. 54/54 tests. Evidence + limitations: `evidence/MVP12/README.md`.

## MVP13 — communicate the science (branch `feature/mvp13-communicate-science`)
W1 frontend only (no backend/physics/results change). Grouped nav: Overview (`#overview`, new default) |
Propagation experiment (`#xzone`, `#xzone/<SID>`, alias `#gridc`) + Defense evidence (`#redblue`) |
Live operations (`#ops`), Dam architecture (`#arch`), Live grid impact (`#grid`). Shared site drawing
`static/site.js` (zones, violet cyber path, aqua single-line grid, P&ID fuel facility) drawn from passed-in
state only. Overview numbers computed client-side from `/api/mvp8` + `/api/mvp12`. Role tokens `--cyber`,
`--energy`, `--energy-ink`, `--energy-tint`, `--blackout` + `:root[data-theme="dark"]` palette (theme set
pre-paint from localStorage `hd-theme`; switching reloads because SVG mimics read tokens at build).
Live banner/strip hidden on recorded pages (`body[data-page]`). UI test: `tests/ui/ui_smoke.py` (Playwright,
135 checks; not in run_all/CI). W2: `grid.py` optional `substation_caps` (default None, original path
untouched); `crosszone/prereg_check.py` confirms `evidence/MVP13/PREREGISTRATION.json` (8/8 PASS). Evidence:
`evidence/MVP13/` (audit, design system, before/after, W2 docs, PROGRESS.md). Unit 65/65.

## MVP14 — Architecture & attack visibility (branch `feature/mvp14-architecture`)
`#arch` (deep link `#arch/<SID>`) = new run-driven cyber diagram + energy diagram + 9-step walkthrough + six answers on
top, the legacy live Purdue view kept below. Cyber diagram draws zones/assets/conduits ONLY from read-only
`/api/topology` (generated from `crosszone/model.py`); edges only from recorded events. Lowmarsh: "No configured cyber
path" + "Not modeled (proposed only)" box, never a line. Files: `templates/archview.html`, `static/archview.js`.
Tests: `tests/test_mvp14_topology.py`; UI 255/255. Evidence: `evidence/MVP14/`.
