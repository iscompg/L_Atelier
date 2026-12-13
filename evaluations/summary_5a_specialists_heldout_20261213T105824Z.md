# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T10:58:24.835650+00:00 | 14 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `9f531df98f7842bda85d00b0a289bdf4ee80fecc` | working tree clean | cases `evaluations/heldout_5a.json` SHA-256 `7c205e2ade51339589a602552f67d424511e444d8c0736d11ad473347dbe7fc7`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 1016 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 14/14 (100.0%) | 100.0% | 33/33 (100.0%) | 14/14 (100.0%) | 603 / 1645 ms |
| general | 9/14 (64.3%) | 58.3% | 23/24 (95.8%) | 14/14 (100.0%) | 647 / 3132 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 857 / 910 ms | None |
| inventory | general | 2/4 (50.0%) | 33.3% | 4/4 (100.0%) | 614 / 3132 ms | h-02, u-01 |
| kitchen | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 601 / 704 ms | None |
| kitchen | general | 2/4 (50.0%) | 50.0% | 4/4 (100.0%) | 1038 / 1710 ms | h-04, u-02 |
| staff | specialist | 2/2 (100.0%) | 100.0% | 2/2 (100.0%) | 580 / 582 ms | None |
| staff | general | 2/2 (100.0%) | 100.0% | 2/2 (100.0%) | 646 / 692 ms | None |
| demand | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 931 / 1645 ms | None |
| demand | general | 3/4 (75.0%) | 66.7% | 4/4 (100.0%) | 662 / 822 ms | h-09 |

Specialist findings: 10, citing valid evidence: 10/10 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
Different expected outcomes for u-03: specialist missing_data , general answered ['shift:waiter']. Out-of-department for the Kitchen agent; the general agent has no department boundary.
