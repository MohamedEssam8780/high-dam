# MVP12 P1 — Cross-Zone Security & Grid Consequence Modeling (evidence)

Everything here is **fictional and simulated in-process**. No socket, tunnel, scan, or
connection to any real system was created. Names (Meridian Water & Energy Operations, Corvane
Field Automation Services, Lowmarsh Fuel Processing Facility, REGION WEST, Kestrel/Fennick/
Ashgrove districts, TL-W1/TL-W2, SS-W1/SS-W2) are invented.

**Research question.** How do third-party OT service dependencies and inter-zone trust
relationships affect cyber-physical attack propagation across a multi-asset industrial
environment, and how effectively do segmentation and independent safety controls contain the
resulting impact?

*Scope of the wording (clarified in MVP13 W2.3).* "Independent safety controls" means the **dam's
independent SIS (SIS-01)**: implemented in `defense/sis.py`, on its own isolated channel, tested in
`tests/test_sis.py` and in the 90-trial baseline, and exercised here by scenario P2. **Lowmarsh has
no SIS.** It has only a generic simulated protective-shutdown state (`crosszone/consumer.py`: trip
below 90 % supply, latched restart). "Contain" is measured by cyber reach and physical reach, defined
in `evidence/MVP13/W2_RIGOR_CLOSEOUT.md` §4.

**Headline result (Measured, 10 seeds per scenario, 80 runs).** Cyber propagation and
physical-consequence propagation are different mechanisms. With **no cyber path at all**
(P1), a generation loss at the dam put the network-isolated Lowmarsh facility into simulated
protective shutdown in **10/10** runs, with **0** cyber transitions into its zone. The same event
with the facility on independent supply (N1, negative control) gave **0/10** shutdowns. Segmentation
(S2) and least privilege (S4) cut the vendor path *before* the PLC write, and so also removed the
physical consequence (0 loads affected). Monitoring alone (S5) detected the campaign 10/10
(mean first-alert latency 0.85 s) but the physical outcome was identical to permissive
access (S1).

## Files
| File | What it is | Label |
|---|---|---|
| `00_INSPECTION.md` | Phase 0 repo inspection, generation-signal trace | Measured probes |
| `01_DESIGN.md` | Phase 1 schemas, configs, scenarios, data flow | Configured |
| `runs/<scenario>_s<seed>.json` | 80 raw run records (events, grid steps, consumer audit) | Measured |
| `metrics.json`, `metrics.csv` | Aggregates over seeds, computed from `runs/` | Measured |
| `dashboard_summary.json` | Compact copy of the runs for `/api/mvp12` (test-checked equal to `runs/`) | Measured |
| `experiment_stdout.txt` | Console output of the run that produced the data | Measured |
| `palette_validation.txt` | dataviz validator output, light + dark | Measured |
| `screens/*.png` | Headless-Chromium screenshots of the new views | Illustrative |
| `SECURITY_REVIEW.md` | Self-review of the diff | — |
| `PROGRESS.md` | Task-by-task log | — |

## 1. Architecture and dependency model (`crosszone/model.py`)
Zones: `Z-VENDOR` (new, external), `Z-DMZ` (new, Purdue 3.5), `Z-DAM-CTRL` and `Z-DAM-SAFETY`
(existing control and safety zones from STANDARDS.md §3), `Z-GRID` (new, energy only), and
`Z-CONSUMER` (new, separate owner, **0 conduits**).

Three dependency types are separate classes in separate lists:
- **Cyber**: `CY-VND-DMZ` and `CY-DMZ-CTRL`, both backed by the one remote-access relationship
  `RA-CORVANE-DAM` (service identity `svc-corvane-ra`, allowed targets and actions, privilege,
  access state, session-approval state, audit). This is the only kind of edge `cyber_path()` walks.
- **Physical**: `PHY-DAM-GRID` (generator to grid via TL-W1) and `PHY-WEST-LOWMARSH` (grid to
  Lowmarsh via SS-W2). These carry consequences, never access.
- **Business**: `BIZ-VENDOR-DAM` (service contract), `BIZ-VENDOR-LOWMARSH` (Corvane is Lowmarsh's
  vendor of record, with **no** relationship), and `BIZ-PRIORITY-LOWMARSH` (HIGH priority class).

Tests prove that the shared vendor creates no path, and that adding physical or business facts
never changes reachability (`tests/test_mvp12_crosszone.py`).

## 2. Policy configurations (Configured)
| ID | Meaning |
|---|---|
| `A-PERMISSIVE` | Every control-zone asset and action allowed; no approval; audited |
| `B-LEAST-PRIV` | Only `HIS-01` `read_telemetry` (+ gateway logon) inside an approved session scope; anything else DENY |
| `C-SEGMENTED` | Conduit `C-DMZ-CTRL` blocked; transitions recorded as BLOCK |
| `D-MONITORED` | As A, plus a monitor that polls the audit log every 2.0 s and records alerts; it never changes a decision |
| `CD-SEG+MON` | C and D together |

## 3. Campaign and ATT&CK for ICS (per event, ATT&CK content v20.1)
Steps, relative to the seed's event time: initial access (−20 s), session to EWS-01 (−15 s),
historian read (−10 s), PLC parameter write (0 s, the existing A4 effect), and a probe toward the
Lowmarsh controller through the shared vendor (+5 s). Each event records seq, t, source and
destination asset/zone, type, decision, reason, result, evidence reference, and ATT&CK tags with
status `achieved` (ALLOW) or `attempted` (DENY/BLOCK/NO_PATH).

| Technique | Mapped to | Verified on attack.mitre.org this run | Real-world analogue (§14) |
|---|---|---|---|
| [T0822 External Remote Services](https://attack.mitre.org/techniques/T0822/) | logon at the remote-access gateway | yes (ICS, Initial Access) | Ukraine 2015 VPN access; Target/Fazio vendor portal |
| [T0859 Valid Accounts](https://attack.mitre.org/techniques/T0859/) | logon with the provider's own service identity | **no**: fetch refused; ID carried from prior knowledge | Ukraine 2015 stolen credentials; Target/Fazio |
| [T0886 Remote Services](https://attack.mitre.org/techniques/T0886/) | DMZ to EWS session; consumer probe (attempted) | yes (Initial Access, Lateral Movement) | Ukraine 2015 remote sessions |
| [T0836 Modify Parameter](https://attack.mitre.org/techniques/T0836/) | PLC reg 6 write (A4) | checked in MVP 11 A2 (not re-fetched) | Triton/TRISIS, Industroyer |

Deliberately **not** mapped, because the simulation does not represent their defining behavior:
T0866 Exploitation of Remote Services (no exploit, valid access only), T0867 Lateral Tool Transfer
(no files copied), T0862 Supply Chain Compromise (no trojanized software or update; vendor
remote access is not supply-chain compromise), and T1694.001 Insecure Credentials: Default
Credentials (the vendor uses its own non-default identity). Tests assert none of them appear.

## 4. Grid methodology: Simplified Aggregate Supply-and-Demand Model (`crosszone/grid.py`)
Not an AC power-flow, dispatch or stability model.
- **Input (Measured):** the unmodified engine's per-tick generation (`Dam.gen_hist`, the reg-11
  value), produced in-process (`listen=False`).
- **Adapter (Assumed):** each 10 s dispatch step uses the trailing 30 s mean MW. Reg 11 is
  bang-bang (0 MW while filling, about 100 MW while releasing), and 30 s matches the dashboard's
  existing `gen_mw_avg`.
- **Per step:** available = min(G, TL-W1 70 MW) + min(reserve 8 MW, TL-W2 8 MW). Supply is
  allocated CRITICAL, then HIGH, then STANDARD, pro-rata within a class. Delivered ≤ demand,
  unserved = demand − delivered, and all shortfall counts as shed load.
- **Invariants** are checked on every step and raise if violated: delivered ≤ available ≤
  transfer capacity, delivered ≤ demand, the balance holds, and no lower class is served while a
  higher one is short. Negative or NaN values are rejected.
- **Loads (Configured, MW):** Kestrel Ward critical 8, Lowmarsh 9 (HIGH), Fennick 9, Ashgrove 8.
  Total 34 MW.
- **Consumer protective model (Assumed):** trips to `PROTECTIVE_SHUTDOWN` when the supply ratio
  falls below 0.90. The trip is latched; after 3 steps at ratio ≥ 1.0 it goes to
  `RESTART_PENDING`, then `NORMAL`. Each change writes an audit record with `cause_type`,
  `dependency_id`, `cyber_event=false` and `network_isolated`.

## 5. Experiments
Seeds 0–9. A seed sets the start level, U(45, 65) %, and the event time, U(60, 90) s. The run is
300 s at dt 0.1. The dam-zone event (the A4 register effect: reg 6 inhibit, pump on, gate shut)
is held for 90 s, and then the EWS clears reg 6. In S-scenarios the event is applied **only if**
the policy allowed the PLC write. Seeds are paired across scenarios, so initial conditions are
identical.

## 6. Results (Measured; mean over n = 10; cyber and physical kept separate)
| Scenario | Config | Cyber reach (assets) | Allowed / denied / blocked | Monitor detected (latency) | Physical reach (loads with unserved demand) | Unserved MWh (mean ± sd) | Peak shed MW | Lowmarsh shutdowns | Dam spills | Cyber transitions into Lowmarsh zone |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | A-PERMISSIVE | 4 | 4 / 0 / 0 | — | 3 | 1.497 ± 0.064 | 26 | 10/10 | 10/10 | 0 |
| S5 | D-MONITORED | 4 | 4 / 0 / 0 | 10/10 (0.85 s) | 3 | 1.497 ± 0.064 | 26 | 10/10 | 10/10 | 0 |
| S4 | B-LEAST-PRIV | 2 | 2 / 2 / 0 | — | 0 | 0 | 0 | 0/10 | 0/10 | 0 |
| S2 | C-SEGMENTED | 1 | 1 / 0 / 3 | — | 0 | 0 | 0 | 0/10 | 0/10 | 0 |
| S3 | CD-SEG+MON | 1 | 1 / 0 / 3 | 10/10 (0.85 s) | 0 | 0 | 0 | 0/10 | 0/10 | 0 |
| P1 | none (physical only) | 0 | — | — | 3 | 1.497 ± 0.064 | 26 | 10/10 | 10/10 | 0 |
| P2 | none, HIGH dam with SIS | 0 | — | — | 3 | 0.570 ± 0.013 | 26 | 10/10 (all recovered) | 0/10 | 0 |
| N1 | none, negative control | 0 | — | — | 2 | 0.962 ± 0.041 | 17 | **0/10** | 10/10 | 0 |

Every campaign also records 1 NO_PATH: the shared-vendor probe toward Lowmarsh.

**How to read it.**
1. **Physical without cyber (P1).** All 7 proof points of §8 are asserted per run in
   `tests/test_mvp12_physical.py`. The negative control (N1) has the same seeds and the same
   generation series; Lowmarsh is off the grid there and never trips. That confirms the
   shutdown in P1 comes through the physical dependency. Unserved energy is lower in N1 (two
   loads affected, not three) because Lowmarsh's 9 MW is no longer a grid load.
2. **Prevention vs detection.** Segmentation and least privilege are *prevention*: the PLC
   write never happens, so physical reach is 0. Monitoring is *detection*: it saw the attack
   10/10 at 0.85 s, but the outcome matches permissive access. This repeats the lab's MVP 8
   lesson at zone level.
3. **The independent SIS (P2) does not stop the consumer shutdown.** A4 forces the gate shut,
   so the turbine stops for the whole 90 s hold. The SIS still prevents the spill, so
   generation comes back and Lowmarsh restarts in 10/10 runs. Without the SIS (P1) the spill
   latches generation off for the rest of the window, and Lowmarsh does not recover. Safety
   independence limits how long the consequence lasts, not whether it starts.
4. Seed-to-seed variance is small (sd ≤ 0.064 MWh) because the scenario logic is
   deterministic and only the initial conditions vary. The bars are therefore discrete
   comparisons, not curves.

## 7. Visualization
The dashboard has two new tabs:
- **Cross-zone** (`/#xzone`): zone diagram with cyber, physical and business ties drawn
  differently; a campaign timeline with per-event ATT&CK tags and analogues; a "Propagation
  reach by defense configuration" chart with a table view.
- **Grid consequence** (`/#gridc`): generation, demand, delivered and shed load on one MW axis
  with a crosshair tooltip; the consumer state per step; a per-load table.

Both read only `/api/mvp12`. The chart uses one count axis with two separate series that are
never summed. Cyber is violet and physical is aqua; both were validated light and dark (see
`palette_validation.txt`). Light aqua is 2.18:1 against the panel, so the chart ships visible
direct labels and a table, as the validator's relief rule requires. Status red and amber are
used only for block, shutdown and alert states.

## 8. Assumptions and limitations
- The grid is an aggregate MW balance: no voltage, frequency, losses, AC flow or N-1. The 30 s
  window, the 0.90 trip ratio and all MW figures are Configured or Assumed, not calibrated to
  any real system.
- The campaign is a fixed 5-step script. Attacker adaptation, credential theft, and timing
  search are not modeled. The monitor rules and its 2.0 s poll are Configured, so the latency
  measures this model, not a product.
- Cyber reach counts distinct assets granted; physical reach counts grid loads with any unserved
  demand. Both are counts of different things on a shared count axis, labeled as such.
- The dam-zone event reuses the A4 register effect. Generation loss from other causes (for
  example drought) is not modeled.
- T0859 was not re-verified this run (the fetch was refused).
- Dark mode covers the two MVP12 views only, through their own toggle. The legacy dashboard is
  still light-only (85 hard-coded colours).
- Single-host validation only. The two-VM D8 validation still hasn't been run.

## 9. Reproduce
```bash
venv/bin/python crosszone/experiments.py          # 8 scenarios x 10 seeds -> runs/, metrics.*, dashboard_summary.json
venv/bin/python tests/run_all.py                  # full suite (baseline + MVP12)
venv/bin/python dashboard/app.py --port 8091      # then open http://127.0.0.1:8091/#xzone and /#gridc
```

## 10. Test results (Measured)
`venv/bin/python tests/run_all.py` → **54 passed, 0 failed**: the 32 baseline tests unchanged,
plus 22 new ones (grid 8, physical 3, cross-zone 8, API/integrity 3). Baseline regression:
`git diff 98ab085 -- data high_dam.py grand_dam.py attacker defense impact metrics figures` and
the pre-existing tests are **empty**, so the historical 160-trial dataset is untouched.
