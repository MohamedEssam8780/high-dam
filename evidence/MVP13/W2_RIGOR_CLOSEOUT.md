# MVP13 W2 — P1 research-rigor closeout

Covers W2.2 to W2.5. W2.1 (grid algorithm) is in `W2_1_GRID_ALGORITHM.md`. W2 touched the grid
model (additively), docs, tests and evidence only. It did not touch dam physics, the attack engine
or the historical 160-trial results.

## 1. Pre-registered expected outcomes (W2.2)
- `PREREGISTRATION.json` states hypotheses A, B, B-control and C, plus per-scenario directional
  expectations and a pass rule (each check must hold in all 10 seeds). It was **committed as
  `10e20c5` before** the confirmatory run.
- Honest timing: MVP12 had already run these scenarios once (exploratory). The expectations follow
  from the design (policy rules, the A4 register effect, the priority policy), not from measured
  magnitudes. Two P2 expectations could only be known from the exploratory result; they are
  flagged `informed_by_exploratory` and reported separately.
- Confirmatory run: `venv/bin/python crosszone/prereg_check.py` → `confirmatory/results.md`,
  `results.json`, `run_log.txt`. The log records each scenario's expectation before running it.

| Hypothesis | Scenarios | Result (checks held in 10/10 seeds) |
|---|---|---|
| A: access resolved only by policy; every transition logged | S1, S5, S4, S2, S3 | **PASS**: 5 of 5 transitions logged with all fields; write allowed (S1, S5), denied (S4), blocked (S2, S3) |
| B: Lowmarsh affected electrically, no cyber event | P1 (and P2) | **PASS**: no cyber events; shutdown in every seed; every audit record names `PHYSICAL_DEPENDENCY`; 0 conduits |
| B-control: no shutdown on its own supply | N1 | **PASS**: 0 shutdowns |
| C: cyber and physical reach are separate paths | S1 to S5 | **PASS**: allowed transitions only ever reach Z-DMZ or Z-DAM-CTRL; 0 into Z-CONSUMER, while physical reach includes Lowmarsh (S1, S5) |
| P2 exploratory-informed | P2 | shutdown 10/10 and recovery 10/10 held (reported separately) |

**What the confirmatory run does and does not add.** The engine and policy are deterministic for a
given seed. The 80 confirmatory run files are byte-identical to the exploratory ones
(`confirmatory/runs_sha256.txt`: 80 identical, 0 different). So the run adds no new sampling
evidence. Its value is that success was defined, written and committed before the check, and is
now enforced by a script, so it cannot be redefined after seeing a result.

## 2. Research-question wording (W2.3)
"Independent safety controls" means the **dam's independent SIS (SIS-01)**: implemented
(`defense/sis.py`), on its own isolated channel, tested (`tests/test_sis.py`, 90-trial baseline)
and exercised by P2. **Lowmarsh has no SIS**, only a generic simulated protective-shutdown state.
This is now stated next to the research question in `evidence/MVP12/README.md`. No page or document
claims otherwise; a repository-wide grep found no Lowmarsh–SIS claim.

## 3. The single defined cyber path, and what the analogues show (W2.4)
There is exactly one modeled trust relationship, `RA-CORVANE-DAM`, and one path:

```
VND-WS-01 (Z-VENDOR) ──C-VND-DMZ──▶ GW-RA-01 (Z-DMZ) ──C-DMZ-CTRL──▶ EWS-01 / HIS-01 / PLC-01 (Z-DAM-CTRL)
```
- No conduit exists to Z-DAM-SAFETY (SIS-01), Z-GRID, or Z-CONSUMER (Lowmarsh).
- The only attempt toward Lowmarsh (the shared-vendor probe) returns `NO_PATH` under every
  configuration (tested).
- Lowmarsh's link to the dam is the physical dependency `PHY-WEST-LOWMARSH`, which carries
  electricity only, never access.

| Real-world analogue | What it shows (public reporting, generic framing) | What it does **not** prove about this lab |
|---|---|---|
| Ukraine grid 2015 | Remote access with valid credentials into control systems was used to open breakers, causing customer outages. Anchors T0822, T0859, T0886 and the power-consequence leg. | It was not a vendor pivot between organisations, and not a dam. Our grid and consumer chain are fictional and aggregate. |
| Target / Fazio 2013 | A third party's stolen credentials gave initial access, and missing segmentation let attackers reach other systems. Anchors the vendor-access and segmentation configurations. | It was an IT retail network, not OT. It is not evidence that a vendor relationship lets attackers move from one of the vendor's customers to another. |
| Havex / Dragonfly 2013–14 | Trojanized ICS vendor software from vendor websites reached energy-sector customers: a shared vendor as a **supply-chain** exposure (T0862). | We do not model supply-chain compromise (T0862 deliberately unmapped). Targeting shared vendors or products is not proof of an organisation-to-organisation network pivot. |
| Colonial Pipeline 2021 | An IT-side incident led to a precautionary operational shutdown and a downstream fuel-supply impact. | The shutdown was an operator decision, not an automatic protective trip, and it says nothing about electrical dependency. Our analogy is only "consequence without OT compromise". |
| Shamoon 2012 | A wiper on the corporate network caused a large business disruption. | It is not evidence of OT or physical impact, and it is not modeled here. It is motivation only. |
| Triton / TRISIS 2017 | Attackers went after the safety system itself, because it is the last independent layer. | It does not show that an SIS shortens downstream grid outages. Our P2 result is a property of this model only. |

## 4. Reach metrics, business impact, recovery (W2.5)
**Access definition.** An asset counts as *reached* when the policy engine returns `ALLOW` for a
request by the vendor identity whose destination is that asset (logon, session, read or write).
Denied, blocked and no-path attempts do not count.

| Metric | Definition | Unit and range here |
|---|---|---|
| **Cyber reach** | Distinct assets reached by allowed transitions in a run (zones also reported) | assets, 0 to 4 |
| **Physical reach** | REGION WEST loads (consumers or nodes) with unserved demand > 0 at any step of the energy model | loads, 0 to 4 |

The two are kept separate everywhere: separate fields, separate bars on one count axis, never
summed. There is no combined impact score.

**Business-impact indicator (optional, included).** Unserved energy by priority class, in MWh, is
the sum over steps of unserved MW × 10 s / 3600, grouped by the configured priority class. It shows
*which* class of consumer lost service. No economic or monetary value is attached.

| Scenario | Critical | High (Lowmarsh) | Standard |
|---|---|---|---|
| S1, S5, P1 | 0.000 | 0.503 | 0.995 |
| P2 (SIS dam) | 0.000 | 0.165 | 0.405 |
| N1 (Lowmarsh off grid) | 0.000 | 0.000 (not a grid load) | 0.962 |
| S2, S3, S4 | 0 | 0 | 0 |

(Means over 10 seeds, from `confirmatory/results.md`.)

**Recovery: decision.** P1 measures recovery only in one narrow, defined sense: whether Lowmarsh
returns to `NORMAL` within the 300 s window after a protective shutdown. It follows from the
measured generation series and the **configured** restore rule (3 steps at full supply). It is
**not** a real-world restoration time and is not part of the cyber or physical reach metrics. It is
reported as a secondary result (Overview ledger row 5, defined there as "within 300 s"): P2 10 of
10 recovered, P1 0 of 10.
