# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-11T19:26:11.991006+00:00 | 24 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 22/24 (91.7%) | 87.5% | 106/106 (100.0%) | 24/24 (100.0%) | 782 / 1953 ms |
| general | 22/24 (91.7%) | 87.5% | 81/82 (98.8%) | 24/24 (100.0%) | 684 / 1171 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 1026 / 2003 ms | None |
| inventory | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 655 / 852 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 1130 / 1953 ms | None |
| kitchen | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 765 / 1799 ms | None |
| staff | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 623 / 1004 ms | None |
| staff | general | 4/5 (80.0%) | 66.7% | 5/5 (100.0%) | 613 / 683 ms | stf-03 |
| demand | specialist | 5/7 (71.4%) | 60.0% | 7/7 (100.0%) | 718 / 944 ms | dem-04, dem-05 |
| demand | general | 6/7 (85.7%) | 80.0% | 7/7 (100.0%) | 866 / 1171 ms | dem-05 |

Specialist findings: 33, citing valid evidence: 33/33 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
