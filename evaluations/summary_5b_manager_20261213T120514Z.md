# Phase 5B Manager Agent comparison

qwen2.5:3b | 2026-12-13T12:05:14.120764+00:00 | 24 scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `1317c5d3091913649630eca48cd41daa99c75ce1` | working tree clean | cases `evaluations/unseen_5b1.json` SHA-256 `b914f832868a38cd0c2ab15a88b7ab1beff7eb68df213a1c1985c6f7de6c4bed`

The first system rotates per case. Warm-up request: 1082 ms, not scored.

| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | Departments exact | Latency median / p95 | Failed cases |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| manager | 24/24 (100.0%) | 100.0% | 360/360 (100.0%) | 21/24 (87.5%) | 24/24 (100.0%) | 14/24 (58.3%) | 44 / 1176 ms | None |
| deterministic | 23/24 (95.8%) | 96.0% | 324/324 (100.0%) | 21/24 (87.5%) | 24/24 (100.0%) | 16/24 (66.7%) | 42 / 60 ms | a-18 |
| model_assisted | 14/24 (58.3%) | 76.7% | 281/290 (96.9%) | 17/24 (70.8%) | 24/24 (100.0%) | 14/24 (58.3%) | 1418 / 3546 ms | a-02, a-12, a-16, a-22, a-24, a-28, a-32, a-34, a-40, a-46 |
| general | 8/24 (33.3%) | 51.6% | 160/169 (94.7%) | 15/24 (62.5%) | 17/24 (70.8%) | 12/24 (50.0%) | 992 / 2820 ms | a-00, a-02, a-04, a-10, a-12, a-14, a-16, a-20, a-22, a-28, a-30, a-34, a-38, a-40, a-42, a-44 |
| adaptive | 9/24 (37.5%) | 51.1% | 155/164 (94.5%) | 15/24 (62.5%) | 15/24 (62.5%) | 12/24 (50.0%) | 980 / 2665 ms | a-00, a-02, a-04, a-12, a-14, a-16, a-20, a-22, a-28, a-30, a-34, a-38, a-40, a-42, a-44 |

| Accuracy by kind | manager | deterministic | model_assisted | general | adaptive |
|---|---:|---:|---:|---:|---:|
| two areas | 6/6 (100.0%) | 6/6 (100.0%) | 5/6 (83.3%) | 2/6 (33.3%) | 3/6 (50.0%) |
| three or more areas | 6/6 (100.0%) | 5/6 (83.3%) | 3/6 (50.0%) | 1/6 (16.7%) | 1/6 (16.7%) |
| unnamed situation | 6/6 (100.0%) | 6/6 (100.0%) | 2/6 (33.3%) | 3/6 (50.0%) | 3/6 (50.0%) |
| partly unavailable | 6/6 (100.0%) | 6/6 (100.0%) | 4/6 (66.7%) | 2/6 (33.3%) | 2/6 (33.3%) |

Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state compares complete, partial, missing and unauthorized. Departments come from the tools that ran; extra departments do not lower accuracy.
