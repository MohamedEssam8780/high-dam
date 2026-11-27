# HIGH DAM / GRAND DAM — Project Overview (A→Z, as built)

*A complete, concrete description of the project as it has actually been built
(MVP 1–10). Everything below is implemented and committed. The MVP 11–20
backlog in [`ROADMAP.md`](ROADMAP.md) is **planned, not built** — summarized at
the end as future work.*

*Generic, fictional, isolated educational ICS/OT security testbed. It does not
represent, name, or target any real facility.*

---

## 0. What the project is, in one paragraph

A water-control dam is modelled in software and run as an **A/B pair driven by a
single engine**: **HIGH DAM** (defended) and **GRAND DAM** (undefended twin).
The *same* real Modbus/TCP attack chain is run against both; the only variable
is the defense posture, so every difference in outcome is attributable to the
defenses. All telemetry and every detection come from real runs — real Modbus
writes, a real packet sniff, real detector math on live registers — never
hardcoded. Each attack maps to **MITRE ATT&CK for ICS**. The central result is a
two-part lesson: for most attacks the defenses give **detection** (visibility),
but the attack that disables the control-layer safety can only be stopped by an
**independent safety system** — the **BPCS-vs-SIS separation** principle of
IEC 61511 / ISA 84, the same principle the 2017 Triton/TRISIS malware had to
defeat.

Source of truth for the build: [`CLAUDE.md`](CLAUDE.md) (build log + conventions),
[`REPORT.md`](REPORT.md) (thesis write-up), [`README.md`](README.md) (front page),
[`ROADMAP.md`](ROADMAP.md) (future work). 15 commits on `main`; latest built
milestone is **MVP 10**.

---

## 1. Architecture & components (as built)

### 1.1 Two dams, one engine
Both dams run the **same** engine, [`high_dam.py`](high_dam.py).
[`grand_dam.py`](grand_dam.py) imports `run`/`parse_args` from it verbatim and
changes only the label and default port — it simply never enables the defense
layers. This guarantees the only difference between HIGH and GRAND is the
defenses.

### 1.2 Components (all in `high_dam.py` unless noted)
- **Physics** — `DamPhysics`: a reservoir tank. Inflow = `BASE_INFLOW` (0.30) +
  `PUMP_RATE` (0.80) when the pump runs; outflow = gate fraction × `GATE_RATE`
  (1.40), plus `EMERGENCY_DRAIN` (5.00) when the relief/spillway (the safety
  *final element*) is engaged. Level is a percent, 0–100.
- **PLC** — `PLC`: a bang-bang **hysteresis** controller. Below `sp_low` it
  FILLs (pump on, gate shut); above `sp_high` it DRAINs (pump off, gate open).
  It **re-asserts its command every scan**, so control auto-recovers the moment
  an attack stops — and while an attack runs, the attacker simply overwrites the
  actuator registers again before the next scan.
- **Control-layer software safety trip** (register 6, the **BPCS** interlock):
  at ≥ `DANGER_LEVEL` (90 %) it engages the relief — *unless* that trip has been
  inhibited (reg 6 = 1). Because reg 6 is writable over the control network, it
  is **defeatable** (that is Attack 4's whole move).
- **Modbus/TCP server** — holding registers on `0.0.0.0:5020`, pymodbus 3.16.2
  using the `SimData`/`SimDevice` datastore, driven in the same asyncio loop as
  the physics via `async_getValues`/`async_setValues` (no threads, no races).
- **HMI** — a text readout that polls the **reported** register (reg 5), *not*
  the true level. This is the view that Attacks 2/3 falsify.
- **Independent SIS channel** — a *second* Modbus context bound to loopback
  `127.0.0.1:5021` (the "safety network"), carrying the true level out to the
  SIS and a trip command back. The control-network attacker has no route to it.
  Present on HIGH DAM only.

### 1.3 Register map (holding registers, control context `:5020`)
| reg | meaning | role / note |
|----:|---------|-------------|
| 0 | true level ×10 | ground truth (physics); defenders & SIS read this |
| 1 | pump 0/1 | PLC actuator output |
| 2 | gate 0–100 % | PLC actuator output |
| 3 | setpoint_low ×10 | control parameter (default 30 %) — falsifiable |
| 4 | setpoint_high ×10 | control parameter (default 80 %) — falsifiable |
| 5 | reported/HMI level ×10 | what the operator sees — **falsifiable** (A2/A3) |
| 6 | safety_inhibit 0/1 | PLC software-trip enable — **writable, hence defeatable** (A4) |

Safety channel (`127.0.0.1:5021`, isolated): `S0` = true level → SIS, `S1` = SIS
trip command. Thresholds: operating band 30–80 %, **DANGER 90 %**, **SPILL /
overflow 99 %**.

---

## 2. The attack chain (ATT&CK for ICS) — `attacker/`

All attacker scripts are **stdlib-only / raw-socket Modbus, Python
3.6.3-compatible**, so they run unchanged from a separate attacker host (e.g. a
ControlThings VM). Threat model: the adversary has network access to the control
segment and speaks Modbus/TCP; no physical access; cannot reach the isolated
safety network.

| # | Script | ATT&CK for ICS | What it does |
|---|--------|----------------|--------------|
| 0 | [`recon_read.py`](attacker/recon_read.py) | T0846 Remote System Discovery · T0888 Remote System Information Discovery · T0801 Monitor Process State | TCP/Modbus port scan, device + register enumeration, live level read — **read-only** |
| 1 | [`attack1_unauthorized_write.py`](attacker/attack1_unauthorized_write.py) | T0831 Manipulation of Control · T0836 Modify Parameter · T0855 Unauthorized Command Message | FC16 rewrite setpoints + FC06 force pump on / gate shut → drive the reservoir out of band |
| 2 | [`attack2_manipulation_of_view.py`](attacker/attack2_manipulation_of_view.py) | T0832 Manipulation of View (+T0831) | drive the true level up while continuously overwriting reg 5 with a frozen "safe" value — the operator sees normal |
| 3 | [`attack3_stealth_drift.py`](attacker/attack3_stealth_drift.py) | T0832 · T0831 | crack the gate to a computed partial opening so the level **creeps up slowly** under a frozen HMI — a cumulative lie a rate check may miss |
| 4 | [`attack4_inhibit_safety.py`](attacker/attack4_inhibit_safety.py) | **T0836 Modify Parameter** → impact **T0837 Loss of Protection / T0880 Loss of Safety** (+T0831/T0832) | write reg 6 = 1 to **disable the PLC's safety trip**, then drive the level past the spill line |

The chain escalates deliberately: from *being noisy* (1) → *lying to the
operator* (2–3) → *removing the safety that was silently saving the plant* (4).

---

## 3. The three defenses — `defense/` (HIGH DAM only)

1. **Modbus write IDS** — [`modbus_ids.py`](defense/modbus_ids.py). Passively
   **sniffs** Modbus/TCP with Scapy, decodes the MBAP header + function code, and
   **alerts on any write FC** (5/6/15/16/22/23) from a source **not on the
   allow-list** (known HMI / engineering stations). Reads (FC 1/2/3/4) are benign
   by design and ignored — which is *why* passive recon is not detected. Catches
   the writes every active attack must send (T0831/T0836/T0855, incl. the reg-6
   inhibit write). **Detection only.** Needs root (raw sockets).

2. **Physics detector** — [`physics_detector.py`](defense/physics_detector.py).
   **Does not trust the reported level.** It independently predicts the level's
   rate of change from the actuator state (pump/gate) and the known plant model,
   integrates that over a sliding window (NumPy `trapz`), and **alerts when the
   reported change diverges** beyond a threshold. This catches manipulation of
   view (T0832) that the IDS cannot *see*. Crucially it uses no trusted true-level
   feed — the true level (reg 0) is read only to annotate alerts for the human,
   never to make the decision — so it stands on its own.

3. **Independent SIS** — [`sis.py`](defense/sis.py). The **only preventive**
   control. On the isolated loopback channel it reads the true level from its own
   sensor path, **trips on an absolute threshold** (`DANGER_LEVEL`, with latching
   hysteresis / `--reset`), and engages the emergency relief **regardless of what
   the PLC or attacker commands**. Absolute (not rate-based), so slow drift that
   blinds the physics detector still crosses the line, just later. It cannot be
   reached or inhibited from the control network — Attack 4 can switch off the
   PLC's reg-6 trip but **cannot touch the SIS**.

**Supporting analysis** — [`sweep_drift.py`](defense/sweep_drift.py): a
discrete-event race between the dam, the attacker, and the detector (with
jittered, asynchronous clocks, validated against a live run) that locates the
**detection boundary** — the drift rate / attacker write-speed (~3.33 %/s) at
which a fast-enough attacker hides the PLC's re-asserted command and slips under
the rate-based physics detector. This is the honest "where it breaks" result
that motivates the absolute-threshold SIS.

Defenses 1–2 are detection; defense 3 is prevention. That distinction is the
whole point of the results.

---

## 4. Metrics & evaluation — `metrics/`

- [`run_trials.py`](metrics/run_trials.py) runs each attack (1–4) × {GRAND, HIGH}
  × **N = 10** trials, each with a **fresh dam process** (so the level resets),
  plus a **normal-operation** cell (no attack) for the false-positive baseline —
  **90 real runs total**. Per trial it measures IDS detection + latency, physics
  detection + latency, peak true level, danger reached, and spill
  prevented/occurred. Everything is a real run.
- [`ids_probe.py`](metrics/ids_probe.py) — the real Scapy sniff, **de-duplicated**
  on (source port, TCP sequence, length) to cancel the loopback double-count
  (each TCP segment is delivered twice on `lo`); on a real two-network path no
  de-dup is needed.
- [`aggregate.py`](metrics/aggregate.py) — mean ± sd table + error-bar summary
  plot.
- [`navigator_layer.py`](metrics/navigator_layer.py) — a MITRE ATT&CK for ICS
  **Navigator layer** JSON.
- [`metrics/README.md`](metrics/README.md) — how to reproduce, plus the two-VM
  (`ens33`) procedure.

### 4.1 Headline results (N = 10 per cell; source `data/mvp8_results.csv`)
| Attack | Dam | IDS det. | Physics det. | Peak level | Overflow (spill) |
|--------|-----|:--------:|:------------:|:----------:|:----------------:|
| A1 unauthorized write | GRAND / HIGH | — / **100 %** (1.0 s) | — / **100 %** (2.8 s) | 91.1 / 90.8 % | no / no |
| A2 manipulation of view | GRAND / HIGH | — / **100 %** (0.7 s) | — / **100 %** (1.6 s) | 90.5 / 90.5 % | no / no |
| A3 stealth drift | GRAND / HIGH | — / **100 %** (0.7 s) | — / **100 %** (3.8 ± 2.0 s) | 90.2 / 90.0 % | no / no |
| **A4 inhibit safety** | GRAND / HIGH | — / **100 %** (0.7 s) | — / **100 %** (2.8 s) | **100.0 / 90.9 %** | **YES (100 %) / no (0 %)** |
| normal (no attack) | HIGH | **0 %** | **0 %** | 80.7 % | no |

- Detection on HIGH DAM is **100 %** for every attack, with **0 % false
  positives** over 10 normal-operation trials.
- The IDS fires **sub-second** (it sees the first rogue write); the physics
  detector is slower (it needs a window of evidence), and its latency on the
  stealth drift is both longer and higher-variance (4.0 ± 2.5 s) — the signature
  of a low-and-slow attack working against a rate-based detector.

### 4.2 ATT&CK for ICS coverage — **5 of 8 detected**
`data/mvp8_attack_ics_navigator.json`.

| Technique | Status | By |
|-----------|:------:|----|
| T0846 / T0888 / T0801 (recon) | **missed** | — (write-IDS is silent on reads, by design) |
| T0855 Unauthorized Command Message | detected | Modbus IDS |
| T0836 Modify Parameter | detected | Modbus IDS |
| T0831 Manipulation of Control | detected | Modbus IDS |
| T0832 Manipulation of View | detected | Physics Detector |
| T0836 Modify Parameter (reg 6) | detected | Modbus IDS |
| T0837 Loss of Protection / T0880 Loss of Safety *(impacts)* | prevented | Independent SIS (impact averted, not a detector) |

The three missed techniques are **passive reconnaissance** — a deliberate,
honestly-reported gap (a write-oriented IDS does not flag reads).

---

## 5. Impact / consequence cascade — `impact/`

[`capture.py`](impact/capture.py) (a Modbus observer + scenario orchestrator),
[`consequence.py`](impact/consequence.py) (the derivation model), and
[`impact_panel.py`](impact/impact_panel.py) derive, from the **real captured
level traces**, the downstream cascade **Dam → Generation → Region**:
- **GRAND DAM** — Attack 4 overflows the reservoir (peak 100 %); the hydro unit
  trips offline, the station is lost → **regional impact (red)**.
- **HIGH DAM** — the independent SIS holds the dam at 91 %; regional supply is
  maintained → **contained (green)** (generation is still *disrupted* while the
  SIS cycles the relief — containment is not "no effect", but it prevents the
  regional consequence).

This is the "so what" layer — it is derivation from real traces, not a new
attack. Figure: `figures/impact_cascade.png`.

---

## 6. Live operations dashboard — `dashboard/` (MVP 10)

A Flask + Server-Sent-Events web dashboard in an **ISA-101 high-performance-HMI**
style (muted base; saturated color reserved for alarms). **One launch command:**

```bash
./dashboard/run_dashboard.py          # then open http://127.0.0.1:8080
```

- [`run_dashboard.py`](dashboard/run_dashboard.py) — one-command launcher that
  brings up both dams, HIGH's defenses (SIS, physics detector, Scapy IDS under
  sudo), a real looping attack scenario, and the Flask app; `Ctrl+C` tears it all
  down. `--no-ids` skips the sudo IDS; `--port` moves the dashboard.
- [`app.py`](dashboard/app.py) — backend. Polls both dams' Modbus registers (HIGH
  :5020, GRAND :5030) + HIGH's SIS channel (:5021), and **tails the real**
  IDS / physics / SIS alert logs + the attack-scenario event log. Pushes state
  over `/stream` (SSE). Nothing is fabricated — an absent dam or log simply shows
  an empty panel.
- [`attack_scenario.py`](dashboard/attack_scenario.py) — runs the real attacker
  scripts on a timed loop and records each launch to the event log.
- Frontend (`templates/index.html`, `static/dashboard.{css,js}`): SVG process
  mimic, analog level gauge, **TRUE (sensor) vs HMI-reported** level (so
  manipulation of view is visible), a live SOC alert feed with ATT&CK-for-ICS
  IDs, the GRAND-vs-HIGH split, the Dam → Generation → Region cascade, and an
  ATT&CK coverage mini-map.
- **Honest attribution (built into the coverage map):** the write-IDS tags the
  Attack-4 reg-6 inhibit write with its generic write set (T0831/T0836/T0855),
  not T0878. A4 is T0836 (reg-6 modify), so the IDS detects it directly; per-event
  attribution credits **a technique only when a real
  real detector alert fires during the inhibit-safety window** — the same genuine
  detection reported in the metrics, never fabricated.

---

## 7. Dataset, packaging & how to run

- **Committed dataset** (`data/`): `mvp8_trials.csv` (raw per-trial measurements),
  `mvp8_results.{csv,json}` (aggregated mean ± sd), `mvp8_attack_ics_navigator.json`
  (ATT&CK layer), and real Attack-4 captures (`grand_attack4_*.csv`,
  `high_attack4_*.csv`). Bulky per-trial traces (`data/trials/`), `.png` plots
  and `dashboard/_run/` runtime logs are gitignored as regenerable scratch; the
  committed dataset is the one deliberate exception to "run artifacts aren't
  committed".
- **Figures** (`figures/`): `mvp8_summary.png`, `impact_cascade.png` (committed so
  the docs render on GitHub).
- **One-command demo** — [`demo.py`](demo.py): Phase 1 live end-to-end cascade,
  Phase 2 metrics/figures from the committed dataset; `./demo.py --full` re-runs
  all 90 real trials (sudo, ~17 min).
- **Dependencies** — [`requirements.txt`](requirements.txt): pymodbus 3.16.2,
  scapy, numpy, matplotlib, flask (host side). The attacker scripts need none of
  these (stdlib, Python 3.6-compatible).

---

## 8. The build log, MVP by MVP (MVP 1–10, all BUILT)

| MVP | Commit | Title | What was built | Key files |
|----:|--------|-------|----------------|-----------|
| **1** | `24b7899` | HIGH DAM simulation | Physics + hysteresis PLC + real Modbus/TCP server (:5020) + text HMI + level plot — the engine everything else builds on | `high_dam.py` |
| **2** | `41fe10c` / `6a7ebe8` | GRAND DAM twin + recon | The undefended twin reusing the engine; read-only attacker reconnaissance (T0846/T0888/T0801), later made Python 3.6.3-compatible | `grand_dam.py`, `attacker/recon_read.py` |
| **3** | `39e5e56` | Attack 1 + Modbus IDS | Unauthorized-write attack (T0831/T0836/T0855); the Scapy write-IDS that catches it | `attacker/attack1_*.py`, `defense/modbus_ids.py` |
| **4** | `7026ef9` | Attack 2 + Physics Detector | Manipulation of view (T0832) that lies to the HMI; the physics detector that distrusts the reported level | `attacker/attack2_*.py`, `defense/physics_detector.py` |
| **5** | `ba97338` | Attack 3 + detection boundary | Stealthy slow-drift attack; an honest discrete-event sweep locating where the rate-based detector is blinded (~3.33 %/s) | `attacker/attack3_*.py`, `defense/sweep_drift.py` |
| **6** | `9e627c0` | Attack 4 + independent SIS | Modify Parameter (T0836) that disables the PLC trip (impact T0837/T0880); the isolated SIS on :5021 that prevents the spill anyway — closing the MVP 5 gap. Verified: GRAND spilled 100 %, HIGH held 91 % | `attacker/attack4_*.py`, `defense/sis.py` |
| **7** | `bbc4b7d` | Impact / cascade layer | Derived Dam → Generation → Region consequence from real captured traces (not a new attack) | `impact/capture.py`, `impact/consequence.py`, `impact/impact_panel.py` |
| **8** | `ea0138b` | Metrics & evaluation | 90 real trials (4 attacks × 2 dams × N=10 + a normal cell); mean ± sd detection/latency/peak/spill; 0 % FP; ATT&CK Navigator layer | `metrics/*.py`, `data/mvp8_*` |
| **9** | `d334c63` / `97e92f1` | Final packaging | Thesis-style `REPORT.md`, front-page `README.md`, one-command `demo.py`, committed `figures/` | `REPORT.md`, `README.md`, `demo.py`, `figures/` |
| **10** | `5610f56` / `dc740cf` / `042bde6` | Live web dashboard | Flask + SSE ISA-101 dashboard on real data; robust one-command launcher; honest T0836/impact coverage attribution; `requirements.txt` | `dashboard/*` |

(Review/planning docs added after MVP 10: `ROADMAP.md` at `87fd357`, and this
`OVERVIEW.md` — neither changes behaviour.)

---

## 9. The honest findings & limitations (as built)

**The two-part result.**
- **Attacks 1–3 = detection.** HIGH DAM *sees* every attack while GRAND DAM is
  blind — but the *physical* impact is capped on **both** dams at ~90–91 %,
  because the PLC's own control-layer (BPCS) software trip fires at the danger
  line. So for 1–3 the defenses' value is **visibility**, not stopping the
  overflow (the controller already does that).
- **Attack 4 = prevention.** The attacker disables that control-layer safety
  (T0836 Modify Parameter). GRAND DAM then overflows every time (100 %); only HIGH DAM's
  **independent SIS** prevents the spill (0 %). The IDS still *detects* the
  inhibit write, but **detection is not prevention** — by the time an analyst
  reads the alert, only an automatic, independent safety layer can save the
  process. **Lesson: BPCS-vs-SIS separation** (IEC 61511 / ISA 84; cf. Triton/
  TRISIS 2017, which attacked a safety controller directly).

**Honest limitations (stated plainly in `REPORT.md` §7):**
- **No permanent-damage physics** — a spill is an incident *flag*; there is no
  equipment-damage or flood dynamics, so even GRAND DAM's PLC drains back to band
  afterward. The irreversible fact is *that a spill occurred*.
- **Reconnaissance is not detected** — the write-IDS is silent on reads by
  design, so T0846/T0888/T0801 are shown red (addressed by the planned deception
  layer, MVP 12).
- **Two-VM validation shipped, not run here** — all 90 numbers come from the
  local loopback path (with the de-dup correction); the real two-host procedure
  is documented in `metrics/README.md` but was not executed because the attacker
  VM could not be driven from the victim host. **No two-VM numbers are
  fabricated.**
- **Single controller / single process** — one PLC, one reservoir; no multi-PLC
  coordination, authenticated Modbus, or network segmentation (all in the
  roadmap).
- **A caught development artifact** — during development a detection sweep was
  once accidentally rigged by write-ordering; it was caught by validating the
  harness against a live run, and that discipline (real data only) was kept
  throughout.

---

## 10. Planned, NOT built — the MVP 11–20 roadmap (future work)

The following are proposed in [`ROADMAP.md`](ROADMAP.md) with build prompts, but
**none are implemented**. Listed here only so built vs planned is unambiguous:

- **MVP 11** — Standards mapping: IEC 62443 + NIST SP 800-82 + Purdue zones/conduits *(High impact / Low effort)*.
- **MVP 12** — Deception layer: honeypot registers + honeytokens (closes the recon-detection gap) *(High / Med)*.
- **MVP 13** — ML anomaly detection + ROC / precision-recall evaluation *(High / Med)*.
- **MVP 14** — Executed two-VM validation + PCAP capture (the real-network evidence base) *(High / Med)*.
- **MVP 15** — Replayable labelled PCAP dataset + datasheet *(Med-High / Med)*.
- **MVP 16** — Real IDS (Suricata) + SIEM (ELK/Wazuh) with cross-source correlation *(High / High)*.
- **MVP 17** — Adversary emulation: documented malware-chain run + ATT&CK emulation plan *(Med-High / Med)*.
- **MVP 18** — Real soft-PLC (OpenPLC) + optional second protocol *(High / High)*.
- **MVP 19** — Dashboard 2.0: attacker/defender split-view + incident record & replay *(Med / Med)*.
- **MVP 20** — Mitigation & hardening playbook + STRIDE threat model / attack trees *(Med-High / Low)*.

See `ROADMAP.md` for the full inventory, the critical gap analysis, per-MVP
descriptions, dependencies, and ready-to-paste build prompts.

---

*Educational ICS/OT security research on a generic, isolated testbed. Not
affiliated with, and not targeting, any real organization or facility.*
