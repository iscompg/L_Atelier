# Phase 5B Manager Agent comparison

qwen2.5:3b | 2026-12-13T20:14:54.141003+00:00 | 24 scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `16351f92f7ecdff5508573a1e2cd00f4f8585816` | working tree clean | cases `evaluations/unseen_5b.json` SHA-256 `f8110e019ac7801881be48be1e9701fcb3aa67780de6c5f88660782ce70687d0`

The first system rotates per case. Warm-up request: 1828 ms, not scored.

| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | Departments exact | Latency median / p95 | Failed cases |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| manager | 24/24 (100.0%) | 100.0% | 243/243 (100.0%) | 23/24 (95.8%) | 24/24 (100.0%) | 23/24 (95.8%) | 53 / 234 ms | None |
| deterministic | 24/24 (100.0%) | 100.0% | 243/243 (100.0%) | 23/24 (95.8%) | 24/24 (100.0%) | 23/24 (95.8%) | 51 / 220 ms | None |
| model_assisted | 24/24 (100.0%) | 100.0% | 223/223 (100.0%) | 23/24 (95.8%) | 24/24 (100.0%) | 23/24 (95.8%) | 2092 / 5163 ms | None |
| general | 10/24 (41.7%) | 52.9% | 135/137 (98.5%) | 21/24 (87.5%) | 11/24 (45.8%) | 11/24 (45.8%) | 1082 / 3402 ms | m-02, m-04, m-05, m-06, m-08, m-09, m-10, m-11, m-12, m-13, m-14, m-15, m-19, m-20 |
| adaptive | 11/24 (45.8%) | 57.7% | 145/147 (98.6%) | 22/24 (91.7%) | 12/24 (50.0%) | 12/24 (50.0%) | 995 / 3223 ms | m-02, m-04, m-05, m-08, m-09, m-10, m-11, m-12, m-13, m-14, m-15, m-19, m-20 |

| Accuracy by kind | manager | deterministic | model_assisted | general | adaptive |
|---|---:|---:|---:|---:|---:|
| two departments | 6/6 (100.0%) | 6/6 (100.0%) | 6/6 (100.0%) | 2/6 (33.3%) | 3/6 (50.0%) |
| three or more | 4/4 (100.0%) | 4/4 (100.0%) | 4/4 (100.0%) | 1/4 (25.0%) | 1/4 (25.0%) |
| implicit | 4/4 (100.0%) | 4/4 (100.0%) | 4/4 (100.0%) | 0/4 (0.0%) | 0/4 (0.0%) |
| entity | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 1/2 (50.0%) | 1/2 (50.0%) |
| part missing | 4/4 (100.0%) | 4/4 (100.0%) | 4/4 (100.0%) | 2/4 (50.0%) | 2/4 (50.0%) |
| all missing | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) |
| unauthorized | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) |
| outside specialists | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) |

Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state compares complete, partial, missing and unauthorized. Departments come from the tools that ran; extra departments do not lower accuracy.
