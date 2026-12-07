# Defending a Water-Control ICS: Detection, Deception of View, and the Case for an Independent Safety Layer

*A generic, isolated, educational ICS/OT security testbed. This work models
industrial-control attack and defense techniques on a simulated water-control
system. It is not tied to, and does not target, any real facility.*

---

## Abstract

Industrial control systems (ICS) that run critical processes — water, power,
heating — were built for availability and safety, not for adversaries on the
network. This project builds a small, fully isolated **water-control testbed**
and uses it to study a question that recent real-world ICS incidents keep
raising: *when an attacker can write to the control network, what actually keeps
the process safe?*

Two identical simulated dams are run side by side: **HIGH DAM** (defended) and
**GRAND DAM** (undefended). Five attacks — unauthorized command, manipulation
of the operator's view, stealthy drift, inhibition of the safety function, and
alarm suppression — plus reconnaissance are executed with real Modbus/TCP
traffic against both, and mapped to MITRE ATT&CK for ICS. Five defense layers
protect HIGH DAM: a Modbus write **IDS**, an independent **physics detector**, a
**honeypot with honeytokens** for early reconnaissance warning, an
**alarm-integrity monitor**, and an isolated **Safety Instrumented System (SIS)**.

Across **N = 10 repeated real trials per cell (90 runs total for A1–A4 and the
quiet baseline)**, two complementary results emerge. For attacks 1–3 the story
is **detection**: HIGH DAM's IDS detects 100 % of writes; the Physics Detector
detects 90–100 % depending on attack, while GRAND DAM has no detectors — but the
*physical* impact is capped on **both** dams by the PLC's own control-layer
software limit, so neither overflows. For attack 4 the story is **prevention**:
the attacker first
*disables* that control-layer safety (ATT&CK **T0836 Modify Parameter**,
achieving **T0837 Loss of Protection / T0880 Loss of Safety**), after which only HIGH DAM's
**independent** SIS prevents the spill (overflow 0 % vs 100 % on GRAND DAM). This
is the **BPCS-versus-SIS separation** principle of IEC 61511 / ISA 84 shown in
miniature — the same principle the 2017 Triton/TRISIS malware had to defeat by
attacking a safety controller directly.

---

## 1. System architecture

### 1.1 Two dams, one engine

Both dams run the **same** simulation engine (`high_dam.py`); `grand_dam.py`
re-uses it verbatim and simply never enables the defense layers. This guarantees
the only variable between them is the defense posture.

```
                         CONTROL NETWORK  (0.0.0.0:5020, Modbus/TCP)
                                 │
   ┌───────────── HIGH DAM (defended) ─────────────┐     ┌──── GRAND DAM (undefended) ────┐
   │                                               │     │                                │
   │   ┌─────────┐   reg 0 (true level)            │     │   ┌─────────┐                  │
   │   │ PHYSICS │◄──────────────┐                 │     │   │ PHYSICS │                  │
   │   │  tank   │               │ pump/gate       │     │   │  tank   │   (identical)    │
   │   └────┬────┘               │                 │     │   └────┬────┘                  │
   │        │ level         ┌────┴────┐            │     │        │                       │
   │        └──────────────►│   PLC   │ bang-bang  │     │        └──► PLC ──► registers  │
   │                        │ + reg 6 │ + software  │     │             (same logic)      │
   │                        │  safety │   trip      │     │                                │
   │                        └────┬────┘             │     │   NO IDS / Physics Detector    │
   │   reg 5 (reported)  ┌───────┴───────┐          │     │   NO honeypot / alarm monitor   │
   │                                               │     │   NO independent SIS           │
   │        ▼            ▼               ▼          │     └────────────────────────────────┘
   │   ┌────────┐  ┌──────────┐   ┌─────────────┐   │
   │   │  HMI   │  │ Modbus   │   │   Physics   │   │          DEFENSES (HIGH DAM only)
   │   │ (reads │  │  IDS     │   │  Detector   │   │   ① IDS           — unauthorized writes
   │   │ reg 5) │  │ (sniff)  │   │ (reg5 vs    │   │   ② Physics Det.  — forged / impossible view
   │   └────────┘  └──────────┘   │  model)     │   │   ③ Honeypot      — recon honeytokens
   │                              └─────────────┘   │   ④ Alarm monitor — suppressed alarm
   │                                                 │   ⑤ Independent SIS — prevents overflow
   │   ╔═══════════════════════════════════════╗   │
   │   ║ SAFETY NETWORK 127.0.0.1:5021 (isolated)║  │   reg 6 = PLC software safety (BPCS layer,
   │   ║   independent SIS  ◄── true level ──┐  ║   │           writable from control net → defeatable)
   │   ║   absolute trip ≥90% ──► relief ────┘  ║   │   SIS  = separate controller + sensor + final
   │   ╚═══════════════════════════════════════╝   │           element on an isolated channel
   └───────────────────────────────────────────────┘           (un-inhibitable from control net)
```

### 1.2 Components

- **Physics** — a reservoir tank with natural inflow, a pump (extra inflow), a
  gate (outflow), and an emergency relief/spillway (a large outflow used as the
  safety *final element*). Level is a percentage, 0–100 %.
- **PLC** — a bang-bang hysteresis controller: pump on below the low setpoint,
  gate open above the high setpoint. It re-asserts its command every scan (so
  control auto-recovers when an attack stops). It also contains a **control-layer
  software safety trip** (register 6): at ≥90 % it engages the relief — *unless*
  that trip has been inhibited.
- **Modbus/TCP server** — holding registers on `0.0.0.0:5020` (pymodbus 3.16.2).
- **HMI** — the operator's view; it reads the *reported* register (reg 5), not
  the true level.
- **Independent SIS** (HIGH DAM only) — a *separate* safety controller on an
  **isolated loopback channel** (`127.0.0.1:5021`) with its own true-level sensor
  feed; it trips on an absolute level and engages the relief. Nothing on the
  control network can reach or inhibit it.

### 1.3 Register map (holding registers, control context `:5020`)

| reg | meaning | role |
|----:|---------|------|
| 0 | true level ×10 | ground truth (physics); defenders/observers read this |
| 1 | pump 0/1 | PLC actuator output |
| 2 | gate 0–100 % | PLC actuator output |
| 3 | setpoint_low ×10 | control parameter (default 30 %) |
| 4 | setpoint_high ×10 | control parameter (default 80 %) |
| 5 | reported/HMI level ×10 | what the operator sees — **falsifiable** |
| 6 | safety_inhibit 0/1 | PLC software trip enable — **writable, hence defeatable** |

Safety channel (`127.0.0.1:5021`, isolated): `S0` true level → SIS, `S1` SIS trip
command. Thresholds: operating band 30–80 %, **DANGER 90 %**, **SPILL/overflow
99 %**.

---

## 2. Threat model and the attack chain

**Assumptions.** The adversary has network access to the control segment (the
recurring precondition in real ICS intrusions — exposed PLCs, flat networks,
reused/zero credentials) and speaks Modbus/TCP. They have no physical access and
cannot reach the isolated safety network. The attacker scripts are
stdlib-only / raw-socket Modbus (Python 3.6-compatible) so they run unchanged
from a separate attacker host.

Each stage maps to **MITRE ATT&CK for ICS**:

| Stage | Attack | ATT&CK for ICS techniques |
|------|--------|---------------------------|
| 0 | **Recon** (`recon_read.py`) — port/Modbus scan, device & register enumeration, live level read | T0846 Remote System Discovery · T0888 Remote System Information Discovery · T0801 Monitor Process State |
| 1 | **Unauthorized write** (`attack1`) — rewrite setpoints (FC16) + force pump on / gate shut (FC06) to drive an overflow | T0836 Modify Parameter · T0831 Manipulation of Control · T0855 Unauthorized Command Message |
| 2 | **Manipulation of view** (`attack2`) — drive the level up while continuously overwriting the HMI register with a frozen safe value | T0832 Manipulation of View (+ T0831) |
| 3 | **Stealthy slow drift** (`attack3`) — crack the gate to a computed partial opening so the level creeps up slowly under a frozen HMI (a cumulative lie a rate check may miss) | T0832 · T0831 |
| 4 | **Disable the safety trip** (`attack4`) — write reg 6 = 1 to modify the PLC safety-trip *enable* parameter off, *then* drive the level past the spill line | **T0836 Modify Parameter** → impact **T0837 Loss of Protection / T0880 Loss of Safety** (+ T0831/T0832) |
| 5 | **Alarm suppression** (`attack5`) — drive the level into danger while continuously holding the high-high **danger-alarm register (reg 16)** at 0, so the alarm never annunciates (distinct from A2: the level reads truthfully, only the alarm is hidden) | **T0878 Alarm Suppression** (+ T0831) |

The chain escalates deliberately: from *being noisy* (1), to *lying to the
operator* (2–3), to *removing the safety that was silently saving the plant* (4),
and finally *hiding the danger alarm* (5).

---

## 3. The defenses

1. **Modbus write IDS** (`defense/modbus_ids.py`) — passively sniffs Modbus/TCP
   and alerts on any *write* function code from a source not on the allow-list.
   Reads are benign and ignored. Catches the unauthorized writes that every
   active attack must send (T0831/T0836/T0855). It is *detection only*.

2. **Physics detector** (`defense/physics_detector.py`) — does not trust the
   reported level. It independently predicts how the reservoir *must* be moving
   from the actuator state (pump/gate) and the known plant model, integrates that
   over a sliding window, and alerts when the reported change diverges beyond a
   threshold. Catches manipulation of view (T0832) that the IDS cannot *see*.

3. **Honeypot + honeytokens** (`defense/honeypot.py`) — serves decoy unit IDs,
   engineering registers and maintenance-status registers that legitimate
   readers do not access. Its passive sensor alerts on real reads/scans of
   these tokens, including reconnaissance that the write IDS intentionally
   ignores. In the verified D7 run, HIGH alerted about 0.3 s after recon began
   and about 21.7 s before the first process write; GRAND has no sensor and
   detects none.

4. **Alarm-Integrity monitor** (`defense/alarm_monitor.py`) — reads the true
   level (reg 0) and the danger alarm (reg 16) on two separate single-register
   reads (never touching the honeytoken tail 14-15) and alerts **T0878** when a
   danger condition is live but its alarm is held dark. Catches Attack 5, which
   the write-IDS sees only as generic writes and the Physics Detector is not
   designed for.

5. **Independent SIS** (`defense/sis.py`) — the only **preventive** control. On
   an isolated channel, it reads the true level from its own sensor feed, trips
   on an absolute threshold, and engages the emergency relief regardless of what
   the PLC or attacker commands. It cannot be reached or inhibited from the
   control network. It is **fail-safe**: if the safety measurement is lost (the
   channel cannot be read for longer than a stale window), it assumes danger and
   trips — it does not keep reporting the last-good "safe" value.

   > **Scope of "independent" (honesty note).** This is a **logical and process
   > separation inside a single-host software simulation**: a separate Modbus
   > context on an isolated loopback port, a separate sensor path, a separate
   > decision process. It demonstrates the IEC 61511 / ISA 84 **BPCS-vs-SIS
   > independence principle** — it is **not** physical separation and **not** a
   > certified Safety Instrumented System (no SIL rating, no hardware fault
   > tolerance, no proof-tested final elements). A real SIS would be a separate
   > certified logic solver with its own field sensors, final elements and wiring.
   > Failure modes are exercised in `tests/test_sis.py` (BPCS-failed and
   > lost-measurement cases).

Defenses 1–4 are detection; defense 5 is prevention. The distinction is the
whole point of the results.

---

## 4. Methodology

- **Isolated lab.** Everything runs software-only on an isolated host/VM network;
  the system is generic and fictional. No real facility, protocol endpoint, or
  credential is involved.
- **Real traffic only.** Every detection and every metric comes from an actual
  run — real Modbus/TCP writes, a real packet sniff, the real detector math on
  live registers. Nothing is hardcoded or asserted. (During development a
  detection sweep was once accidentally rigged by write-ordering; it was caught
  by validating the harness against a live run — a discipline kept throughout.)
- **Repeated trials.** Attacks 1–4 are run against GRAND DAM and HIGH DAM
  for **N = 10** trials, each with a *fresh* dam process (so the level resets),
  plus a **normal-operation** cell (no attack) for the false-positive baseline —
  **90 real runs**. Per trial we measure detection (yes/no), detection latency,
  peak level, and whether the overflow was prevented.
- **Strengthened false-positive test (B4).** The normal-operation cell has no
  network writes and is not by itself a meaningful test of allow-listed traffic.
  `metrics/fp_test.py` therefore drives *genuine authorised writes* from an
  **allow-listed engineering workstation** (`127.0.0.2`) — an authorised setpoint
  change (FC16 regs 3/4), maintenance ops (pump off, re-arm trip) and normal gate
  commands — past the real Scapy IDS, alongside a rogue source issuing the same
  writes. Measured (real run, `data/mvp11_fp.json`): **5 allow-listed writes,
  0 false-positive alerts**, while the rogue source is detected.
- **Honest signal handling.** Local runs cross the loopback interface, which
  delivers each TCP segment twice; the IDS probe de-duplicates on
  (source port, TCP sequence, length) so each Modbus request counts once. On a
  real two-network path one sniffs the physical interface and no de-dup is needed.

The full harness, raw per-trial data, and the aggregation are in `metrics/`;
results are reproducible with `./demo.py` (see §7 and the README).

---

## 5. Results

### 5.1 Detection & containment metrics (N = 10 per cell, mean ± sd)

Source: `data/mvp8_results.csv`, aggregated from `data/mvp8_trials.csv`. This
committed matrix covers A1–A4 (N = 10 per cell); A5 was added later and is not
part of these trials. Latencies and peaks are mean ± population SD; percentages
are rates in the real trials. An em dash indicates a detector/layer not deployed.

| Attack | Dam | IDS rate | IDS latency (s) | Physics rate | Physics latency (s) | Peak level (%) | Spill rate | SIS intervention |
|--------|-----|---------:|:---------------:|-------------:|:------------------:|:--------------:|-----------:|-----------------:|
| A1 unauthorized write | GRAND | — | — | — | — | 91.09 ± 0.03 | 0 % | — |
| A1 unauthorized write | HIGH | 100 % | 0.16 ± 0.18 | 100 % | 2.54 ± 0.41 | 90.87 ± 0.16 | 0 % | 100 % |
| A2 manipulation of view | GRAND | — | — | — | — | 90.43 ± 0.28 | 0 % | — |
| A2 manipulation of view | HIGH | 100 % | 0.13 ± 0.10 | 100 % | 1.18 ± 0.17 | 90.43 ± 0.28 | 0 % | 100 % |
| A3 stealth drift | GRAND | — | — | — | — | 90.12 ± 0.06 | 0 % | — |
| A3 stealth drift | HIGH | 100 % | 0.08 ± 0.03 | 90 % | 4.48 ± 1.81 | 90.15 ± 0.08 | 0 % | 100 % |
| A4 inhibit safety | GRAND | — | — | — | — | 100.00 ± 0.00 | 100 % | — |
| A4 inhibit safety | HIGH | 100 % | 0.14 ± 0.12 | 100 % | 2.73 ± 0.83 | 91.01 ± 0.07 | 0 % | 100 % |
| normal (no attack) | HIGH | 0 % | — | 0 % | — | 80.77 ± 0.31 | 0 % | 0 % |

The separate quiet-operation cell has zero detector alerts, but has no
allow-listed network writes. The stronger real false-positive test
([`data/mvp11_fp.json`](data/mvp11_fp.json)) sent **5 allow-listed engineering
writes and produced 0 false-positive alerts**; the rogue source was detected.

### 5.2 Defense ablation (HIGH DAM, A4; N = 10 per configuration)

Source: [`data/mvp11_ablation_results.json`](data/mvp11_ablation_results.json).
Every configuration without the SIS spills in every trial; every configuration
with the SIS has zero spills:

| Enabled defenses | IDS detection | Physics detection | SIS intervention | Spill rate | Peak level (%) |
|------------------|--------------:|------------------:|-----------------:|-----------:|:--------------:|
| none | — | — | — | 100 % | 99.92 ± 0.24 |
| IDS | 100 % | — | — | 100 % | 99.96 ± 0.12 |
| Physics Detector | — | 40 % | — | 100 % | 100.00 ± 0.00 |
| SIS | — | — | 100 % | 0 % | 91.00 ± 0.06 |
| IDS + Physics Detector | 100 % | 0 % | — | 100 % | 99.93 ± 0.21 |
| IDS + SIS | 100 % | — | 100 % | 0 % | 91.00 ± 0.06 |
| IDS + Physics Detector + SIS | 100 % | 100 % | 100 % | 0 % | 91.00 ± 0.06 |

![Detection & containment metrics](figures/mvp8_summary.png)

### 5.3 ATT&CK for ICS coverage

`data/mvp8_attack_ics_navigator.json` (import at the MITRE ATT&CK Navigator).

| Technique | HIGH DAM | GRAND DAM | Detector / outcome |
|-----------|:--------:|:---------:|--------------------|
| T0846 Remote System Discovery | detected | not detected | Honeypot |
| T0888 Remote System Information Discovery | detected | not detected | Honeypot |
| T0801 Monitor Process State | detected | not detected | Honeypot |
| T0855 Unauthorized Command Message | detected | not detected | Modbus IDS |
| T0836 Modify Parameter | detected | not detected | Modbus IDS |
| T0831 Manipulation of Control | detected | not detected | Modbus IDS |
| T0832 Manipulation of View | detected | not detected | Physics Detector |
| T0878 Alarm Suppression | detected | not detected | Alarm-Integrity monitor |
| T0837 Loss of Protection *(impact)* | prevented | occurred | Independent SIS |
| T0880 Loss of Safety *(impact)* | prevented | unprotected | Independent SIS |

The D7 run detected all three reconnaissance techniques on HIGH: the honeypot
alerted about **0.3 s** after recon began and about **21.7 s** before the first
process write. GRAND has no honeypot or other defense, so reconnaissance
remains undetected there. The committed MVP8 Navigator export predates D7 and
still marks those techniques missed; its labels are historical, not the current
HIGH DAM status. The five active attack techniques and the three recon
techniques are detected on HIGH; the two A4 impact techniques are prevented by
the SIS.

### 5.4 Consequence cascade — the "so what"

The impact layer applies a **Simplified Consequence Model** to the real captured
level traces (threshold-derived, **not** a power-flow or hydraulic-network model:
the generation figure is the real hydropower equation P = ρ·g·Q·H·η, but the
cascade *state* is derived by latching thresholds — the unit trips at the DANGER
line, the region is impacted on a physical SPILL). It yields the downstream
cascade **Dam → Generation → Region**: loss of control destabilizes hydro
generation, which impacts regional supply.

![Consequence cascade: GRAND DAM vs HIGH DAM](figures/impact_cascade.png)

- **GRAND DAM** (left): Attack 4 overflows the reservoir (peak 100 %). The hydro
  unit trips offline and the station is lost → **regional impact (red)**.
- **HIGH DAM** (right): the independent SIS holds the dam at 91 %; regional supply
  is maintained → **contained (green)**. Generation is still *disrupted* while
  the SIS cycles the relief — containment is not "no effect," but it prevents the
  regional consequence.

---

### 5.5 MVP12 P1: cross-zone trust vs physical consequence

Measured over 8 scenarios × 10 paired seeds (in-process, unmodified engine; full table and
method in [evidence/MVP12/README.md](evidence/MVP12/README.md)). A fictional vendor's modeled
remote-access relationship is evaluated under four policy configurations. Separately, a
**Simplified Aggregate Supply-and-Demand Model** (not power flow) converts the engine's reg-11
generation (30 s mean per 10 s step) into delivered supply, priority shedding, and the state
of a network-isolated consumer.

- **Physical propagation without cyber propagation.** With no campaign at all, the dam event
  shut the isolated consumer down in 10/10 runs (1.497 ± 0.064 MWh unserved, 3 loads short,
  0 cyber transitions into its zone). The negative control (consumer on independent supply,
  same seeds) gave 0/10 shutdowns.
- **Prevention vs detection, at zone level.** Least privilege (cyber reach 2 assets) and
  segmentation (1) stopped the PLC write, so physical reach was 0. Monitoring detected the
  campaign 10/10 (0.85 s mean latency), but its physical outcome was identical to permissive
  access (4 assets, 3 loads, 10/10 shutdowns).
- **The independent SIS bounds the duration, not the onset.** On HIGH (SIS), the consumer still
  tripped, because A4 forces the gate shut and stops the turbine. But it recovered in 10/10 runs
  (0.570 ± 0.013 MWh unserved) because the SIS prevented the spill. On GRAND, the spill kept
  generation offline for the rest of the window.
- The shared vendor (business dependency) created no cyber path in any configuration.

## 6. Discussion: two contrasts, one lesson

The results separate into two complementary stories.

**Attacks 1–3 — the detection story.** HIGH DAM's IDS sees every write, while
its Physics Detector detects 90 % of A3 trials and all A1/A2 trials; GRAND DAM
has no deployed detectors. But the *physical* impact is capped on **both** dams at ~90–91 %,
because the PLC's own **control-layer software safety trip** fires at the danger
line. This is realistic: a basic process control system (BPCS) normally carries
its own interlocks. So for attacks 1–3, the defenses' value is **visibility** —
knowing you are under attack — not stopping the overflow, which the controller
already does.

**Attack 4 — the prevention story.** The adversary's decisive move is to
*disable the control-layer safety itself* (T0836 Modify Parameter, writing reg 6). Now the BPCS
interlock no longer protects anything: GRAND DAM overflows every time (100 %).
Only HIGH DAM's **independent SIS** — on a channel the attacker cannot reach or
inhibit — prevents the spill (0 %). The IDS still *detects* the inhibit write,
but **detection is not prevention**: by the time an analyst reads the alert, only
an automatic, independent safety layer can save the process.

**The lesson — BPCS vs SIS separation.** This is exactly the independence
principle of **IEC 61511 / ISA 84**: the Safety Instrumented System must be
*separate and independent* from the basic process control system, so that a
failure — or a compromise — of the BPCS cannot also defeat the safety function.
Our reg-6 PLC trip is a BPCS-layer interlock: convenient, but reachable from the
control network and therefore defeatable. The isolated SIS is the real safety
layer. This is not a theoretical nicety: the **2017 Triton / TRISIS** malware
targeted Schneider Electric Triconex **safety** controllers *directly*, precisely
because compromising the control system alone cannot cause a physical incident
while an independent SIS stands in the way. Attack 4 → SIS is that scenario in
miniature.

---

## 7. Limitations and future work

- **No permanent-damage physics.** An overflow (spill) is modeled as an incident
  flag; the simulation has no equipment-damage or flood dynamics, so after an
  attack releases, even GRAND DAM's PLC drains the reservoir back to band. The
  irreversible fact the analysis keys on is therefore *that a spill occurred*,
  not any modeled post-spill state.
- **Reconnaissance detection is defense-dependent.** The write-IDS remains silent
  on reads, but the built D7 honeypot and honeytokens detect the three recon
  techniques on HIGH DAM. The verified run alerted about 0.3 s after recon began
  and about 21.7 s before the first process write. GRAND DAM has no honeypot and
  detects nothing. The committed MVP8 Navigator export predates D7 and retains
  its historical "missed" labels.
- **Two-VM validation shipped, not run here.** All numbers come from the local
  (loopback) path. A real two-host procedure — attacker VM over a physical
  interface with the IDS sniffing that interface — is documented in
  `metrics/README.md` for independent confirmation; it was not executed in the
  development environment because the attacker VM cannot be driven from the
  victim host. No two-VM numbers are fabricated.
- **Single controller / single process.** One PLC, one reservoir. Multi-PLC
  coordination, authenticated Modbus (e.g., Modbus/TCP security extensions), and
  network segmentation controls are out of scope here.

---

## 8. Real-world motivation (threat-informed context)

This is a **generic, fictional, isolated educational testbed**. It does **not**
model, represent, or claim to reproduce any specific real facility, incident, or
organization. But the *patterns* it studies — reaching a control network,
issuing legitimate-looking commands, lying to the operator, and ultimately
attacking the protection/safety layer — are drawn from publicly documented ICS
incidents. Each is summarized below as a short case study and mapped to the lab's
own attacks/defenses. The techniques are reproduced **only** on this isolated
testbed, to study defenses — never against real systems.

- **Stuxnet (2010)** — sabotaged uranium-enrichment centrifuges by altering PLC
  logic while **replaying normal values to operators** so the damage stayed
  hidden. The archetype of *manipulation of view*. → lab **A2 / A3** (T0832).
  (Symantec, Langner.)
- **Ukraine power grid (2015, BlackEnergy)** — intruders used hijacked HMIs to
  **issue legitimate operator commands**, opening breakers and cutting power to
  ~230,000 people (with KillDisk and a telephone-DoS to slow recovery). The
  archetype of *unauthorized command / loss of control*. → lab **A1** (T0831/
  T0836/T0855). (E-ISAC/SANS.)
- **Industroyer / CrashOverride (2016); Industroyer2 (2022)** — malware
  frameworks that spoke grid protocols to operate breakers automatically and
  included a module to **disable protective relays** — *loss of protection*. →
  lab **A4** (T0836 → **T0837 Loss of Protection**). (ESET, Dragos.)
- **Triton / TRISIS (2017)** — the first known malware aimed at a **safety
  instrumented system** (Schneider Triconex) at a petrochemical plant; it tried
  to reprogram the safety controllers themselves — *loss of safety*. The direct
  motivation for this project's central **BPCS-vs-SIS separation** result and its
  independent, un-inhibitable SIS. → lab **A4 impact T0880** + the **SIS**.
  (Mandiant, Dragos, CISA; ATT&CK Software S1009.)
- **Oldsmar, FL water treatment (2021)** — an intruder reached a plant HMI
  remotely and raised the sodium-hydroxide (lye) **setpoint ~100×**; an operator
  saw it and reverted it. Water-sector *setpoint/parameter tampering*. → lab
  **A1** (setpoint writes, reg 3/4). (FBI/CISA reporting.)
- **Pipedream / INCONTROLLER (2022)** — a modular, cross-vendor ICS attack
  toolkit (Schneider, OMRON, OPC UA) able to **discover, command, and disable
  safety** across devices — a full kill chain rather than one trick. → the lab's
  whole chain **recon → A1–A5**. (CISA, Dragos, Mandiant.)
- **FrostyGoop / BUSTLEBERM (2024)** — ICS malware that speaks **Modbus/TCP**
  directly to field devices; linked to a January 2024 heating outage affecting
  hundreds of buildings in Lviv, Ukraine. Directly relevant to this lab's
  **Modbus attack surface**. → every lab attack is raw Modbus/TCP. (Dragos.)

| Incident (year) | Pattern | ATT&CK for ICS | Lab analogue |
|---|---|---|---|
| Stuxnet (2010) | hide the process from the operator | T0832 | A2 / A3 |
| Ukraine 2015 | unauthorized operator commands | T0831/T0855 | A1 |
| Industroyer (2016/22) | disable protection | T0836 → T0837 | A4 |
| Triton (2017) | attack the safety system | T0880 | A4 impact + SIS |
| Oldsmar (2021) | setpoint/parameter tampering | T0836 | A1 |
| Pipedream (2022) | full discovery→command→safety toolkit | recon + T0831/36/78 | recon → A1–A5 |
| FrostyGoop (2024) | raw Modbus/TCP manipulation | T0831/T0836 | all attacks |

**MVP12 cross-zone analogues** (generic framing; each incident is independent, and none
was caused by a dam). Ukraine 2015: remote access with valid credentials into SCADA, then
breakers opened at dozens of substations. This anchors both the vendor/remote-access leg
(T0822, T0859, T0886) and the power-consequence leg. Target/Fazio 2013: a refrigeration
vendor's stolen credentials, then lateral movement that segmentation would have stopped.
This anchors the segmentation and least-privilege configurations. Havex/Dragonfly 2013–14:
trojanized vendor installers. This is the actual meaning of T0862 Supply Chain Compromise,
which is why MVP12 does **not** map vendor remote access to T0862. Colonial Pipeline 2021: an
IT-side incident led to a precautionary operational shutdown and a fuel-supply cascade,
analogous in spirit to a consumer shutting down with no cyber path into its plant. Shamoon
2012: a wiper on the corporate network forced a large operational disruption. Triton 2017:
long dwell before reaching the safety system's engineering workstation, which matches MVP12
P2, where the independent SIS bounds the consequence.

These incidents share the pattern this testbed exists to study: adversaries
reaching the control network and issuing legitimate-looking commands — and, in
the most serious cases, going after the *protection and safety* layers. The
defense that mattered most in our results is the one those incidents keep
underscoring: **an independent safety system the attacker cannot reach.**

Sources: MITRE ATT&CK for ICS (technique taxonomy used throughout), CISA ICS
advisories, and public vendor/industry reporting (Dragos, Mandiant/FireEye, ESET,
SANS/E-ISAC, Symantec/Langner). Incident summaries are generic and paraphrased
from public reporting; this lab makes no claim to replicate any of them.

---

## Appendix — reproducing the results

```bash
./demo.py            # live end-to-end cascade + rebuild metrics/figures
./demo.py --full     # also re-run all 90 real metric trials (sudo, ~17 min)
```

See `README.md` for the full quickstart, `metrics/README.md` for the harness and
the two-VM procedure, and `CLAUDE.md` for the build log through MVP 11. The committed
dataset is in `data/`; figures are in `figures/`.

*Educational ICS/OT security research on a generic, isolated testbed. Not
affiliated with, and not targeting, any real organization or facility.*
