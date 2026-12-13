# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T10:57:38.583796+00:00 | 20 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `9f531df98f7842bda85d00b0a289bdf4ee80fecc` | working tree clean | cases `evaluations/unseen_5a1.json` SHA-256 `43b49c2426aabc0affff534f48293a40ede118d38e0aff6a5b20ac32c31e826d`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 7738 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 15/20 (75.0%) | 85.7% | 104/104 (100.0%) | 17/20 (85.0%) | 735 / 1797 ms |
| general | 14/20 (70.0%) | 66.7% | 60/60 (100.0%) | 19/20 (95.0%) | 652 / 2346 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 4/5 (80.0%) | 100.0% | 4/5 (80.0%) | 858 / 1703 ms | n-05 |
| inventory | general | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 611 / 1678 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 633 / 1130 ms | None |
| kitchen | general | 3/6 (50.0%) | 40.0% | 6/6 (100.0%) | 577 / 704 ms | n-06, n-09, n-11 |
| staff | specialist | 3/4 (75.0%) | 100.0% | 3/4 (75.0%) | 1620 / 1980 ms | n-15 |
| staff | general | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 684 / 2346 ms | None |
| demand | specialist | 2/5 (40.0%) | 50.0% | 4/5 (80.0%) | 729 / 901 ms | n-16, n-18, n-19 |
| demand | general | 2/5 (40.0%) | 50.0% | 4/5 (80.0%) | 746 / 2501 ms | n-17, n-18, n-19 |

Specialist findings: 32, citing valid evidence: 32/32 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
Different expected outcomes for n-11: specialist missing_data , general answered ['demand_month']. Out-of-department for the Kitchen agent; the general agent has no department boundary.
