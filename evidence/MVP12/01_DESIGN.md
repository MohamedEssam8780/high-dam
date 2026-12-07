# MVP12 P1 — Phase 1 Design

Everything below is **fictional** and lives inside the isolated in-process simulation. No
component opens a socket, a tunnel, or a route to anything outside the Python process.

## Names (fictional, invented for this lab)
| Role | Name | ID |
|---|---|---|
| Dam operator | Meridian Water & Energy Operations | `OP-MERIDIAN` |
| Third-party OT service provider | Corvane Field Automation Services | `VND-CORVANE` |
| Isolated industrial consumer | Lowmarsh Fuel Processing Facility (generic, onshore) | `CON-LOWMARSH` |
| Grid region | REGION WEST (served by GRAND DAM), REGION EAST (HIGH DAM) — existing names | `REG-WEST`, `REG-EAST` |

## 1. Zones (minimum additions; existing ones reused)
| Zone ID | Purdue | Exists? | Contents |
|---|---|---|---|
| `Z-VENDOR` | external | **new** | Corvane support workstation (service identity `svc-corvane-ra`) |
| `Z-DMZ` | L3.5 | **new** | Meridian remote-access gateway `GW-RA-01` (jump host) |
| `Z-DAM-CTRL` | L0–L2 | existing ("control zone") | EWS-01, HMI-01, historian `HIS-01`, PLC-01 (Modbus :5020) |
| `Z-DAM-SAFETY` | L1–L2 | existing ("safety zone") | SIS (isolated :5021) — no conduit to anything new |
| `Z-GRID` | physical | **new** | transmission lines, substations, districts (energy only, no network) |
| `Z-CONSUMER` | L0–L2 of a different owner | **new** | Lowmarsh process controller, its protective logic — **no conduit to any other zone** |

## 2. Dependency model (`crosszone/model.py`) — three explicit, structurally distinct types
```
CyberDependency(id, src_zone, dst_zone, conduit_id, relationship_id)   # the ONLY type that can carry access
PhysicalDependency(id, supplier, consumer, medium="electricity", via)   # energy; carries consequences, never access
BusinessDependency(id, party_a, party_b, kind, note)                    # vendor-of-record, priority class; neither access nor energy
```
`Topology.cyber_reachable(src, dst)` only walks `CyberDependency` edges whose conduit is
open AND whose relationship + policy permits. Physical/business edges are ignored by
construction (different classes, separate lists). Example business edge:
`BIZ-VENDOR-LOWMARSH: Corvane is vendor-of-record for Lowmarsh's controller` — tested to
create **no** cyber path.

## 3. Third-party remote-access relationship (`RemoteAccessRelationship`)
Fields: `id, provider, service_identity, src_zone, dst_zone, conduit_id, allowed_targets,
allowed_actions, privilege, access_state (enabled/disabled), policy_state, session_approval
(required/not_required, approved/pending), audit (bool)`.
Exactly one relationship is modeled: `RA-CORVANE-DAM` (Z-VENDOR → Z-DMZ → Z-DAM-CTRL).
There is **no** relationship to Z-CONSUMER.

## 4. Policy configurations (Configured)
| Config | Targets | Actions | Approval | Conduit DMZ→CTRL | Monitoring |
|---|---|---|---|---|---|
| `A-PERMISSIVE` | all CTRL assets | any (read, session, write_parameter) | not required | open | off (audit log only) |
| `B-LEAST-PRIV` | HIS-01 | read_telemetry | required + granted for the ticketed task | open | off |
| `C-SEGMENTED` | (as A) | (as A) | — | **blocked** | off |
| `D-MONITORED` | (as A) | (as A) | not required | open | **on** (observes, never blocks) |
| `CD-SEG+MON` | (as A) | (as A) | — | blocked | on |

## 5. Simulated campaign (`crosszone/campaign.py`)
Fixed ordered request list (Configured), evaluated by `PolicyEngine.evaluate(request)`:
1. `INITIAL_ACCESS` — vendor identity logs on to GW-RA-01 with its own (simulated) valid credential.
2. `SESSION` GW-RA-01 → EWS-01 (remote engineering session).
3. `READ` HIS-01 telemetry.
4. `WRITE_PARAMETER` PLC-01 reg 6 = 1 + actuator force (the existing A4 effect).
5. `SESSION` → Lowmarsh controller (Z-CONSUMER) — the "shared vendor" probe.
Each request yields an `Event(seq, t, src, dst, type, decision ALLOW/DENY/BLOCK/NO_PATH,
reason, result, evidence_ref, attack[])`. Monitoring (if on) emits `MONITOR_ALERT` events
by polling the audit log every 2.0 s (Configured); latency = alert t − event t (Measured).
If step 4 is ALLOWED, the campaign hands the A4 register writes to the **real engine**
(in-process) at that time; otherwise the engine runs undisturbed.

## 6. ATT&CK attribution (per event; ATT&CK v20.1)
| Event | Technique | Verified this run | Rationale |
|---|---|---|---|
| INITIAL_ACCESS via GW-RA-01 | T0822 External Remote Services | yes | entry through an externally reachable remote-access service |
| INITIAL_ACCESS with vendor credential | T0859 Valid Accounts | **no** (fetch refused; ID from prior repo knowledge) | legitimate account used |
| SESSION GW→EWS | T0886 Remote Services | yes | remote service to move between segments |
| WRITE_PARAMETER reg 6 | T0836 Modify Parameter | MVP 11 A2 | existing A4 mapping |
| DENY/BLOCK/NO_PATH | none | — | a denied attempt records the attempted technique as `attempted`, not achieved |
Not mapped (behavior not simulated): T0866 (no exploit), T0867 (no tool transfer), T0862
(no compromised software/update), T1694.001 (vendor uses its own non-default credential).

## 7. Grid model (`crosszone/grid.py`) — Simplified Aggregate Supply-and-Demand Model
- **Adapter** `generation_intervals(gen_hist, dt, interval_s=10, window_s=30)`: available dam
  generation at step k = trailing 30-s mean of the engine's real `gen_hist` (MW). Reason:
  reg 11 is 0/~100 MW bang-bang (Phase 0); 30 s matches the dashboard's `gen_mw_avg`.
  Window = **Assumed** (dispatch/balancing abstraction).
- Per step: `avail_dam = min(G_dam, cap_TL1)`, `avail_res = min(R_import, cap_TL2)`,
  `supply = avail_dam + avail_res`; allocate to loads in priority order
  Critical → High → Standard, pro-rata inside a class; `delivered_i ≤ demand_i`;
  `unserved_i = demand_i − delivered_i`; `shed_i = unserved_i` (all shortfall is shedding
  under this policy). Invariants asserted every step. Units MW.
- REGION WEST parameters (**Configured**): TL-W1 70 MW; reserve tie TL-W2 import 8 MW;
  loads: Kestrel Ward critical services 8 MW (Critical); Lowmarsh facility 9 MW (High);
  Fennick + Ashgrove residential 9 + 8 MW (Standard). Total demand 34 MW.

## 8. Consumer protective-state model (`crosszone/consumer.py`)
`ratio = delivered / required`. NORMAL → `PROTECTIVE_SHUTDOWN` when ratio < 0.90 (generic
under-supply trip; **Assumed**) for ≥ 1 step; latched; → `RESTART_PENDING` after ratio ≥ 1.0
for 3 consecutive steps; → NORMAL next step. Fields: `grid_dependent` (bool),
`independent_supply_mw`. Negative control: `grid_dependent=False` with on-site supply
≥ requirement. The consumer has **no** network interface in the model (`zone=Z-CONSUMER`,
zero conduits); every state change logs an audit record with
`cause_type="PHYSICAL_DEPENDENCY"` and the dependency id.

## 9. Experiment record (`evidence/MVP12/runs/*.json`, one per run)
`scenario_id, config_id, seed, dam, initial_conditions, cyber_reach{zones,assets},
physical_reach{loads_unserved,consumer_shutdown}, allowed, denied, blocked, monitor_detections,
detection_latency_s, energy_served_mwh, unserved_mwh, peak_shed_mw, consumer_transitions,
recovery_state, events[], grid_steps[]`. Cyber and physical metrics are separate fields;
no combined score.

## 10. Scenarios (§9 of the work order)
| ID | Cyber config | Dam | Consumer | Purpose |
|---|---|---|---|---|
| S1 | A-PERMISSIVE | GRAND | grid-dependent | no-seg baseline |
| S2 | C-SEGMENTED | GRAND | grid-dependent | segmentation |
| S3 | CD-SEG+MON | GRAND | grid-dependent | seg + monitoring |
| S4 | B-LEAST-PRIV | GRAND | grid-dependent | least privilege |
| S5 | D-MONITORED | GRAND | grid-dependent | monitoring alone (detects, does not prevent) |
| P1 | none (no campaign) | GRAND, A4 effect applied in-zone | grid-dependent | **physical-only** |
| N1 | none | GRAND, same event | **not** grid-dependent | **negative control** |
| P2 | none | HIGH (independent SIS) | grid-dependent | physical-only with the safety layer |
Seeds 0–9 per scenario: seed → start level U(45,65) %, event time U(60,90) s; total 300 s
sim (dt 0.1). Same seed ⇒ identical initial conditions across scenarios (paired).

## 11. Data flow
`campaign (policy engine) → [if PLC write allowed] in-process Dam engine → gen_hist →
grid adapter → grid model → consumer state` ; audit/event log collects cyber events and
physical-dependency events separately. Dashboard reads only the recorded JSON via a new
read-only `/api/mvp12` endpoint.
