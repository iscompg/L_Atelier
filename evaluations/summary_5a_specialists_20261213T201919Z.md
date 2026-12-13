# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T20:19:19.255524+00:00 | 27 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `16351f92f7ecdff5508573a1e2cd00f4f8585816` | working tree clean | cases `inline CASES` SHA-256 `0975ed4b6f71fec79aea3e67781d7dbda0c63000a162747ffedf71ee04e80092`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 1159 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 27/27 (100.0%) | 100.0% | 96/96 (100.0%) | 27/27 (100.0%) | 551 / 1227 ms |
| general | 25/27 (92.6%) | 89.5% | 90/91 (98.9%) | 27/27 (100.0%) | 552 / 643 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 731 / 786 ms | None |
| inventory | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 615 / 638 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 635 / 832 ms | None |
| kitchen | general | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 579 / 643 ms | None |
| staff | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 513 / 1227 ms | None |
| staff | general | 4/5 (80.0%) | 66.7% | 5/5 (100.0%) | 531 / 552 ms | stf-03 |
| demand | specialist | 10/10 (100.0%) | 100.0% | 10/10 (100.0%) | 544 / 1435 ms | None |
| demand | general | 9/10 (90.0%) | 87.5% | 10/10 (100.0%) | 559 / 673 ms | dem-10 |

Specialist findings: 28, citing valid evidence: 28/28 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
