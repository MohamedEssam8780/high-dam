# MVP13 — code review (code-review skill, medium, `3f638c4..HEAD`)

10 findings (3 important, 7 nits). All fixed and covered by a test where testable.

| # | Severity | Finding | Fix | Test |
|---|---|---|---|---|
| 1 | important | Substation limits silently dropped when a region is copied (`region_with_dam`, negative-control region) | Copies use `dataclasses.replace`, so every field is kept | `test_region_copy_keeps_substation_limits` |
| 2 | important | Priority invariant excused a lower-class load served on the **same** full substation as a short higher-class load | Exception now only applies to lower-class loads on a *different* substation | `test_invariant_catches_priority_inversion_inside_a_full_substation` |
| 3 | important | S4 drawing showed the vendor path into the PLC as allowed (the historian read was allowed, the PLC write denied) | The PLC branch follows the PLC-write decision itself; "PLC write denied" mark | UI: `S4 drawing marks the PLC write as denied`, `never marks the PLC as reached` |
| 4 | nit | Checker verdict ignored exploratory-informed checks, while the pre-registered rule counts every check | PASS = every check; a design-only subset is reported alongside | re-run: 8/8 PASS under the strict rule |
| 5 | nit | Checker did not verify the config it runs equals the pre-registered one | Assertion before each scenario | — |
| 6 | nit | "No false alarms" counted IDS only | Shows IDS and physics-detector normal-run counts | UI ledger check |
| 7 | nit | Hard-coded "/10" denominators; NaN on missing rows | Real run counts; "—" when missing | — |
| 8 | nit | Overview never retried after a failed first load | Reset `built` on error | — |
| 9 | nit | Frozen region held a mutable dict (unhashable, mutable after validation) | Stored as a sorted tuple; `.caps` returns a dict copy | `test_capped_region_is_hashable_and_immutable` |
| 10 | nit | Theme button reloaded even when the choice could not be saved | Switches in place (and says so) when storage is blocked | — |

After fixes: unit 65/65, UI 135/135, re-run of the 80 recorded runs byte-identical.
