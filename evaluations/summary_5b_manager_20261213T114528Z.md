# Phase 5B Manager Agent comparison

qwen2.5:3b | 2026-12-13T11:45:28.554815+00:00 | 24 scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `8d492b3e21d71a83f760107705577c9aab28245b` | working tree clean | cases `evaluations/unseen_5b1.json` SHA-256 `b914f832868a38cd0c2ab15a88b7ab1beff7eb68df213a1c1985c6f7de6c4bed`

The first system rotates per case. Warm-up request: 899 ms, not scored.

| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | Departments exact | Latency median / p95 | Failed cases |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| manager | 19/24 (79.2%) | 86.7% | 312/312 (100.0%) | 16/24 (66.7%) | 22/24 (91.7%) | 13/24 (54.2%) | 47 / 1172 ms | a-12, a-18, a-24, a-32, a-42 |
| deterministic | 19/24 (79.2%) | 86.7% | 299/299 (100.0%) | 16/24 (66.7%) | 22/24 (91.7%) | 15/24 (62.5%) | 38 / 60 ms | a-12, a-18, a-24, a-32, a-42 |
| general | 8/24 (33.3%) | 46.0% | 146/154 (94.8%) | 14/24 (58.3%) | 16/24 (66.7%) | 12/24 (50.0%) | 880 / 2802 ms | a-00, a-02, a-04, a-12, a-14, a-16, a-20, a-22, a-28, a-30, a-32, a-34, a-38, a-40, a-42, a-44 |
| adaptive | 8/24 (33.3%) | 46.6% | 148/155 (95.5%) | 14/24 (58.3%) | 14/24 (58.3%) | 11/24 (45.8%) | 955 / 2749 ms | a-00, a-02, a-04, a-12, a-14, a-16, a-20, a-22, a-28, a-30, a-32, a-34, a-38, a-40, a-42, a-44 |

| Accuracy by kind | manager | deterministic | general | adaptive |
|---|---:|---:|---:|---:|
| two areas | 6/6 (100.0%) | 6/6 (100.0%) | 3/6 (50.0%) | 3/6 (50.0%) |
| three or more areas | 4/6 (66.7%) | 4/6 (66.7%) | 1/6 (16.7%) | 1/6 (16.7%) |
| unnamed situation | 4/6 (66.7%) | 4/6 (66.7%) | 2/6 (33.3%) | 2/6 (33.3%) |
| partly unavailable | 5/6 (83.3%) | 5/6 (83.3%) | 2/6 (33.3%) | 2/6 (33.3%) |

Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state compares complete, partial, missing and unauthorized. Departments come from the tools that ran; extra departments do not lower accuracy.
