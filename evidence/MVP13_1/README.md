# MVP13.1 — clarity fixes for the Propagation experiment (frontend only)

Branch `feature/mvp13-1-clarity` (from MVP13 head `c8f44df`). No backend, physics, attack, detection,
grid-math or result change. Every new label or state is computed from the recorded run (events,
dam event, grid steps, consumer audit, dam result) or from the recorded, configured policy.

| # | Gap | Fix | Data it comes from |
|---|---|---|---|
| 1 | "Reach" vs "reachable" | Line under the drawing: "Cyber reach = assets this campaign actually reached, not every asset the policy would allow". Per-asset access states: **access granted** (violet), **allowed, not attempted** (dashed violet outline, italic), **request denied** / **blocked** (grey) | allowed events up to the selected step; `configs[cfg].allowed_targets` minus every requested asset, excluding zones behind a blocked conduit |
| 2 | SIS on GRAND DAM | SIS-01 box and safety zone dimmed on GRAND runs ("Not present on GRAND DAM; HIGH DAM's safety system"); on HIGH runs "Active on HIGH DAM" with the recorded trip count | `scenarios[sid].dam`, `dam_result.sis_trips` |
| 3 | Causal storyline | Six-link cause chain under the verdict: unauthorized PLC write → gate forced shut → generation falls → grid sheds by priority → Lowmarsh loses supply → simulated protective shutdown. Each link shows the recorded time and value; links after the selected time say "Later in the run"; links after a stop say "Not reached" | write event, `dam_event`, first step with 0 MW, max unserved step, first Lowmarsh shortfall, consumer audit |
| 4 | Bare attack codes | Every A4 on this page and the Overview carries its name: "A4 (unauthorized PLC parameter write, T0836)" | constant label |
| 5 | Headline verdict | One verdict line per run, assembled from its fields: write decision, shutdown, cyber transitions into Lowmarsh, physical reach, monitor detections, recovery | run record |

Example verdicts (seed 0), as rendered:
- Permissive: "Lowmarsh shut down with cyber reach to it = 0. Cause: lost grid power, not a cyber path. The vendor reached 4 dam assets including the PLC, and its write took the dam's generation down."
- Least privilege: "PLC write denied by least privilege; the vendor reached only the jump host (GW-RA-01) and the historian (HIS-01), and there was no physical effect: every load kept full supply."
- Physical only: "Lowmarsh shut down with cyber reach to it = 0. Cause: lost grid power, not a cyber path. No vendor campaign ran; the dam event alone took generation down."
- Segmented: "Attack blocked at the segmentation boundary before the PLC; no physical effect: every load kept full supply."

## Screens
`screens/before/xzone-{S1,S4,P1}_1440.png` vs `screens/after/xzone-{S1,S4,P1,P2}_1440.png`,
`after/xzone-S2_1440_dark.png`, `after/xzone-S1_390.png`. 0 console errors in every capture.

## Verification (exact commands, raw results)
- `venv/bin/python tests/run_all.py` → 65 passed, 0 failed (`unit_results.txt`)
- `venv/bin/python tests/ui/ui_smoke.py --url http://127.0.0.1:8091` → 172 passed, 0 failed (`ui_smoke_results.txt`).
  37 new checks: verdict per scenario derived from the run, 6-link chain, SIS state follows the dam, no bare "A4",
  HMI-01 "allowed, not attempted" in Permissive, nothing "allowed, not attempted" behind the blocked conduit, reach definition shown.
- `venv/bin/python crosszone/experiments.py` → 0 files changed in `evidence/MVP12` (recorded results byte-identical)
- `git diff c8f44df -- dashboard/app.py dashboard/attack_scenario.py high_dam.py grand_dam.py attacker defense crosszone data impact metrics evidence/MVP12` → empty

## Note
The SIS trip count on HIGH runs is the recorded `sis_trips` value (for example 65 in P2 seed 0). It counts each
re-trip, because the level climbs back to the trip point repeatedly while the gate is held shut.

## Follow-up: SIS trip count explained on screen
On HIGH DAM runs a note under the drawing explains the high trip count from the run record ("Why 65 SIS trips…
about every 1.4 s… intended trip-and-reset cycle, not a fault"). Verified against the engine by replaying P2 seed 0
in-process: 65 trips, all 65 inside the 90 s forced-gate window (t 82.7 to 172.7 s), median interval 1.4 s, none
outside it. UI test now 174 passed, 0 failed (2 new checks: note shown on P2 with the recorded count, hidden on GRAND).
