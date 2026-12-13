# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T12:08:28.067075+00:00 | 20 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `1317c5d3091913649630eca48cd41daa99c75ce1` | working tree clean | cases `evaluations/unseen_5a1.json` SHA-256 `1d444be051b8faf1037f3bdc731f900be0d4b87109d233ab4cad520127d8ecfa`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 974 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 20/20 (100.0%) | 100.0% | 65/65 (100.0%) | 20/20 (100.0%) | 449 / 1141 ms |
| general | 16/20 (80.0%) | 73.3% | 53/53 (100.0%) | 20/20 (100.0%) | 436 / 1202 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 570 / 609 ms | None |
| inventory | general | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 445 / 466 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 448 / 1141 ms | None |
| kitchen | general | 3/6 (50.0%) | 40.0% | 6/6 (100.0%) | 413 / 1182 ms | n-06, n-09, n-11 |
| staff | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 694 / 1293 ms | None |
| staff | general | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 444 / 1202 ms | None |
| demand | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 448 / 466 ms | None |
| demand | general | 4/5 (80.0%) | 75.0% | 5/5 (100.0%) | 452 / 1263 ms | n-17 |

Specialist findings: 20, citing valid evidence: 20/20 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
Different expected outcomes for n-11: specialist missing_data , general answered ['demand_month']. Out-of-department for the Kitchen agent; the general agent has no department boundary.
