# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T11:23:20.259830+00:00 | 27 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `472a58ffbcc281fe5ee564dfc6d948977ccd4e02` | working tree clean | cases `inline CASES` SHA-256 `0975ed4b6f71fec79aea3e67781d7dbda0c63000a162747ffedf71ee04e80092`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 1245 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 27/27 (100.0%) | 100.0% | 96/96 (100.0%) | 27/27 (100.0%) | 572 / 781 ms |
| general | 25/27 (92.6%) | 89.5% | 90/91 (98.9%) | 27/27 (100.0%) | 564 / 654 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 675 / 781 ms | None |
| inventory | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 566 / 588 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 602 / 674 ms | None |
| kitchen | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 530 / 630 ms | None |
| staff | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 491 / 1251 ms | None |
| staff | general | 4/5 (80.0%) | 66.7% | 5/5 (100.0%) | 512 / 621 ms | stf-03 |
| demand | specialist | 10/10 (100.0%) | 100.0% | 10/10 (100.0%) | 562 / 620 ms | None |
| demand | general | 9/10 (90.0%) | 87.5% | 10/10 (100.0%) | 600 / 658 ms | dem-10 |

Specialist findings: 28, citing valid evidence: 28/28 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
