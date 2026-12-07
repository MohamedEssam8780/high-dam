# W2.1 — Power-allocation algorithm (Simplified Aggregate Supply-and-Demand Model)

This is **not** an AC power-flow, optimal-dispatch or stability model. There are no voltages, angles,
reactive power, losses or line flows. Each 10 s step is one aggregate MW balance for REGION WEST.
Code: `crosszone/grid.py` (`solve_step`, `_solve_with_substations`, `check_invariants`).

## Inputs per step
- `G`: available dam generation, MW. This is the trailing 30 s mean of the dam engine's real reg-11
  signal (`generation_intervals`); the window length is **Assumed**.
- Configured constants (`REGION_WEST`): dam line TL-W1 70 MW, reserve import 8 MW over tie TL-W2
  (8 MW), and loads with demand, priority and substation. Substation limits are optional and
  `None` in the configured region.

## Constraint order (applied in this order, every step)
1. **Available generation.** `G ≥ 0`; negative or NaN values raise. This applies to `G` and to
   the reserve import.
2. **Transfer capacity.** `avail_dam = min(G, TL-W1 cap)` and `avail_res = min(import, TL-W2 cap)`.
   Supply = `avail_dam + avail_res`; it can never exceed the summed line capacity.
3. **Per-substation capacity** (only if `substation_caps` is set). Each substation can pass at most
   its limit, summed over all classes.
4. **Demand by priority.** Classes are served in the order CRITICAL, HIGH, STANDARD. For each class:
   - each substation offers its class members `min(their demand, its remaining capacity)`;
   - the class receives `min(sum of offers, remaining supply)`, scaled pro-rata across substations;
   - inside a substation, the share is pro-rata by demand;
   - remaining supply and remaining substation capacity are reduced before the next class.

   Without substation limits, this reduces exactly to the original rule: a class gets
   `min(class demand, remaining)`, pro-rata. The recorded runs use that original code path
   unchanged; re-running all 80 runs after this change gave byte-identical files.
5. **Delivered vs unserved.** `delivered_i ≤ demand_i`, `unserved_i = demand_i − delivered_i`. All
   shortfall counts as load shedding under this policy (`shed_i = unserved_i`).

## Invariants (checked on every step; a violation raises instead of being silently accepted)
- delivered ≤ available ≤ transfer capacity; delivered ≤ demand; demand = delivered + unserved.
- No load is over-served or negative.
- No substation is above its limit.
- Priority: a lower class is never served while a higher class is short, **unless** the short
  higher-class load sits behind a substation that is already full (that energy cannot reach it).

## Edge cases tested (`tests/test_mvp12_grid_edges.py`, 8 tests)
| Case | Expected and asserted |
|---|---|
| Generation > demand (200 MW) | available capped at 70 + 8; delivered 34 = demand; nothing shed |
| Generation < demand (10 MW) | 18 MW supply: critical 8, high 9, standard share the last 1 MW pro-rata (Fennick 9/17 MW) |
| Transfer < generation (line 20 MW, G 60) | available 28, not 68; 6 MW unserved |
| Substation cannot meet its loads (SS-W2 = 10 MW) | Lowmarsh (High) 9, Ashgrove (Standard) 1; substation exactly full |
| Substation limit vs lower class elsewhere (SS-W1 = 5 MW) | Kestrel (Critical) 5 and short; Ashgrove (Standard, other substation) still 8 |
| Total generation loss (G = 0) | import only: critical served, others 0; with no import, everything unserved |
| Non-binding limits | identical to the model without substation limits |
| Invalid limit | negative substation limit rejected |

## Limitations
Aggregate balance only: no topology-dependent flows between substations, no N-1, no ramping or
frequency response, no time coupling beyond the 30 s mean. The configured REGION WEST has no
substation limits. Limits are exercised in tests, not in the recorded experiments.
