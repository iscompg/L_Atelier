# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-11T20:08:32.820521+00:00 | 14 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `0d01f7df632cee6848b3492528fc8565143851b0` | working tree clean | cases `evaluations/heldout_5a.json` SHA-256 `7c205e2ade51339589a602552f67d424511e444d8c0736d11ad473347dbe7fc7`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 11/14 (78.6%) | 90.9% | 42/43 (97.7%) | 12/14 (85.7%) | 865 / 8161 ms |
| general | 7/14 (50.0%) | 50.0% | 22/25 (88.0%) | 13/14 (92.9%) | 700 / 3795 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 3/4 (75.0%) | 100.0% | 3/4 (75.0%) | 1234 / 8161 ms | h-03 |
| inventory | general | 1/4 (25.0%) | 33.3% | 3/4 (75.0%) | 1623 / 3795 ms | h-02, h-03, u-01 |
| kitchen | specialist | 2/4 (50.0%) | 66.7% | 3/4 (75.0%) | 819 / 2367 ms | h-05, u-03 |
| kitchen | general | 1/4 (25.0%) | 25.0% | 4/4 (100.0%) | 1386 / 2257 ms | h-04, h-05, u-02 |
| staff | specialist | 2/2 (100.0%) | 100.0% | 2/2 (100.0%) | 1243 / 1796 ms | None |
| staff | general | 2/2 (100.0%) | 100.0% | 2/2 (100.0%) | 587 / 588 ms | None |
| demand | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 1079 / 1721 ms | None |
| demand | general | 3/4 (75.0%) | 66.7% | 4/4 (100.0%) | 647 / 751 ms | h-09 |

Specialist findings: 13, citing valid evidence: 13/13 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
Different expected outcomes for u-03: specialist missing_data , general answered ['shift:waiter']. Out-of-department for the Kitchen agent; the general agent has no department boundary.
