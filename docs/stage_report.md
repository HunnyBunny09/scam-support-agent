# Shadow mode: promotion and demotion report

Generated from `agent/data/stages.json` and the audit log by `analysis/stage_report.py`. Thresholds (A6): promote one
step at 95% agreement over the last 200 decided cases with zero critical disagreements (and at least 20 cases at the
current stage); demote one step if the error rate over the latest 100 exceeds 3% or on any critical failure.

| Action | Stage | Decided cases | Agreement (last 200) | Critical | Error rate (last 100) | Highest allowed |
| --- | --- | --- | --- | --- | --- | --- |
| A-03 | shadow | 95 | 98.9% | 1 | 1.1% | autonomous |
| A-04 | shadow | 283 | 97.0% | 0 | 4.0% | autonomous |
| A-05 | shadow | 156 | 98.7% | 0 | 2.0% | approval |
| A-06 | shadow | 61 | 95.1% | 0 | 4.9% | approval |
| A-07 | shadow | 0 | - | 0 | - | approval |
| A-08 | shadow | 0 | - | 0 | - | approval |

Emergency hold switched on; emergency holds placed: 20.

## Stage changes, kill switch and overrides (from the audit log)

| Time | Actor | Change | Policy version |
| --- | --- | --- | --- |
| 2026-12-13T11:31:35 | system | A-04: shadow -> approval: A6 promotion: agreement 97.0% over 200 cases, 0 critical; within A3 autonomy approved by Chief Compliance Officer (policy 1.1) | 1.1 |
| 2026-12-13T11:32:45 | system | A-04: approval -> autonomous: A6 promotion: agreement 97.5% over 200 cases, 0 critical; within A3 autonomy approved by Chief Compliance Officer (policy 1.1) | 1.1 |
| 2026-12-13T11:35:07 | system | A-04: autonomous -> approval: error rate above 3% over the latest 100 (A6) | 1.1 |
| 2026-12-13T11:35:07 | system | A-04: approval -> shadow: error rate above 3% over the latest 100 (A6) | 1.1 |
| 2026-12-13T11:36:21 | system | A-04: shadow -> approval: A6 promotion: agreement 96.5% over 200 cases, 0 critical; within A3 autonomy approved by Chief Compliance Officer (policy 1.1) | 1.1 |
| 2026-12-13T11:36:26 | system | A-04: approval -> shadow: error rate above 3% over the latest 100 (A6) | 1.1 |

## Critical disagreements

- A-03: case C00364 (rejected by the reviewer; the agent would have acted alone)
- A-04: case C00124 (rejected by the reviewer; the agent would have acted alone)

## Why each stage is where it is

- **A-03** (shadow): 95 decided; needs 105 more decided cases for a 200-case window.
- **A-04** (shadow): 283 decided; window full; agreement decides.
- **A-05** (shadow): 156 decided; needs 44 more decided cases for a 200-case window.
- **A-06** (shadow): 61 decided; needs 139 more decided cases for a 200-case window.
- **A-07** (shadow): 0 decided; needs 200 more decided cases for a 200-case window.
- **A-08** (shadow): 0 decided; needs 200 more decided cases for a 200-case window.
