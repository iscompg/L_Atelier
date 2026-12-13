# Phase 5B Manager Agent comparison

qwen2.5:3b | 2026-12-13T21:33:57.983656+00:00 | 24 scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `49d828140546d62c3f24d81726d23d3d45bc92ee` | working tree dirty | cases `evaluations/unseen_5b.json` SHA-256 `f8110e019ac7801881be48be1e9701fcb3aa67780de6c5f88660782ce70687d0`

The first system rotates per case. Warm-up request: 1305 ms, not scored.

| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | Departments exact | Latency median / p95 | Failed cases |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| manager | 24/24 (100.0%) | 100.0% | 243/243 (100.0%) | 23/24 (95.8%) | 24/24 (100.0%) | 23/24 (95.8%) | 51 / 193 ms | None |
| deterministic | 24/24 (100.0%) | 100.0% | 243/243 (100.0%) | 23/24 (95.8%) | 24/24 (100.0%) | 23/24 (95.8%) | 50 / 151 ms | None |
| model_assisted | 23/24 (95.8%) | 99.6% | 219/220 (99.5%) | 22/24 (91.7%) | 24/24 (100.0%) | 23/24 (95.8%) | 2081 / 6950 ms | m-11 |
| general | 10/24 (41.7%) | 52.7% | 140/143 (97.9%) | 22/24 (91.7%) | 11/24 (45.8%) | 11/24 (45.8%) | 1017 / 3012 ms | m-02, m-04, m-05, m-06, m-08, m-09, m-10, m-11, m-12, m-13, m-14, m-15, m-19, m-20 |
| adaptive | 11/24 (45.8%) | 57.4% | 144/147 (98.0%) | 22/24 (91.7%) | 12/24 (50.0%) | 12/24 (50.0%) | 1123 / 3211 ms | m-02, m-04, m-05, m-08, m-09, m-10, m-11, m-12, m-13, m-14, m-15, m-19, m-20 |

| Accuracy by kind | manager | deterministic | model_assisted | general | adaptive |
|---|---:|---:|---:|---:|---:|
| two departments | 6/6 (100.0%) | 6/6 (100.0%) | 6/6 (100.0%) | 2/6 (33.3%) | 3/6 (50.0%) |
| three or more | 4/4 (100.0%) | 4/4 (100.0%) | 4/4 (100.0%) | 1/4 (25.0%) | 1/4 (25.0%) |
| implicit | 4/4 (100.0%) | 4/4 (100.0%) | 3/4 (75.0%) | 0/4 (0.0%) | 0/4 (0.0%) |
| entity | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 1/2 (50.0%) | 1/2 (50.0%) |
| part missing | 4/4 (100.0%) | 4/4 (100.0%) | 4/4 (100.0%) | 2/4 (50.0%) | 2/4 (50.0%) |
| all missing | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) |
| unauthorized | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) |
| outside specialists | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) |

Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state compares complete, partial, missing and unauthorized. Departments come from the tools that ran; extra departments do not lower accuracy.
