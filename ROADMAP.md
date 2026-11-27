# HIGH DAM / GRAND DAM — Roadmap, Inventory & Gap Analysis

*Review + planning document. Describes the project as it stands after MVP 1–10,
assesses it critically against ICS-security practice and comparable testbeds,
and proposes a prioritized backlog of new MVPs (11+). No feature here is
implemented yet — this is the menu to pick from.*

*Generic, fictional, isolated educational testbed. Not any real facility.*

---

## Part 1 — Full project inventory (what exists today)

### 1.1 Concept and experimental design
A water-control dam modelled in software and run as an **A/B pair driven by one
engine**: **HIGH DAM** (defended) and **GRAND DAM** (undefended twin). The same
real Modbus/TCP attack chain is run against both; the only variable is the
defense posture, so every difference in outcome is attributable to the defenses.
Everything is real traffic / real detector math — no fabricated telemetry or
detections (`CLAUDE.md` conventions; `REPORT.md` §4).

### 1.2 Architecture & components
- **Simulation engine** — [`high_dam.py`](high_dam.py). One asyncio loop ties
  together:
  - `DamPhysics` — reservoir tank: `BASE_INFLOW` + pump − gate outflow, plus an
    `EMERGENCY_DRAIN` relief final element. Level 0–100 %.
  - `PLC` — bang-bang hysteresis controller (fill below `sp_low`, drain above
    `sp_high`); re-asserts its command every scan (control auto-recovers when an
    attack stops); setpoints live in registers (so they are an attack surface).
  - A **control-layer software safety trip** (reg 6): engages relief at
    `DANGER_LEVEL` (90 %) *unless inhibited* — this is the BPCS interlock.
  - **Modbus/TCP server** on `0.0.0.0:5020` (pymodbus 3.16.2, `SimData`/
    `SimDevice` API, driven in-loop via `async_getValues`/`async_setValues`).
  - **HMI** — text readout that polls the *reported* register (reg 5).
  - **Independent SIS channel** — a *second* Modbus context bound to loopback
    `127.0.0.1:5021`, carrying true level out and a trip command back; the
    control-network attacker has no route to it.
- **Undefended twin** — [`grand_dam.py`](grand_dam.py) imports `run`/`parse_args`
  from `high_dam.py` verbatim, changes only label/port, enables no defenses.

### 1.3 Register map (holding registers, control context `:5020`)
| reg | meaning | role |
|----:|---------|------|
| 0 | true level ×10 | ground truth (physics); defenders read this |
| 1 | pump 0/1 | PLC actuator output |
| 2 | gate 0–100 % | PLC actuator output |
| 3 | setpoint_low ×10 | control parameter (default 30 %) — falsifiable |
| 4 | setpoint_high ×10 | control parameter (default 80 %) — falsifiable |
| 5 | reported/HMI level ×10 | what the operator sees — **falsifiable** (A2/A3) |
| 6 | safety_inhibit 0/1 | PLC software-trip enable — **writable, defeatable** (A4) |

Safety channel (`127.0.0.1:5021`): `S0` true level → SIS, `S1` SIS trip. Bands:
operate 30–80 %, DANGER 90 %, SPILL 99 %.

### 1.4 The attack chain (ATT&CK for ICS) — `attacker/` (stdlib, Python 3.6-compatible)
| # | Script | Technique(s) | What it does |
|---|--------|--------------|--------------|
| 0 | [`recon_read.py`](attacker/recon_read.py) | T0846, T0888, T0801 | TCP/Modbus scan, device + register enumeration, live level read (read-only) |
| 1 | [`attack1_unauthorized_write.py`](attacker/attack1_unauthorized_write.py) | T0831, T0836, T0855 | FC16 rewrite setpoints + FC06 force pump on / gate shut → drive overflow |
| 2 | [`attack2_manipulation_of_view.py`](attacker/attack2_manipulation_of_view.py) | T0832 (+T0831) | drive level up while continuously overwriting reg 5 with a safe value |
| 3 | [`attack3_stealth_drift.py`](attacker/attack3_stealth_drift.py) | T0832, T0831 | crack the gate to a computed partial opening — slow creep under a frozen HMI |
| 4 | [`attack4_inhibit_safety.py`](attacker/attack4_inhibit_safety.py) | **T0836** → impact **T0837/T0880** (+T0831/T0832) | write reg 6 = 1 to disable the PLC trip, then drive past the spill line |

### 1.5 The defenses — `defense/` (HIGH DAM only)
1. **Modbus write IDS** — [`modbus_ids.py`](defense/modbus_ids.py). Scapy sniff;
   alerts on write FCs (5/6/15/16/22/23) from a non-allow-listed source; reads
   benign by design. Detection only.
2. **Physics detector** — [`physics_detector.py`](defense/physics_detector.py).
   Predicts the level's rate of change from pump/gate + the known plant model,
   integrates over a sliding window (NumPy `trapz`), alerts when the *reported*
   change diverges. Catches manipulation of view the IDS can't see. Uses no
   trusted true-level feed (true level only annotates alerts).
3. **Independent SIS** — [`sis.py`](defense/sis.py). The only *preventive*
   control: reads true level on the isolated channel, trips on an **absolute**
   threshold (so slow drift can't hide), latching with hysteresis, engages the
   relief regardless of PLC/attacker. Un-inhibitable from the control net.
- **Boundary analysis** — [`sweep_drift.py`](defense/sweep_drift.py): discrete-
  event race (dam vs attacker vs detector, jittered clocks) locating the drift
  rate / attacker write-speed at which the rate-based detector is blinded
  (~3.33 %/s), validated against a live run.

### 1.6 Impact / awareness layer — `impact/`
[`capture.py`](impact/capture.py) (Modbus observer + scenario orchestrator),
[`consequence.py`](impact/consequence.py) (derivation model), and
[`impact_panel.py`](impact/impact_panel.py) derive a **Dam → Generation →
Region** cascade from real captured level traces: GRAND overflow → generation
lost → regional impact (red); HIGH contained (green).

### 1.7 Metrics & evaluation — `metrics/`
[`run_trials.py`](metrics/run_trials.py) runs each attack ×{GRAND,HIGH}×N=10 +
a normal-op cell (**90 real runs**, fresh dam per trial), measuring IDS/physics
detection & latency, peak level, spill/prevented; [`ids_probe.py`](metrics/ids_probe.py)
(de-duplicated loopback sniff); [`aggregate.py`](metrics/aggregate.py) (mean±sd
table + error-bar plot); [`navigator_layer.py`](metrics/navigator_layer.py)
(ATT&CK for ICS Navigator JSON). **Headline result (`data/mvp8_results.csv`):**
HIGH detection 100 % every attack (IDS 0.3–0.5 s, physics 1.3–4.0 s), 0 % FP on
10 normal trials; A1–3 impact capped ~90–91 % on *both* dams by the BPCS trip
(**detection** story); A4 → GRAND spills 100 %, only HIGH's SIS holds 0 %
(**prevention** story). Lesson: **BPCS-vs-SIS separation** (IEC 61511 / ISA 84;
cf. Triton/TRISIS 2017). 5/8 techniques detected; 3 recon techniques missed by
design. Two-VM procedure documented (`metrics/README.md`) but **not executed**.

### 1.8 Live dashboard — `dashboard/` (MVP 10)
Flask + SSE, ISA-101 high-performance-HMI style; one-command launcher
[`run_dashboard.py`](dashboard/run_dashboard.py) → `http://127.0.0.1:8080`.
[`app.py`](dashboard/app.py) polls both dams' registers + the SIS channel and
tails the real IDS/physics/SIS + attack logs; [`attack_scenario.py`](dashboard/attack_scenario.py)
loops the real attacks. Panels: SVG process mimic, analog gauge, TRUE-vs-reported,
SOC alert feed with ATT&CK IDs, GRAND-vs-HIGH split, cascade, ATT&CK coverage
mini-map. Honest attribution: A4 is T0836 (reg-6 modify); a technique is credited
detected only when a real detector alert tied to that attack fires in its window.

### 1.9 Packaging & dataset
[`REPORT.md`](REPORT.md) (thesis-style), [`README.md`](README.md),
[`demo.py`](demo.py) (one-command live + metrics), [`requirements.txt`](requirements.txt),
committed `data/` (trial measurements, results, Navigator layer, A4 captures)
and `figures/`. `CLAUDE.md` holds the MVP 1–10 build log. 14 commits on `main`.

---

## Part 2 — Critical gap analysis

Where it is strong, and where an ICS-security examiner, a hiring security
engineer, or a comparison against a top open testbed (e.g. **GRFICS**, the
**SWaT/WADI/HAI** datasets, a real OT SOC) would find it thin.

### 2.1 Real strengths (keep leaning on these)
- **Clean controlled experiment.** One engine, A/B twin, single-variable design —
  rare rigor for a student testbed; every result is attributable.
- **Genuinely real data discipline.** Real Modbus writes, real packet sniff, real
  detector math; a development artifact (write-ordering) was caught and reported
  honestly — this reads as scientific maturity.
- **A real conceptual result, not a feature list.** The detection-vs-prevention
  split and BPCS-vs-SIS independence (tied to Triton) is a graduate-level thesis,
  not "I ran some attacks."
- **Statistical honesty.** N=10 mean±sd, an FP baseline, limitations stated
  plainly, ATT&CK mapping including the *missed* techniques.

### 2.2 Gaps & weaknesses
1. **Simulated PLC, single protocol.** The PLC is a Python loop, not a real
   soft-PLC; only Modbus/TCP. GRFICS runs **OpenPLC** + a real HMI (ScadaBR) over
   a realistic process. No DNP3 / S7comm / EtherNet-IP / OPC-UA / IEC-104. An
   examiner may read the control layer as "a simulation of a PLC," not a PLC.
2. **No network realism / Purdue model.** Everything is loopback; no Level 0–3.5
   zoning, no DMZ, no firewall/conduit, no segmentation to defeat. Real OT
   architecture (and IEC 62443 zones/conduits) is absent.
3. **No industry blue-team tooling.** Detection is bespoke Python. No **Suricata/
   Zeek** with Modbus rules, no **SIEM** (ELK / Wazuh / Splunk), no multi-source
   **alert correlation** — the things a real SOC actually runs and that look
   strong on a CV.
4. **Recon is undetected.** Passive recon (T0846/T0888/T0801) is red by design;
   there is no **deception** (honeypot PLC / honeytokens) — a known, named gap
   (`REPORT.md` §7; OWASP OT Top 10 lists security monitoring/deception).
5. **No ML / no ROC-PR evaluation.** Detectors are threshold/allow-list rules
   evaluated only as 100 %/0 % at one operating point. No learned anomaly
   detector, no ROC/precision-recall curve, no threshold-sweep — the quantitative
   evaluation examiners now expect from an ICS-IDS project.
6. **Evidence base is loopback-only.** All 90 trials are on `lo` with a de-dup
   hack; the two-VM run that would make the numbers "real network" is documented
   but **not executed**, so a skeptic can discount them.
7. **No reusable dataset artifact.** There are aggregate CSVs but no **labeled,
   replayable PCAP dataset** with a datasheet — the kind of citable artifact that
   SWaT/WADI/HAI are known for and that would let others reproduce/extend.
8. **Thin standards/compliance framing.** IEC 61511 is invoked for the SIS, but
   there is no mapping to **IEC 62443** (zones/conduits, security levels,
   foundational requirements) or **NIST SP 800-82** — the frameworks an assessor
   grades against.
9. **Adversary emulation is ad-hoc.** Custom scripts, not an ATT&CK **emulation
   plan** or a recognized framework (e.g. **MITRE CALDERA for OT**), and no
   reproduction of a documented malware TTP chain (**FrostyGoop** speaks Modbus —
   directly in scope; **Triton** targets the SIS).
10. **Shallow consequence physics.** Spill is a boolean flag; no equipment-damage,
    flood, or irreversible-state dynamics (acknowledged in §7).
11. **No defender hardening deliverable / formal threat model.** No STRIDE model
    or attack tree, and no "what a real operator should do" mitigation playbook.
12. **Dashboard is one view.** No attacker/defender split, no incident **record &
    replay**, no PCAP-driven replay — all live-only.

---

## Part 3 — Prioritized MVP backlog (11+)

Ranked best **impact-to-effort** first. Impact is weighted for *a graduation
project and a CV* (examiner credibility + recognizable skills). Each MVP keeps
the house rules: **real data only**, **attacker scripts stay Python
3.6.3-compatible**, **one MVP → verify step → commit**, **generic/educational
framing**, **flag any artifacts/limitations honestly**.

> Quick-win note: **MVP 11** and **MVP 20** are mostly writing + a diagram
> (near-zero code risk) and each lifts examiner-perceived rigor a lot — ideal
> first picks or gap-fillers between the heavier engineering MVPs.

---

### MVP 11 — Standards mapping: IEC 62443 + NIST SP 800-82 + Purdue zones/conduits
**Adds:** a `STANDARDS.md` (and a zones/conduits diagram + a `data/` mapping
table) that recasts the existing architecture and defenses in the language
assessors grade against: Purdue Level 0–3.5 placement of every component, IEC
62443 zones & conduits with a conduit for the control net and an isolated zone
for the SIS, the relevant **Foundational Requirements** (FR1–FR7) each defense
supports, a target **Security Level (SL-T)**, and NIST SP 800-82 control
families. **Why stronger:** turns an ad-hoc lab into something an ICS auditor can
read; demonstrates standards fluency — one of the highest-signal things on an
OT-security CV — for almost no engineering risk.
**Impact:** High · **Effort:** Low · **Deps:** none.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md and ROADMAP.md first; do NOT rebuild anything. Implement **MVP 11 —
> standards mapping** (documentation MVP, no behaviour change). Produce
> `STANDARDS.md` that maps the existing testbed to (a) the **Purdue model** —
> place physics/actuators (L0), PLC (L1), HMI/SIS logic (L2), the dashboard/SOC
> (L3), with the SIS on an isolated safety zone; (b) **IEC 62443** zones &
> conduits (draw an ASCII or committed-SVG zone/conduit diagram: control zone,
> safety zone, the Modbus conduit; note the reg-6 interlock as a defeatable
> cross-zone control and the SIS as the independent zone), map each of the 3
> defenses + the 4 attacks to the Foundational Requirements FR1–FR7, and state a
> target Security Level SL-T with justification; (c) **NIST SP 800-82 / CSF**
> control families the defenses realize. Keep framing generic/educational and
> every claim honest — map only what the code actually does, and mark
> aspirational items as "not implemented (see ROADMAP)". Add a committed mapping
> table under `data/` if useful, link STANDARDS.md from README.md + REPORT.md,
> update CLAUDE.md's progress log, verify the docs render, and commit. Report
> what you mapped and any claims you deliberately did NOT make.

---

### MVP 12 — Deception layer: honeypot registers + honeytokens (close the recon gap)
**Adds:** a fourth defense that makes passive recon *loud*. Decoy holding
registers / a decoy "engineering-station" identity and a **read-aware** detector
that alerts when anyone reads the decoy registers or enumerates the device —
turning T0846/T0888/T0801 from red to legitimately detected, with the honest
caveat that detection is via deception, not the write-IDS. **Why stronger:**
directly closes the project's own stated gap (`REPORT.md` §7), implements an
OWASP-OT-Top-10 monitoring/deception control, and upgrades the ATT&CK Navigator
from 5/8 to 8/8 with real evidence. Great narrative beat: "we added the cheapest
high-value control and re-measured."
**Impact:** High · **Effort:** Med · **Deps:** touches `defense/`, `metrics/navigator_layer.py`, dashboard coverage map.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md and defense/modbus_ids.py first; do NOT rebuild anything.
> Implement **MVP 12 — deception layer** as HIGH DAM defense #4. Add decoy
> holding registers (e.g. a plausible but unused "pump2/aux setpoint" block) that
> no legitimate client ever touches, and a honeytoken/deception detector
> (`defense/honeypot.py`) that raises a HIGH-confidence alert when any source
> READS the decoy registers or performs device/register enumeration — real
> detection from real sniffed/polled traffic, nothing fabricated; if no one
> touches the decoys it stays silent. The recon script already reads broadly;
> show it tripping the decoy. Credit T0846/T0888/T0801 as detected ONLY from a
> real decoy-read alert (same honesty rule as MVP 10's T0836 attribution). Add an N=10
> metrics cell for recon detection + its own false-positive check (legit polling
> must NOT trip it), regenerate the ATT&CK Navigator layer (now up to 8/8 with
> provenance), and wire a "DECEPTION" source into the dashboard SOC feed +
> coverage map. Keep attacker scripts Python 3.6.3-compatible and framing
> generic/educational. Verify end-to-end (recon trips it; normal ops don't),
> update README/REPORT/CLAUDE.md, and commit. Report the measured recon-detection
> rate, the FP result, and exactly what provenance backs each newly-green
> technique.

---

### MVP 13 — ML anomaly detection + rigorous ROC / precision-recall evaluation
**Adds:** an unsupervised anomaly detector (e.g. Isolation Forest or a small
autoencoder over the telemetry/`metrics` traces) trained only on normal
operation, evaluated against the attack traces with a proper **ROC curve, PR
curve, AUC, and a threshold sweep**, compared head-to-head against the physics
detector. **Why stronger:** adds the ML + quantitative-evaluation dimension
examiners now expect from an IDS project, and does it *scientifically* (train/
test split, operating-point analysis) rather than as a buzzword. Uses data that
largely already exists (`data/trials/`, plus a little more capture).
**Impact:** High · **Effort:** Med · **Deps:** `data/` traces (regenerate more via `metrics/run_trials.py`); pure host-side Python.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md, metrics/run_trials.py and defense/physics_detector.py;
> do NOT rebuild anything. Implement **MVP 13 — ML anomaly detection + ROC/PR
> evaluation** under a new `ml/` dir. Capture (or reuse `data/trials/`) a
> labelled telemetry dataset of NORMAL vs each attack from real runs only —
> features from pump/gate/reported/true rate etc., labels from the known attack
> windows (document how labels are assigned; no fabricated samples). Train an
> unsupervised detector (Isolation Forest and/or a small autoencoder, scikit-
> learn/NumPy) on NORMAL only, score the held-out attack+normal data, and produce
> ROC + precision-recall curves, AUC, and a threshold sweep saved to
> `figures/ml_roc.png` / `figures/ml_pr.png` with the numbers committed under
> `data/`. Compare against the physics detector at its operating point on the
> same test set (one honest table). Use a real train/test split and report
> limitations (small N, in-lab data, possible leakage) plainly — do not oversell
> AUC. Keep framing generic/educational; attacker scripts stay Python
> 3.6.3-compatible (unchanged). Verify the pipeline reruns from the committed
> data, add an `ml/README.md`, update README/REPORT/CLAUDE.md, and commit. Report
> AUC, the chosen operating point, and how ML compares to the physics detector.

---

### MVP 14 — Executed two-VM validation + PCAP capture (the official evidence base)
**Adds:** actually running the documented two-host procedure (attacker VM →
victim over a real interface, IDS sniffing that NIC, no loopback de-dup),
capturing PCAPs, re-running the N=10 metrics on the real path, and promoting
those to the headline numbers. **Why stronger:** removes the single biggest
credibility caveat in the report ("numbers are loopback-only"); "validated on a
real two-host network, PCAPs provided" is exactly what a skeptical examiner wants.
**Impact:** High · **Effort:** Med · **Deps:** two hosts/VMs on one segment (the environment constraint that blocked it before — only attempt when that is available).

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md and metrics/README.md; do NOT rebuild anything. Implement
> **MVP 14 — executed two-VM validation**. Precondition: a real attacker host and
> victim host share one segment (e.g. ens33); if that is NOT available in this
> environment, STOP and report that honestly rather than faking it. On the real
> path: run the dam + defenses on the victim with the IDS sniffing the physical
> NIC (no loopback de-dup), drive the real attacker scripts (unchanged, Python
> 3.6.3-compatible) from the attacker host, capture full PCAPs per scenario to
> `data/pcaps/`, and re-run the N=10 metrics harness over the real network.
> Compare two-VM vs loopback numbers in one honest table (expect small latency
> differences; flag any). Promote the two-VM results to the report's headline
> with provenance, keep the loopback run as a documented cross-check, and never
> fabricate a number you did not measure. Keep framing generic/educational.
> Verify, update README/REPORT/CLAUDE.md + metrics/README.md, and commit. Report
> the real-network detection rates/latencies and every delta from loopback.

---

### MVP 15 — Replayable labelled PCAP dataset + datasheet
**Adds:** a curated, labelled network+telemetry dataset (normal + each attack)
published with a **datasheet-for-datasets**, a label schema, and a `replay/`
script so anyone can re-feed the traffic to the detectors offline. **Why
stronger:** a reusable, citable research artifact (the thing SWaT/WADI/HAI are
famous for) — turns the project from "a demo" into "a dataset others can build
on," which is strong for both a thesis and a CV/portfolio.
**Impact:** Med-High · **Effort:** Med · **Deps:** best after MVP 14 (needs clean real-path PCAPs); can bootstrap from loopback captures otherwise.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md and metrics/README.md; do NOT rebuild anything. Implement
> **MVP 15 — labelled replayable dataset**. From REAL captured runs only (prefer
> MVP 14 PCAPs; else loopback with the doubling documented), assemble a dataset
> under `dataset/`: per-scenario PCAP + aligned telemetry CSV + a label file
> marking the attack windows and ATT&CK technique per interval (document exactly
> how labels are derived from the known scenario timing — no invented packets).
> Write a `dataset/DATASHEET.md` (datasheet-for-datasets style: motivation,
> composition, collection process, labelling, limitations, licence, "educational/
> fictional — not a real facility"). Provide `dataset/replay.py` that re-feeds a
> capture to the physics/ML detectors offline and reproduces the detection
> result, proving the dataset is self-contained. Keep sizes sane (document any
> trimming); attacker scripts stay Python 3.6.3-compatible. Verify replay
> reproduces the committed detection outcome, update README/REPORT/CLAUDE.md, and
> commit. Report the dataset contents, label schema, and the replay check result.

---

### MVP 16 — Real IDS (Suricata) + SIEM (ELK/Wazuh) with cross-source correlation
**Adds:** industry blue-team tooling in front of the lab — **Suricata/Zeek** with
Modbus rules generating EVE/JSON, shipped to a **SIEM** (ELK or Wazuh), with a
correlation rule that fuses IDS + physics + SIS + deception alerts into a single
ranked incident. **Why stronger:** puts recognizable SOC tools and real detection
engineering on the CV and demonstrates alert correlation (not just point
detectors). The current bespoke detectors become *inputs* to a real pipeline.
**Impact:** High · **Effort:** High · **Deps:** Suricata + an ELK/Wazuh stack (docker-compose); heavier environment setup.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md and defense/modbus_ids.py; do NOT rebuild anything.
> Implement **MVP 16 — real IDS + SIEM pipeline** under `siem/`. Stand up
> **Suricata** (or Zeek) with Modbus rules that detect the write/inhibit activity
> on the control conduit, emitting EVE/JSON from REAL captured or live traffic;
> ship Suricata + the existing IDS/physics/SIS/deception logs into an **ELK or
> Wazuh** stack via docker-compose; write a correlation rule that fuses multi-
> source alerts for one attack into a single ranked incident (e.g. unauthorized
> write + physics mismatch + inhibit + SIS trip → one high-severity case). Prove
> it end-to-end on a real attack run and capture a dashboard screenshot to
> `figures/`. Document the stack as reproducible (compose + rule files committed;
> no secrets). Keep the bespoke detectors as feeds (do not delete them); attacker
> scripts stay Python 3.6.3-compatible. Keep framing generic/educational. Verify
> an attack produces one correlated incident, update README/REPORT/CLAUDE.md, and
> commit. Report the Suricata rule(s), the correlation logic, and the incident it
> produced.

---

### MVP 17 — Adversary emulation: a documented malware-chain run + ATT&CK emulation plan
**Adds:** orchestrate the existing attacks into a single, timed **emulation plan**
that reproduces the *TTP sequence* of a documented Modbus-speaking threat
(FrostyGoop-style: reach the control net → enumerate → manipulate field-device
registers → impact) and/or the Triton goal (go after the safety layer), with a
written emulation plan mapping each step to ATT&CK for ICS and to the project's
detections. Optionally wrap it as a **CALDERA for OT** ability set. **Why
stronger:** reframes the ad-hoc scripts as structured, threat-intel-driven
adversary emulation — a named, in-demand skill — while staying fully in the
existing (safe, fictional) lab.
**Impact:** Med-High · **Effort:** Med · **Deps:** builds on existing attacker scripts; CALDERA integration optional/stretch.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md and the attacker/ scripts; do NOT rebuild anything.
> Implement **MVP 17 — adversary emulation**. Write `emulation/PLAN.md`: a
> generic, threat-informed emulation plan that sequences the EXISTING attacks
> into a documented kill-chain abstracted from public reporting on Modbus-speaking
> ICS malware (e.g. FrostyGoop's field-device Modbus manipulation) and the Triton
> safety-targeting goal — abstracted TTPs only, nothing facility-specific, no real
> malware code. Map each phase to ATT&CK for ICS and to which project detection
> fires. Add `emulation/run_chain.py` that orchestrates the real attacker scripts
> in that order against HIGH and GRAND with timing, logging each phase (real runs
> only; reuse the dashboard attack-log format so the live dashboard narrates it).
> Keep attacker scripts Python 3.6.3-compatible and the orchestration honest about
> what is emulated vs real. Optional stretch: express the chain as MITRE CALDERA-
> for-OT abilities. Keep framing generic/educational and explicitly non-
> attributional. Verify the chain runs end-to-end against both dams, update
> README/REPORT/CLAUDE.md, and commit. Report the phase→ATT&CK→detection mapping
> and what is emulation vs live.

---

### MVP 18 — Real soft-PLC (OpenPLC) + optional second protocol
**Adds:** replace (or mirror) the Python PLC with **OpenPLC** running real ladder/
ST logic and serving Modbus, so attacks hit an actual soft-PLC; optionally expose
a second industrial protocol (DNP3 / S7comm / OPC-UA) to broaden the attack
surface. **Why stronger:** closes the biggest realism gap and reaches GRFICS-level
credibility — "attacks a real soft-PLC" is a materially stronger claim than
"simulated PLC." **Risk:** largest refactor; the physics↔PLC bridge and the
single-engine A/B property must be preserved.
**Impact:** High · **Effort:** High · **Deps:** OpenPLC runtime; careful rework of `high_dam.py` boundaries.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md, ROADMAP.md and high_dam.py; do NOT rebuild the physics or attacks.
> Implement **MVP 18 — OpenPLC soft-PLC**. Move the control logic into **OpenPLC**
> (ladder/ST) running the Modbus server, and keep `high_dam.py`'s physics as the
> process that reads actuator coils/registers from OpenPLC and writes back the
> level — a clean physics↔PLC bridge over Modbus. Preserve the project's core
> invariants: the SAME control logic drives HIGH and GRAND (single-variable A/B),
> the register map stays compatible so the EXISTING attacker scripts (Python
> 3.6.3-compatible, unchanged) and detectors still work, and the independent SIS
> stays isolated. Re-verify the full attack chain and re-run the N=10 metrics on
> the soft-PLC; report any behaviour deltas honestly (timing, trip behaviour).
> Optional stretch: expose one additional protocol (DNP3/S7/OPC-UA) and add a
> recon/attack step for it. Keep framing generic/educational. Commit only after
> the chain + metrics pass on OpenPLC, update README/REPORT/CLAUDE.md, and report
> what changed and what stayed invariant.

---

### MVP 19 — Dashboard 2.0: attacker/defender split-view + incident record & replay
**Adds:** a red/blue split view (attacker's intent/steps vs defender's alerts &
response) and the ability to **record** a live run to a file and **replay** it in
the dashboard later (and drive a replay from a captured PCAP/telemetry trace).
**Why stronger:** makes the demo self-contained and repeatable without the live
stack (great for a viva/defence and a portfolio video), and the dual narrative
communicates the detection-vs-prevention story far better.
**Impact:** Med · **Effort:** Med · **Deps:** builds on MVP 10 dashboard; pairs well with MVP 15's dataset/replay.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> ROADMAP.md and the dashboard/ code; do NOT rebuild the backend data sources.
> Implement **MVP 19 — dashboard record & replay + red/blue split**. Add a
> recorder that serializes the real SSE state stream of a live run to a file under
> `dashboard/recordings/`, and a replay mode that re-plays a recording (or a
> committed dataset/PCAP trace from MVP 15) through the SAME frontend with a
> timeline scrubber — clearly badged "REPLAY" so it is never mistaken for live.
> Add an attacker/defender split view: one side shows the current attack
> phase/intent (from the real attack log), the other the defender alerts + SIS
> response, side by side. Keep the real-data-only rule: replay only ever shows
> data that was really recorded; nothing synthesized. Keep framing generic/
> educational and attacker scripts untouched. Verify record→replay reproduces a
> real incident faithfully, update README/CLAUDE.md, and commit. Report the
> recording format and that replay matches the live run.

---

### MVP 20 — Mitigation & hardening playbook + STRIDE threat model / attack trees
**Adds:** a `THREATMODEL.md` (STRIDE over the trust boundaries + attack trees for
the 4 attacks) and a `HARDENING.md` defender playbook (segmentation, allow-listing,
read-side monitoring, SIS independence, patch/credential hygiene) tied to each
demonstrated attack and to IEC 62443 / NIST controls. **Why stronger:** closes the
loop from "here's the attack" to "here's what a real operator does about it" —
the defensive-maturity signal examiners and employers look for — at low
engineering cost. Pairs naturally with MVP 11.
**Impact:** Med-High · **Effort:** Low · **Deps:** strongest after MVP 11; otherwise standalone.

> **BUILD PROMPT —**
> Resuming the HIGH DAM / GRAND DAM ICS lab in ~/high-dam. Read CLAUDE.md,
> REPORT.md and ROADMAP.md; do NOT change any behaviour. Implement **MVP 20 —
> threat model + hardening playbook** (documentation MVP). Write `THREATMODEL.md`:
> a STRIDE analysis over the testbed's trust boundaries (control net, safety net,
> HMI, SOC) and an attack tree for each of the 4 attacks showing the goal, the
> steps, and which control breaks each branch. Write `HARDENING.md`: a prioritized
> defender playbook mapping every demonstrated attack to concrete mitigations
> (network segmentation / conduits, write allow-listing + authentication, read-
> side / deception monitoring, independent SIS, credential & patch hygiene),
> cross-referenced to IEC 62443 / NIST SP 800-82 (and STANDARDS.md if MVP 11 is
> done). Every mitigation must trace to something the lab actually demonstrates or
> to a clearly-labelled recommendation; keep it generic/educational, no facility-
> specific advice. Link both from README/REPORT, update CLAUDE.md, verify the docs
> render, and commit. Report the attack→mitigation→standard matrix.

---

## Part 4 — Suggested sequencing

- **Fast credibility, low risk (do first):** MVP 11 (standards) → MVP 20 (threat
  model + hardening). Two writing-heavy MVPs that sharply raise examiner-perceived
  rigor with almost no code risk.
- **Technical depth (the strongest single additions):** MVP 12 (deception closes
  the named recon gap) → MVP 13 (ML + ROC/PR evaluation).
- **Evidence & reuse:** MVP 14 (executed two-VM, if two hosts are available) →
  MVP 15 (labelled dataset) → MVP 19 (record/replay demo).
- **Heavy realism (bigger bets):** MVP 16 (Suricata + SIEM) and MVP 18 (OpenPLC);
  MVP 17 (adversary emulation) can slot in once the chain is stable.

Each remains independently shippable and reversible; pick by what the
graduation rubric weights most (standards & evaluation rigor usually win per hour
spent).
