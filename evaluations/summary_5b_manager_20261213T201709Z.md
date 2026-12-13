# Phase 5B Manager Agent comparison

qwen2.5:3b | 2026-12-13T20:17:09.639160+00:00 | 24 scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `16351f92f7ecdff5508573a1e2cd00f4f8585816` | working tree clean | cases `evaluations/unseen_5b1.json` SHA-256 `2603ec2437587cc59fdaa0c87988fae2c6052649e52956f914b5c2a18ca1315e`

The first system rotates per case. Warm-up request: 1021 ms, not scored.

| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | Departments exact | Latency median / p95 | Failed cases |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| manager | 23/24 (95.8%) | 95.8% | 344/345 (99.7%) | 21/24 (87.5%) | 24/24 (100.0%) | 15/24 (62.5%) | 59 / 1683 ms | a-40 |
| deterministic | 23/24 (95.8%) | 96.0% | 324/324 (100.0%) | 21/24 (87.5%) | 24/24 (100.0%) | 16/24 (66.7%) | 43 / 64 ms | a-18 |
| model_assisted | 14/24 (58.3%) | 79.3% | 285/293 (97.3%) | 18/24 (75.0%) | 24/24 (100.0%) | 14/24 (58.3%) | 1389 / 3270 ms | a-02, a-04, a-12, a-16, a-22, a-28, a-32, a-34, a-40, a-46 |
| general | 8/24 (33.3%) | 47.1% | 140/149 (94.0%) | 15/24 (62.5%) | 17/24 (70.8%) | 12/24 (50.0%) | 1082 / 3038 ms | a-00, a-02, a-04, a-12, a-14, a-16, a-18, a-20, a-22, a-28, a-30, a-34, a-38, a-40, a-42, a-44 |
| adaptive | 8/24 (33.3%) | 49.0% | 152/161 (94.4%) | 15/24 (62.5%) | 15/24 (62.5%) | 12/24 (50.0%) | 1063 / 2882 ms | a-00, a-02, a-04, a-10, a-12, a-14, a-16, a-20, a-22, a-28, a-30, a-34, a-38, a-40, a-42, a-44 |

| Accuracy by kind | manager | deterministic | model_assisted | general | adaptive |
|---|---:|---:|---:|---:|---:|
| two areas | 6/6 (100.0%) | 6/6 (100.0%) | 4/6 (66.7%) | 3/6 (50.0%) | 2/6 (33.3%) |
| three or more areas | 6/6 (100.0%) | 5/6 (83.3%) | 3/6 (50.0%) | 0/6 (0.0%) | 1/6 (16.7%) |
| unnamed situation | 6/6 (100.0%) | 6/6 (100.0%) | 3/6 (50.0%) | 3/6 (50.0%) | 3/6 (50.0%) |
| partly unavailable | 5/6 (83.3%) | 6/6 (100.0%) | 4/6 (66.7%) | 2/6 (33.3%) | 2/6 (33.3%) |

Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state compares complete, partial, missing and unauthorized. Departments come from the tools that ran; extra departments do not lower accuracy.
