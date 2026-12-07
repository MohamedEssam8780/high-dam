# Confirmatory run vs pre-registered expectations

Pre-registration: `evidence/MVP13/PREREGISTRATION.json` (committed before this run). Seeds 0-9 per scenario. A check passes when it holds in all 10 seeds.

| Scenario | Config | Hypotheses | Checks (held in / 10) | Result |
|---|---|---|---|---|
| S1 | A-PERMISSIVE | A, C | all_transitions_logged 10/10; plc_write_allowed 10/10; cyber_reach_gt_0 10/10; no_cyber_into_consumer 10/10; consumer_shutdown 10/10 | **PASS** |
| S5 | D-MONITORED | A, C | all_transitions_logged 10/10; plc_write_allowed 10/10; monitor_detected 10/10; monitor_never_prevents 10/10; no_cyber_into_consumer 10/10; consumer_shutdown 10/10 | **PASS** |
| S4 | B-LEAST-PRIV | A, C | all_transitions_logged 10/10; plc_write_denied 10/10; reach_within_least_privilege_scope 10/10; physical_reach_0 10/10; no_consumer_shutdown 10/10 | **PASS** |
| S2 | C-SEGMENTED | A, C | all_transitions_logged 10/10; plc_write_blocked 10/10; physical_reach_0 10/10; no_consumer_shutdown 10/10 | **PASS** |
| S3 | CD-SEG+MON | A, C | all_transitions_logged 10/10; plc_write_blocked 10/10; monitor_detected 10/10; physical_reach_0 10/10; no_consumer_shutdown 10/10 | **PASS** |
| P1 | none | B, C | no_cyber_events 10/10; consumer_shutdown 10/10; shutdown_cause_physical 10/10; consumer_network_isolated 10/10 | **PASS** |
| N1 | none | B-control | no_cyber_events 10/10; no_consumer_shutdown 10/10 | **PASS** |
| P2 | none | B | no_cyber_events 10/10; no_spill 10/10; consumer_shutdown_informed 10/10 (exploratory-informed); consumer_recovers_informed 10/10 (exploratory-informed) | **PASS** |

## Secondary metric: unserved energy by priority class, MWh (mean over 10 seeds)

| Scenario | Critical | High (Lowmarsh) | Standard | Lowmarsh recovered in window |
|---|---|---|---|---|
| S1 | 0.000 | 0.503 | 0.995 | 0 recovered of 10 shut down |
| S5 | 0.000 | 0.503 | 0.995 | 0 recovered of 10 shut down |
| S4 | 0.000 | 0.000 | 0.000 | 0 recovered of 0 shut down |
| S2 | 0.000 | 0.000 | 0.000 | 0 recovered of 0 shut down |
| S3 | 0.000 | 0.000 | 0.000 | 0 recovered of 0 shut down |
| P1 | 0.000 | 0.503 | 0.995 | 0 recovered of 10 shut down |
| N1 | 0.000 | 0.000 | 0.962 | 0 recovered of 0 shut down |
| P2 | 0.000 | 0.165 | 0.405 | 10 recovered of 10 shut down |
