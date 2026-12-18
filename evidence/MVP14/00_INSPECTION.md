# MVP14 — Inspection (what the model and recorded data support)

Direction taken (per the request: improve or merge existing tabs, no new page): the **Dam architecture** tab
(`#arch`) becomes **Architecture & attack visibility**. New run-driven diagrams + walkthrough on top; the existing
live Purdue drawing of the dam is kept below as "Inside the dam (live)". The Propagation experiment page is unchanged
(MVP13.1 behaviour kept).

## Supported by the model (`crosszone/model.py`) — the only things that may be drawn
- Zones: Z-VENDOR, Z-DMZ, Z-DAM-CTRL, Z-DAM-SAFETY, Z-GRID, Z-CONSUMER.
- Assets: VND-WS-01, GW-RA-01, EWS-01, HIS-01, HMI-01, PLC-01, SIS-01, LOW-PCS-01. Lowmarsh has exactly one
  modeled OT asset (its process controller); **no Lowmarsh engineering workstation or programming host is modeled**,
  so none is drawn.
- Conduits: exactly two, C-VND-DMZ (Z-VENDOR↔Z-DMZ) and C-DMZ-CTRL (Z-DMZ↔Z-DAM-CTRL). None touches Z-DAM-SAFETY,
  Z-GRID or Z-CONSUMER.
- One trust relationship, RA-CORVANE-DAM (service identity svc-corvane-ra); per-config allowed targets/actions/approval.
- Physical dependencies: PHY-DAM-GRID (generator → grid via TL-W1), PHY-WEST-LOWMARSH (grid → Lowmarsh via SS-W2).
- Business dependencies: BIZ-VENDOR-DAM, BIZ-VENDOR-LOWMARSH (vendor of record, **no access**), BIZ-PRIORITY-LOWMARSH.
- Grid (configured): TL-W1 70 MW, TL-W2 import 8 MW, substations SS-W1/SS-W2 with **no capacity limit configured**.

## Supported by the recorded runs (`/api/mvp12`)
Per run: 5 campaign events (or none) with t, src/dst asset and zone, decision, reason, ATT&CK tags; monitor alerts;
dam event time; per-10 s step generation, available supply, per-load delivered MW; consumer states + audit; SIS trips.

## Not supported, therefore not shown as fact
- Any vendor or cyber path into Lowmarsh → shown only as "No configured cyber path"; a separate vendor relationship
  to Lowmarsh appears only as a clearly marked **Not modeled (proposed)** note, never as a line or an event.
- A software vulnerability or CVE → none is modeled; the weakness is the permissive access *policy* plus the
  simulated assumption that the vendor session is abused (valid account).
- Per-line power flows → the grid is an aggregate balance; lines show "available", feeders show delivered MW.
