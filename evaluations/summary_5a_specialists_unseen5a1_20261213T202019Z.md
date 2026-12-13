# Phase 5A specialized agents vs general agent

qwen2.5:3b | 2026-12-13T20:20:19.704139+00:00 | 20 fresh scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `16351f92f7ecdff5508573a1e2cd00f4f8585816` | working tree clean | cases `evaluations/unseen_5a1.json` SHA-256 `1d444be051b8faf1037f3bdc731f900be0d4b87109d233ab4cad520127d8ecfa`

Run order alternates per case (specialist first on even-indexed cases, general first on odd).
Warm-up before timing: POST /agents/staff took 1157 ms (HTTP 200), not scored.

| System | Factual accuracy | Completeness | Grounded claims | Task completion | Latency median / p95 |
|---|---:|---:|---:|---:|---:|
| specialist | 20/20 (100.0%) | 100.0% | 65/65 (100.0%) | 20/20 (100.0%) | 555 / 1249 ms |
| general | 15/20 (75.0%) | 66.7% | 48/48 (100.0%) | 20/20 (100.0%) | 549 / 1422 ms |

| Department | System | Accuracy | Completeness | Task completion | Latency median / p95 | Failed cases |
|---|---|---:|---:|---:|---:|---|
| inventory | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 700 / 777 ms | None |
| inventory | general | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 549 / 612 ms | None |
| kitchen | specialist | 6/6 (100.0%) | 100.0% | 6/6 (100.0%) | 564 / 641 ms | None |
| kitchen | general | 3/6 (50.0%) | 40.0% | 6/6 (100.0%) | 549 / 599 ms | n-06, n-09, n-11 |
| staff | specialist | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 859 / 1468 ms | None |
| staff | general | 4/4 (100.0%) | 100.0% | 4/4 (100.0%) | 510 / 1422 ms | None |
| demand | specialist | 5/5 (100.0%) | 100.0% | 5/5 (100.0%) | 551 / 602 ms | None |
| demand | general | 3/5 (60.0%) | 50.0% | 5/5 (100.0%) | 541 / 1481 ms | n-17, n-20 |

Specialist findings: 20, citing valid evidence: 20/20 (100.0%).
Accuracy requires the expected status, every required oracle claim and no unsupported claim. Task completion requires the expected status and completion state.
Different expected outcomes for n-11: specialist missing_data , general answered ['demand_month']. Out-of-department for the Kitchen agent; the general agent has no department boundary.
