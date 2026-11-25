# MVP 8 — metrics & evaluation

Statistical evaluation of the HIGH DAM defenses vs the GRAND DAM baseline.
Every number comes from **real runs** over the Modbus/TCP path — nothing is
hardcoded. Each attack (1–4) is run against both dams for N=10 repeated trials,
plus a normal-operation cell for the false-positive baseline.

## Reproduce
```bash
# 90 real runs (needs sudo: the IDS probe uses raw sockets). ~17 min.
sudo venv/bin/python metrics/run_trials.py --trials 10 --fresh
# aggregate -> table + data/mvp8_results.{csv,json} + metrics/mvp8_summary.png
venv/bin/python metrics/aggregate.py
# MITRE ATT&CK for ICS Navigator layer (detected vs missed)
venv/bin/python metrics/navigator_layer.py
```
A subset, e.g. just the two attack-4 cells:
```bash
sudo venv/bin/python metrics/run_trials.py --trials 10 --cells high:a4,grand:a4
```

## What is measured (per trial, real)
- **IDS detection + latency** — live Scapy sniff of the Modbus/TCP writes
  (`metrics/ids_probe.py`, same rule as `defense/modbus_ids.py`).
- **Physics-detector detection + latency** — the exact window/divergence math of
  `defense/physics_detector.py`, run live on the register stream.
- **peak level, danger (≥90%), spill/overflow (≥99%), overflow prevented**.
- **false-positive rate** — the `high:none` cell (detectors run, no attack).

## Outputs (the committed dataset)
- `data/mvp8_trials.csv` — one row per real trial (the raw measured dataset).
- `data/mvp8_results.csv` / `.json` — per-cell aggregates, mean ± sd.
- `data/mvp8_attack_ics_navigator.json` — Navigator layer (import at
  mitre-attack.github.io/attack-navigator).
- `metrics/mvp8_summary.png` — error-bar summary (regenerable; git-ignored).
- `data/trials/` — full per-trial level traces (regenerable; git-ignored).

## Loopback double-count
These runs are local, so the attacker and dam talk over `lo`, which delivers
every TCP segment twice. `ids_probe.py` de-duplicates on
`(src port, TCP seq, payload length)` so each Modbus request is counted once
(`--dedup false` to see the raw doubling). On the real two-VM path you sniff
`ens33` and no de-dup is needed.

## Two-VM (real network) validation — procedure
This was **not** executed from the lab host: the ControlThings attacker VM
cannot be driven from the victim VM, so no two-VM numbers are fabricated here.
To validate that the local figures hold on the real wire:

On the HIGH DAM host (victim, 192.168.84.153):
```bash
venv/bin/python high_dam.py                      # control :5020 + SIS :5021
venv/bin/python defense/sis.py --port 5021
sudo venv/bin/python defense/modbus_ids.py --iface ens33 --allow 192.168.84.10
venv/bin/python defense/physics_detector.py --host 127.0.0.1 --port 5020
```
On the ControlThings VM (attacker, same host-only net), per attack:
```bash
python3 attack1_unauthorized_write.py 192.168.84.153
python3 attack4_inhibit_safety.py   192.168.84.153
```
Expect the same qualitative result: IDS alerts on every unauthorized write from
the non-allow-listed attacker IP (no `lo` de-dup needed on `ens33`), the Physics
Detector flags A2/A3, and the SIS prevents the A4 spill. Record the latencies and
compare to `data/mvp8_results.csv`; note any difference honestly.

## Honest caveats
- Latency is measured from attack-process launch (~0.1 s of process/connection
  setup included), consistently across cells.
- The Physics Detector alerts on A1 even though A1 forges no view — the safety
  relief makes the level fall while the actuators still say "fill", a genuine
  reported-vs-model mismatch. It is a general anomaly detector, not only a
  view-forgery detector.
- Recon (T0846/T0888/T0801) is read-only and **missed** by the write-IDS by
  design — a real gap, shown red in the Navigator layer.
