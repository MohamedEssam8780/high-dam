# D2 — Standards mapping: IEC 62443 & NIST SP 800-82 Rev.3

*Deliverable D2. This maps the testbed **as it is actually built** (MVP 1–10 + the
D1 physical model) onto two OT-security standards. It does **not** redesign the
lab to fit the standards, and it does not change any code or architecture. Where
a requirement is **not** met, it is listed under “Gaps & recommendations” as a
recommendation, never as a built feature.*

*Generic, fictional, isolated educational testbed. Not any real facility.*

---

## How to read this document

- **IEC 62443** — the ISA/IEC series for industrial automation & control system
  (IACS) security. Two pieces are used here:
  - the **seven Foundational Requirements (FR1–FR7)** from IEC 62443-1-1 /
    -3-3, and
  - the **zones & conduits** model from IEC 62443-3-2.
  | FR | Name (abbrev.) |
  |----|----------------|
  | FR1 | Identification & Authentication Control (IAC) |
  | FR2 | Use Control (UC) |
  | FR3 | System Integrity (SI) |
  | FR4 | Data Confidentiality (DC) |
  | FR5 | Restricted Data Flow (RDF) |
  | FR6 | Timely Response to Events (TRE) |
  | FR7 | Resource Availability (RA) |
- **NIST SP 800-82 Rev.3** (*Guide to Operational Technology Security*, 2023)
  does not define its own controls; it provides an **OT overlay of the NIST SP
  800-53 Rev.5 control catalog**. So below, “NIST” means the relevant **800-53
  Rev.5 control families** (and a few specific controls) that 800-82 Rev.3 points
  an OT system to.

**Accuracy note.** FR1–FR7 and the zones/conduits concept are cited at the level
I am confident in. IEC 62443-3-3 breaks each FR into numbered System
Requirements (SR 1.1, SR 2.1, …) with per-SR Security Levels; I do **not** cite
individual SR numbers or assert a specific achieved SL, because I am not
confident enough in the exact clause text to do so without inventing a citation.
Specific 800-53 controls (e.g. SI-4, SC-7) are named only where I am confident
they exist in Rev.5; treat the family letter as the reliable mapping and the
specific control id as indicative.

---

## 1. Attacks (recon + 4) → IEC 62443 FR + ATT&CK for ICS

Each row lists the Foundational Requirement(s) the attack **undermines or
exercises** (i.e. the control that *should* have stopped it), and the
ATT&CK-for-ICS technique(s) the attack already carries in the lab.

| Stage | Attack (file) | ATT&CK for ICS | IEC 62443 FR exercised / undermined |
|------|---------------|----------------|-------------------------------------|
| Recon | `attacker/recon_read.py` | T0846 Remote System Discovery · T0888 Remote System Information Discovery · T0801 Monitor Process State | **FR1 IAC** (unauthenticated access to the PLC) · **FR4 DC** (reads process register data) · **FR5 RDF** (flat network permits the enumeration) |
| A1 | `attacker/attack1_unauthorized_write.py` | T0831 Manipulation of Control · T0836 Modify Parameter · T0855 Unauthorized Command Message | **FR1 IAC** (no auth on the writer) · **FR2 UC** (unauthorized command/parameter write) · **FR3 SI** (alters control state) |
| A2 | `attacker/attack2_manipulation_of_view.py` | T0832 Manipulation of View (+T0831) | **FR3 SI** (falsifies the reported level — integrity of operator data) · **FR2 UC** (unauthorized write to reg 5) · **FR1 IAC** |
| A3 | `attacker/attack3_stealth_drift.py` | T0832 · T0831 | **FR3 SI** (falsified view) · **FR2 UC** · **FR6 TRE** (engineered to evade timely detection) |
| A4 | `attacker/attack4_inhibit_safety.py` | **T0836 Modify Parameter** → impact **T0837 Loss of Protection / T0880 Loss of Safety** (+T0831/T0832) | **FR7 RA** (modifies the safety/essential function enable — reg 6) · **FR2 UC** (unauthorized write to reg 6) · **FR3 SI** |
| A5 | `attacker/attack5_alarm_suppression.py` | **T0878 Alarm Suppression** (+T0831) | **FR3 SI** (hides the danger alarm — integrity of operator awareness) · **FR6 TRE** (defeats timely response to a real danger) · **FR2 UC** |

The chain climbs the FRs: from reading data it shouldn’t (FR4/FR5), to issuing
commands it shouldn’t (FR1/FR2), to corrupting integrity (FR3), to removing the
availability of the safety function itself (FR7).

---

## 2. Defenses → IEC 62443 FR + NIST SP 800-82 Rev.3 (800-53 Rev.5) families

Defenses 1–3 are **built**; the deception layer was **planned** when D2 was written
(ROADMAP MVP 12) and has since been **built in D7** (`defense/honeypot.py` + the
`--decoy` honeytokens in `high_dam.py`).

| Defense | Status | What it does | IEC 62443 (FR / zone-conduit control it supports) | NIST 800-53 Rev.5 family (indicative control) |
|---------|--------|--------------|---------------------------------------------------|-----------------------------------------------|
| **Modbus write IDS** (`defense/modbus_ids.py`) | built | passively sniffs Modbus/TCP, alerts on write FCs from a non-allow-listed source | **FR6 TRE** (detect & alert on events); supports **FR2 UC** (flags unauthorized use) and **FR3 SI** (flags integrity-affecting writes) — a *monitoring* control on the control conduit | **SI** (SI-4 system monitoring / IDS) · **AU** (AU-2/AU-6 audit logging & review) · **IR** (IR-4/IR-5 incident handling & monitoring) |
| **Physics Detector** (`defense/physics_detector.py`) | built | predicts level from pump/gate + plant model; alerts when the reported level diverges | **FR3 SI** (detects falsified process view / data integrity loss) · **FR6 TRE** (timely anomaly alert) | **SI** (SI-4 monitoring; SI-7 information/output integrity — detecting falsified sensor data) |
| **Alarm-Integrity monitor** (`defense/alarm_monitor.py`) | **built (F1)** | compares the true level (reg 0) against the danger alarm (reg 16); alerts T0878 when a danger condition is live but its alarm is held dark (Attack 5) | **FR3 SI** (integrity of the alarm/awareness function) · **FR6 TRE** (restores timely response) | **SI** (SI-4 monitoring; SI-7 integrity of annunciation) · **AU** (audit of the alarm state) |
| **Independent SIS** (`defense/sis.py`) | built | isolated safety controller; trips emergency relief on absolute level regardless of PLC/attacker | **FR7 RA** (preserves the essential/safety function — *prevention*) · **FR5 RDF** (runs on an isolated safety conduit, no route from control) · **FR3 SI** | **CP** (CP-10/CP-12 fail-safe / safe-mode recovery) · **SC** (SC-7 boundary protection / isolation; the independence) · **SI** (SI-13 fail-safe, where applicable) |
| **Deception layer** (honeypot + honeytokens, `defense/honeypot.py`) | **built (D7)** | HIGH DAM serves honeytokens no legitimate process touches — decoy unit ids (T0846), a decoy maintenance block regs 100–107 (T0888), regs 14–15 (T0801); a passive sensor alerts on ANY access (reads too) with the real source IP — zero false positives by construction | **FR6 TRE** (detects recon early — measured ~22 s before the first process write) and **FR2 UC** (exposes unauthorized use); closes the recon gap on HIGH | **SC** (SC-26 decoys / honeypots; SC-30 concealment & misdirection) · **SI** (SI-4 monitoring) |

Note on IEC 62443 and deception: the series has **no FR dedicated to deception**;
a honeypot is best described as a *detection/response* aid (FR6) rather than its
own requirement. The 800-53 decoy controls (SC-26/SC-30) are the more direct fit.

---

## 3. Components → Purdue level + IEC 62443 zone / conduit

Purdue levels reuse the component map in [MODEL.md](MODEL.md) §3 (D1). Zones and
conduits follow IEC 62443-3-2: assets with common security needs are grouped
into **zones**; the comms paths between them are **conduits**.

| Component (file / register) | Purdue level | IEC 62443 zone | Conduit it uses |
|-----------------------------|:-----------:|----------------|-----------------|
| Reservoir / tank (process; true level reg 0) | L0 | Control zone (process) | — (physical) |
| River / catchment intake (reg 7) | L0 | Control zone | — (physical) |
| Auxiliary pump (actuator, reg 1) | L0 | Control zone | Control conduit (commanded via PLC) |
| Spillway gate — final element (cmd reg 2, pos reg 8, limits reg 9) | L0 | Control zone | Control conduit |
| Turbine + generator (reg 10 flow, reg 11 MW) | L0 | Control zone | — (measured) |
| Level / elevation sensor (reg 0 / reg 12) | L0 | Control zone | Control conduit |
| Emergency relief / spillway (safety final element) | L0 | **Safety zone** | Safety conduit |
| **PLC** — level control (pump/gate, setpoints reg 3/4) | L1 | Control zone | Control conduit (Modbus/TCP :5020) |
| **PLC software safety trip** (reg 6, BPCS interlock) | L1 | Control zone *(defeatable — see gaps)* | Control conduit |
| Operator **HMI** (reads reg 5) | L2 | Control zone (supervisory) | Control conduit |
| **Independent SIS** logic + its true-level feed (`defense/sis.py`) | L1–L2 | **Safety zone (isolated)** | **Safety conduit** (loopback `:5021`) |
| Modbus **write IDS** (`defense/modbus_ids.py`) | L2–L3 | Monitoring / SOC zone | taps the Control conduit (passive) |
| **Physics Detector** (`defense/physics_detector.py`) | L2–L3 | Monitoring / SOC zone | reads the Control conduit |
| Live **dashboard / SOC** (MVP 10, `dashboard/`) | L3 | Monitoring / SOC zone | reads the Control conduit + detector logs |

**Zones & conduits summary.**
- **Control zone** (L0–L2): reservoir, pump, spillway gate, turbine, sensors, the
  PLC and its reg-6 BPCS trip, and the HMI — all reachable over the **Control
  conduit**: Modbus/TCP on `:5020`, **unauthenticated and cleartext**. This is
  the attack surface the four attacks use.
- **Safety zone (isolated)**: the independent SIS, its own true-level sensor feed,
  and the emergency-relief final element — on the **Safety conduit**, the loopback
  channel `:5021`. This is the one place the lab enforces **FR5 Restricted Data
  Flow / SC-7 boundary isolation**: the control-network attacker has no route to
  it, which is exactly why A4 (T0836 Modify Parameter) can disable the reg-6 BPCS trip but cannot
  defeat the SIS. It realizes the IEC 61511 / ISA 84 BPCS-vs-SIS independence
  principle in 62443 zone terms. **Scope note:** this is a *logical/process*
  separation inside a single-host software simulation (separate Modbus context,
  isolated loopback port, separate sensor path and decision process), not
  physical separation and not a certified SIL-rated SIS — it illustrates the
  principle, it does not claim the certification.
- **Monitoring / SOC zone** (L3): the IDS, Physics Detector and dashboard observe
  the Control conduit; they are detection, not an enforcement boundary.

---

## 4. Gaps & recommendations (NOT built — recommendations only)

The testbed intentionally models a realistically **weak** control network to
study attacks and detection. The following requirements are **not met**; each is
a recommendation, not a feature of the lab.

| Area | Requirement not met | Recommendation (not built) |
|------|---------------------|----------------------------|
| Authentication | **FR1 IAC** — Modbus/TCP `:5020` has no authentication; any host can read or write | Enforce identity on the control conduit: a Modbus security gateway / ISA-62443-style access control, or Modbus/TCP Security (TLS) where supported; at minimum broker writes through an authenticated engineering workstation. *(ROADMAP: authenticated Modbus, MVP 18 context.)* |
| Authorization | **FR2 UC** — writes are only **detected** (IDS), never **prevented**; no role/write restriction | Enforce write authorization at a gateway/firewall so unauthorized commands are blocked, not just alerted. |
| Segmentation | **FR5 RDF** — the control network is **flat** apart from the SIS isolation; no Purdue L3.5 DMZ, no zone firewalls between levels | Implement Purdue segmentation with zone-to-zone firewalls and an IT/OT DMZ; place the SOC in its own zone. *(ROADMAP MVP 16: Suricata + SIEM; segmentation.)* |
| Message integrity | **FR3 SI** — Modbus messages have no integrity protection; the Physics Detector infers tampering but cannot prove message authenticity | Add message integrity/signing or an authenticated protocol; keep the physics/behavioral detector as defense-in-depth. |
| Confidentiality | **FR4 DC** — cleartext Modbus; recon reads succeed unseen | Encrypt/segment the conduit. (In OT, integrity/availability usually outrank confidentiality; noted for completeness.) |
| Detection coverage | **FR6 TRE** — *was:* passive **recon undetected** (write-IDS is silent on reads). **D7 partially closes this on HIGH:** the honeypot catches recon that touches the honeytokens. Still open: recon that reads only the commissioned registers with unit 1 (no decoy touched), GRAND (by design), and no alert correlation | Keep the deception layer and add **SIEM correlation** of multi-source alerts (honeypot → IDS → Physics Detector as one incident). *(ROADMAP MVP 16.)* |
| Safety-trip robustness | The **reg-6 BPCS trip is defeatable** from the control zone (that is the point of A4) | This is by design for the experiment; the real-world lesson/recommendation is already demonstrated — rely on the **independent SIS** for the safety function, never on a control-zone interlock (IEC 61511 / 62443 zone independence). |
| Security Level assessment | No formal **SL-T** has been assigned/verified per zone | Run an IEC 62443-3-2 risk assessment to assign a target SL per zone and a 62443-3-3 SR gap analysis. Informally, the **control zone** today enforces little IAC/UC (low capability), while the **safety zone** achieves its protection through isolation rather than through graded SRs. |

---

## 5. One-line summary

The lab’s **safety zone** (the isolated SIS on the `:5021` conduit) is its one
strong 62443 control — FR5/FR7 by isolation — and it is exactly what the results
turn on; the **control zone** is deliberately weak (no FR1/FR2 enforcement,
flat FR5), which is what makes it a useful attack/detection testbed. The
recommendations above are the roadmap from “realistic and vulnerable” toward a
graded 62443 posture, and they align with the planned MVPs in
[ROADMAP.md](ROADMAP.md).

*See [MODEL.md](MODEL.md) for the physical model + Purdue component map,
[REPORT.md](REPORT.md) for the results, and [OVERVIEW.md](OVERVIEW.md) for the
full build.*
