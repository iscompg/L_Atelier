# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T11:22:53.171280+00:00 | 14 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `472a58ffbcc281fe5ee564dfc6d948977ccd4e02` | working tree clean | cases `evaluations/heldout_5a.json` SHA-256 `8b96a1f9da92213ef8a4484b9ebe83647d19c57d878232feb19a2a6ba4d2582e`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 1149 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 14/14 (100.0%) | 100.0% | 33/33 (100.0%) | 14/14 (100.0%) | 627 / 1340 ms |
| general | 10/14 (71.4%) | 66.7% | 22/23 (95.7%) | 14/14 (100.0%) | 594 / 2093 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 704 / 745 ms | None |
| inventory | general | 2/4 (50.0%) | 33.3% | 4/4 (100.0%) | 596 / 2093 ms | h-02, u-01 |
| kitchen | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 598 / 635 ms | None |
| kitchen | general | 3/4 (75.0%) | 75.0% | 4/4 (100.0%) | 974 / 1419 ms | h-04 |
| staff | specialist | 2/2 (100.0%) | 100.0% | 2/2 (100.0%) | 939 / 1340 ms | None |
| staff | general | 2/2 (100.0%) | 100.0% | 2/2 (100.0%) | 576 / 590 ms | None |
| demand | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 708 / 1317 ms | None |
| demand | general | 3/4 (75.0%) | 66.7% | 4/4 (100.0%) | 558 / 668 ms | h-09 |

Specialist findings: 10, citing valid evidence: 10/10 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
Different expected outcomes for u-03: specialist missing_data , general answered ['shift:waiter']. Out-of-department for the Kitchen agent; the general agent has no department boundary.
