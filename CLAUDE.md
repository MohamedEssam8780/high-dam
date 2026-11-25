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
| 6 | safety_inhibit 0/1 | Attack 4 (T0878) sets 1 to disable the **PLC** trip |

Safety channel (HIGH DAM only, loopback **127.0.0.1:5021**, isolated from the
control net): S0 = TRUE level ×10 (published to the SIS), S1 = SIS trip command.
Thresholds: operating band 30–80%, DANGER 90%, SPILL/overflow 99%.

## Layout
- `high_dam.py` — the simulation engine (physics + PLC + Modbus server + HMI +
  plotting). `grand_dam.py` reuses it with no defenses (label/port only).
- `attacker/` — `recon_read.py`, `attack1`..`attack4` (Py3.6, raw-socket Modbus).
- `defense/` — `modbus_ids.py`, `physics_detector.py`, `sis.py`, `sweep_drift.py`.
- `impact/` — consequence/awareness layer (MVP 7): `capture.py` (Modbus observer
  + scenario orchestrator), `consequence.py` (derivation model), `impact_panel.py`.
- `data/` — **committed** dataset of real captured under-attack traces (CSV). This
  is the one deliberate exception to "run artifacts aren't committed"; `.png`
  plots and `data/_logs/` stay ignored.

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
python3 attacker/attack4_inhibit_safety.py <dam-ip>            # T0878 + overflow
python3 attacker/attack4_inhibit_safety.py <dam-ip> --drift 1.0 --spoof  # stealthy
```

## Progress (MVP 1–6 done; MVP 7 done)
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
- **MVP 6** — Attack 4 Inhibit Response Function (T0878) + **independent SIS**
  (`defense/sis.py`) on isolated loopback :5021. Trips at absolute ≥90%,
  prevented overflow even against stealth — closing the MVP 5 gap. Verified:
  GRAND DAM spilled to 100%; HIGH DAM held peak 91.0%, no spill.
- **MVP 7** — Impact/awareness layer (`impact/`): derived **consequence** cascade
  Dam → Generation → Region from real captured traces (not a new attack).
  Verified from live captures: GRAND DAM → overflow → generation lost (available
  15%) → **REGIONAL IMPACT (red)**; HIGH DAM → no overflow, supply maintained
  (generation disrupted but recovered) → **CONTAINED (green)**. Panel:
  `impact_panel.py`; dataset accumulates under `data/`.

### Next: MVP 8 (planned)
Metrics/report layer: aggregate the `data/` captures into quantitative
detection/containment metrics and the final write-up. The committed traces are
the evidence base — cite them, don't regenerate numbers by hand.
