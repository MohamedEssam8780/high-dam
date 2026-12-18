# HIGH DAM — an ICS/OT water-control security testbed

A small, **fully isolated, educational** testbed for industrial-control (ICS/OT)
security. It simulates a **water-control system** — reservoir physics, a PLC, a
Modbus/TCP server, an operator HMI, and an independent safety system — and runs a
five-attack chain (plus reconnaissance) against it with **real Modbus traffic**, so you
can study how detection and safety defenses actually hold up. Two identical dams
run side by side: **HIGH DAM** (defended) and **GRAND DAM** (undefended), so every
result is a direct contrast. Everything is generic and fictional.

> ⚠️ **Isolated lab · educational · not real infrastructure.** This is a
> self-contained simulation for learning to *defend* ICS. It is not connected to,
> does not model, and must not be used against any real facility, device, or
> network. The included attacker scripts only target the simulated dam on your
> own machine/lab network. Techniques are abstracted from public threat
> intelligence (MITRE ATT&CK for ICS, CISA, Dragos) purely to test defenses.

---

## Architecture

```
            ATTACKER (Modbus/TCP)                 DEFENSES  (HIGH DAM only)
                    │                             ┌───────────────────────────────┐
                    ▼  :5020 (control network)    │ ① Modbus IDS   unauthorized   │
   ┌───────────────────────────────────┐          │                writes         │
   │  PLC  ──reg0 true level──► physics │          │ ② Physics Det. forged view    │
   │  bang-bang + reg6 software safety  │          │ ③ Honeypot    detects recon   │
   │  reg5 reported ──► HMI (operator)  │          │ ④ Alarm mon.  detects dark   │
   │                                    │          │ ⑤ Independent prevents spill │
   │                                    │          │    SIS                         │
   └───────────────┬───────────────────┘          └───────────────────────────────┘
                   │  true level
       ╔═══════════▼═══════════════════╗     HIGH DAM = defenses enabled
       ║ SIS  :5021 isolated loopback  ║     GRAND DAM = same engine, defenses OFF
       ║ absolute trip ≥90% → relief   ║
       ║ (un-inhibitable from control) ║     Registers: 0 true level · 1 pump · 2 gate
       ╚═══════════════════════════════╝     3/4 setpoints · 5 reported/HMI · 6 safety_inhibit · 16 danger-alarm
```

The PLC's reg-6 trip is a **control-layer (BPCS)** safety — writable from the
control network, hence defeatable. The **SIS** is a separate, isolated safety
layer the attacker cannot reach, and it is **fail-safe** (a lost safety
measurement trips rather than holding "safe"). That separation is the project's
headline lesson (see [REPORT.md](REPORT.md)).

> **Honesty note.** "Independent" here means a **logical/process separation in a
> single-host software simulation** (separate Modbus context, isolated loopback
> port, separate sensor path and decision process) that illustrates the IEC 61511
> / ISA 84 BPCS-vs-SIS principle — **not** physical separation and **not** a
> certified SIL-rated SIS. Failure modes are tested in `tests/test_sis.py`.

---

## Quickstart

Requires Python 3.12 + a venv with `pymodbus`, `scapy`, `numpy`, `matplotlib`,
`flask` — `python3 -m venv venv && venv/bin/pip install -r requirements.txt`
(the attacker scripts are stdlib-only / Python 3.6-compatible).

```bash
# 1) Run the defended dam (control :5020 + isolated SIS :5021) and its SIS
venv/bin/python high_dam.py
venv/bin/python defense/sis.py --port 5021
#    ...or the undefended twin
venv/bin/python grand_dam.py

# 2) Defenses (HIGH DAM host)
sudo venv/bin/python defense/modbus_ids.py --iface lo          # write IDS
venv/bin/python defense/physics_detector.py --port 5020        # forged-view detector

# 3) Attacks (run against the dam; from the attacker VM use its IP)
python3 attacker/recon_read.py            127.0.0.1    # recon (T0846/T0888/T0801)
python3 attacker/attack1_unauthorized_write.py 127.0.0.1   # T0831/T0836/T0855
python3 attacker/attack2_manipulation_of_view.py 127.0.0.1 # T0832
python3 attacker/attack3_stealth_drift.py 127.0.0.1 --drift 3.0
python3 attacker/attack4_inhibit_safety.py 127.0.0.1       # T0836 (disable trip) + overflow
python3 attacker/attack5_alarm_suppression.py 127.0.0.1    # T0878 (suppress danger alarm)

# 4) Metrics (N=10 real trials/cell) and the ATT&CK for ICS layer
sudo venv/bin/python metrics/run_trials.py --trials 10 --fresh
venv/bin/python metrics/aggregate.py
venv/bin/python metrics/navigator_layer.py
```

### One-command demo

```bash
./demo.py            # live end-to-end scenario + rebuild metrics & figures (~1 min)
./demo.py --full     # also re-run the 90 real metric trials (sudo, ~17 min)
```

### Live web dashboard

One command brings up the whole testbed (both dams, the HIGH DAM defenses, a
real looping attack scenario) plus a Flask + Server-Sent-Events operations
dashboard in an **ISA-101 high-performance-HMI** style (muted base; saturated
color reserved for alarms):

```bash
./dashboard/run_dashboard.py          # then open http://127.0.0.1:8080
./dashboard/run_dashboard.py --no-ids # skip the sudo Scapy IDS
./dashboard/run_dashboard.py --port 9000
```

Every panel reads **real data** — live Modbus holding registers from both dams
and HIGH's isolated SIS channel, plus the actual IDS / Physics-Detector / SIS
alert logs. It shows the process mimic, an analog level gauge, **TRUE (sensor)
vs HMI-reported** level (so Attack 2/3's manipulation of view is visible), a live
SOC alert feed with ATT&CK-for-ICS IDs, the GRAND-vs-HIGH split, the Dam →
Generation → Region cascade, and an ATT&CK coverage mini-map. `Ctrl+C` tears
everything down. Nothing is fabricated: if a dam or log is absent, that panel
simply shows no data.

The tabs are grouped in reading order (MVP13):

| Group | Tab | What it shows |
|---|---|---|
| Start here | **Overview** (default) | The whole fictional site as one engineering drawing (vendor zone, DMZ, dam control and safety zones, a single-line grid, the Lowmarsh fuel facility as a P&ID), the measured findings and a detect/prevent/mitigate/recover matrix |
| Recorded experiments | **Propagation experiment** | Step through any of the 80 recorded runs: violet cyber path vs aqua energy path, supply/demand chart, loads, reach by defense setup |
| | **Architecture** | Cyber access architecture (from the model) and energy dependency, a 9-step walkthrough of any recorded run, plus the live Purdue drawing of the dam |
| | **Defense evidence** | Attack × defense scorecard (live cells + 90-trial aggregate), early warning |
| Live testbed | **Live operations**, **Live grid impact** | Operator view vs SOC view, attack console, alerts; live threshold grid map |

A **Dark** button switches the whole site to a selected dark control-room palette. UI regression
test (needs the dashboard running): `venv/bin/python tests/ui/ui_smoke.py --url http://127.0.0.1:8080`.

> **ATT&CK coverage, honestly attributed.** Attack 4 is **T0836 Modify
> Parameter** — it writes reg 6 to switch the PLC's safety-trip *enable* off —
> aiming at the impacts **T0837 Loss of Protection** / **T0880 Loss of Safety**.
> The write-IDS detects that reg-6 write directly (its generic write set is
> T0831/T0836/T0855). A technique is credited **detected only from a real
> detector alert tied to that attack inside its own window** (per-event
> attribution — see `dashboard/app.py`), never a global ever-fired flag, so the
> IDS firing for A1 can never credit A4. The impacts T0837/T0880 are shown
> **prevented** (not "detected") because the independent SIS averts them.
> (**T0878 Alarm Suppression** is a separate technique, realised by Attack 5.)

---

## Results

The committed MVP8 trial matrix covers A1–A4 (N = 10 per cell); A5 was added
later and is not included in this matrix. Rates and means below are rebuilt
from [`data/mvp8_results.csv`](data/mvp8_results.csv). Latencies and peaks are
mean ± population SD; `—` means the detector/layer was not deployed.

| Attack | Dam | IDS rate | IDS latency (s) | Physics rate | Physics latency (s) | Peak level (%) | Spill rate | SIS intervention |
|--------|-----|---------:|:---------------:|-------------:|:------------------:|:--------------:|-----------:|-----------------:|
| A1 unauthorized write | GRAND | — | — | — | — | 91.09 ± 0.03 | 0 % | — |
| A1 unauthorized write | HIGH | 100 % | 0.16 ± 0.18 | 100 % | 2.54 ± 0.41 | 90.87 ± 0.16 | 0 % | 100 % |
| A2 manipulation of view | GRAND | — | — | — | — | 90.43 ± 0.28 | 0 % | — |
| A2 manipulation of view | HIGH | 100 % | 0.13 ± 0.10 | 100 % | 1.18 ± 0.17 | 90.43 ± 0.28 | 0 % | 100 % |
| A3 stealth drift | GRAND | — | — | — | — | 90.12 ± 0.06 | 0 % | — |
| A3 stealth drift | HIGH | 100 % | 0.08 ± 0.03 | 90 % | 4.48 ± 1.81 | 90.15 ± 0.08 | 0 % | 100 % |
| A4 disable safety trip | GRAND | — | — | — | — | 100.00 ± 0.00 | 100 % | — |
| A4 disable safety trip | HIGH | 100 % | 0.14 ± 0.12 | 100 % | 2.73 ± 0.83 | 91.01 ± 0.07 | 0 % | 100 % |
| normal (baseline) | HIGH | 0 % | — | 0 % | — | 80.77 ± 0.31 | 0 % | 0 % |

Two complementary findings:

- **Attacks 1–3 = detection.** HIGH's IDS detected every write; the Physics
  Detector detected 90–100 % in the trials. GRAND DAM has no detectors. The
  *physical* impact is capped on **both** by the PLC's control-layer software
  limit — realistic, and it means 1–3 are about *seeing* the attack.
- **Attack 4 = prevention.** The attacker disables that control-layer safety
  (ATT&CK **T0836 Modify Parameter**, aiming at **T0837 Loss of Protection /
  T0880 Loss of Safety**), so only HIGH DAM's **independent SIS** prevents the spill
  (**0 % vs 100 %** spill rate in this dataset). Detection ≠ prevention — the lesson of
  **BPCS-vs-SIS separation** (IEC 61511 / ISA 84; cf. Triton/TRISIS, 2017).

The defense ablation uses 10 real HIGH DAM A4 trials per configuration
([`data/mvp11_ablation_results.json`](data/mvp11_ablation_results.json)).
Every configuration without the SIS spills in every trial; every configuration
including the SIS has no spills:

| Enabled defenses | IDS detection | Physics detection | SIS intervention | Spill rate | Peak level (%) |
|------------------|--------------:|------------------:|-----------------:|-----------:|:--------------:|
| none | — | — | — | 100 % | 99.92 ± 0.24 |
| IDS | 100 % | — | — | 100 % | 99.96 ± 0.12 |
| Physics Detector | — | 40 % | — | 100 % | 100.00 ± 0.00 |
| SIS | — | — | 100 % | 0 % | 91.00 ± 0.06 |
| IDS + Physics Detector | 100 % | 0 % | — | 100 % | 99.93 ± 0.21 |
| IDS + SIS | 100 % | — | 100 % | 0 % | 91.00 ± 0.06 |
| IDS + Physics Detector + SIS | 100 % | 100 % | 100 % | 0 % | 91.00 ± 0.06 |

The separate real IDS false-positive test
([`data/mvp11_fp.json`](data/mvp11_fp.json)) sent **5 allow-listed engineering
writes and produced 0 false-positive alerts**; the same test detected the rogue
source. This is distinct from the quiet-operation baseline in the MVP8 matrix.

![Detection & containment metrics](figures/mvp8_summary.png)

The impact layer applies a **Simplified Consequence Model** (threshold-derived,
not a power-flow model: the generation MW is the real P=ρgQHη, but the downstream
state is derived by latching thresholds) to the real captured traces — **Dam →
Generation → Region**: undefended overflow → generation lost →
regional impact (red); defended → contained (green).

![Consequence cascade](figures/impact_cascade.png)

**MITRE ATT&CK for ICS coverage:** HIGH DAM's D7 honeypot detects the three
reconnaissance techniques (T0846/T0888/T0801); the write-IDS remains silent on
reads. In the verified D7 run, the HIGH alert arrived about 0.3 s after recon
started and about 21.7 s before the first process write. GRAND DAM has no
honeypot or other defenses and detects nothing. The five active attack
techniques (T0831/T0832/T0836/T0855/T0878) are detected by the appropriate
detector on HIGH; the two A4 impact techniques (T0837/T0880) are **prevented**
by the SIS. The committed MVP8 Navigator JSON predates D7 and still labels
reconnaissance missed; it is a historical export, not the current coverage
status.
Layer JSON:
[`data/mvp8_attack_ics_navigator.json`](data/mvp8_attack_ics_navigator.json).

---

### MVP12 P1: cross-zone trust and grid consequence

A fictional third-party OT service provider (Corvane) holds a modeled remote-access
relationship into the dam's control zone. A network-isolated fictional industrial consumer
(Lowmarsh Fuel Processing Facility) draws power from the dam's grid region. Over 8 scenarios
× 10 seeds (80 in-process runs of the unmodified engine), measured results:

| Scenario | Cyber reach (assets) | Physical reach (loads short) | Lowmarsh protective shutdowns |
|---|---|---|---|
| Permissive vendor access | 4 | 3 | 10/10 |
| Monitoring only (detected 10/10, 0.85 s) | 4 | 3 | 10/10 |
| Least privilege | 2 | 0 | 0/10 |
| Segmentation (± monitoring) | 1 | 0 | 0/10 |
| **Physical only, no cyber path** | **0** | 3 | **10/10** |
| Negative control (Lowmarsh on own supply) | 0 | 2 | **0/10** |

A physical consequence crossed into a zone that no cyber transition ever reached. The shared
vendor created no path. Segmentation and least privilege prevented the consequence; monitoring
only detected it. Evidence, methodology and limitations are in
[evidence/MVP12/README.md](evidence/MVP12/README.md). Dashboard tabs: `/#xzone`, `/#gridc`.

## Why this matters — real-world motivation

This is a **generic, fictional, isolated educational testbed**. It does **not**
model any specific real facility or incident. But the *patterns* it studies are
drawn from publicly documented ICS attacks — which is why the lab maps each one
to a real case:

| Incident (year) | Pattern | Lab analogue |
|---|---|---|
| **Stuxnet** (2010) | hide the process from the operator (manipulation of view) | A2 / A3 (T0832) |
| **Ukraine grid** (2015) | unauthorized operator commands, breakers opened | A1 (T0831/T0855) |
| **Industroyer** (2016/22) | disable protective relays — *loss of protection* | A4 (T0836→T0837) |
| **Triton / TRISIS** (2017) | attack the *safety system* itself — *loss of safety* | A4 impact T0880 + the SIS |
| **Oldsmar** water (2021) | setpoint tampering (lye setpoint ×100) | A1 (setpoint writes) |
| **Pipedream** (2022) | full discovery→command→disable-safety toolkit | recon → A1–A5 |
| **FrostyGoop** (2024) | raw **Modbus/TCP** manipulation of field devices | every attack here |
| **Target / Fazio** (2013) | HVAC vendor's stolen portal credentials, then lateral movement (missing segmentation) | MVP12 vendor relationship; segmentation and least-privilege configs |
| **Havex / Dragonfly** (2013–14) | trojanized ICS vendor installers (supply chain) | T0862, deliberately **not** simulated (future work) |
| **Ukraine grid** (2015), again | VPN remote access with valid credentials, then customer outages | MVP12 T0822/T0859/T0886 path and the grid-consequence leg |
| **Shamoon** (2012) | wiper on the corporate network forced a large operational disruption | context: network breach to operational impact |
| **Triton / TRISIS** (2017), again | long dwell in IT, then the SIS engineering workstation | MVP12 P2: the independent SIS bounds the consequence |
| **Colonial Pipeline** (2021) | IT ransomware led to a precautionary OT shutdown and an economic cascade | MVP12 protective shutdown with no cyber path into the plant |

The through-line: adversaries reach the control network, issue legitimate-looking
commands, lie to the operator, and — in the worst cases — go after the protection
and safety layers. That is exactly why this lab's headline result is an
**independent safety layer the attacker cannot reach**. Full write-ups and
sources are in [REPORT.md §8](REPORT.md). *(Summaries are generic, paraphrased
from public reporting; no claim to replicate any specific incident.)*

---

## Repository layout

| Path | What |
|------|------|
| `high_dam.py` / `grand_dam.py` | the simulation engine (defended / undefended twin) |
| `attacker/` | recon + five attacks (stdlib, Python 3.6-compatible) |
| `defense/` | Modbus IDS, physics detector, honeypot, alarm monitor, independent SIS, detection-boundary sweep |
| `impact/` | consequence cascade (Dam → Generation → Region) from real traces |
| `metrics/` | N=10 real-trial harness, aggregation, ATT&CK for ICS layer, two-VM procedure |
| `dashboard/` | live Flask + SSE operations dashboard (ISA-101 HMI) reading real registers + logs |
| `data/` | committed real dataset (trial measurements, results, captured traces) |
| `figures/` | committed figures used in the report & README |
| `REPORT.md` | full thesis-style write-up | 
| `demo.py` | one-command end-to-end demo |

---

## Documentation

- **[REPORT.md](REPORT.md)** — thesis-style: architecture, threat model, defenses,
  methodology, results, the BPCS-vs-SIS discussion, limitations, and
  threat-informed context (Triton, FrostyGoop, Industroyer, Aliquippa).
- **[metrics/README.md](metrics/README.md)** — the evaluation harness, how to
  reproduce, and the real two-VM (`ens33`) validation procedure.
- **[CLAUDE.md](CLAUDE.md)** — build log and conventions (through MVP 11 / D7).

---

*Educational ICS/OT security research on a generic, isolated testbed. Not
affiliated with, and not targeting, any real organization or facility.*
