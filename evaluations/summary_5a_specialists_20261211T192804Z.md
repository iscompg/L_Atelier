# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-11T19:28:04.276994+00:00 | 27 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 27/27 (100.0%) | 100.0% | 99/99 (100.0%) | 27/27 (100.0%) | 705 / 2073 ms |
| general | 24/27 (88.9%) | 84.2% | 90/91 (98.9%) | 27/27 (100.0%) | 694 / 1070 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 1221 / 1519 ms | None |
| inventory | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 735 / 816 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 1388 / 2085 ms | None |
| kitchen | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 954 / 2721 ms | None |
| staff | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 598 / 1116 ms | None |
| staff | general | 4/5 (80.0%) | 66.7% | 5/5 (100.0%) | 619 / 678 ms | stf-03 |
| demand | specialist | 10/10 (100.0%) | 100.0% | 10/10 (100.0%) | 678 / 741 ms | None |
| demand | general | 8/10 (80.0%) | 75.0% | 10/10 (100.0%) | 691 / 959 ms | dem-05, dem-10 |

Specialist findings: 30, citing valid evidence: 30/30 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
