# Phase 5B Manager Agent comparison

qwen2.5:3b | 2026-12-13T11:20:51.964882+00:00 | 24 scenarios | oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b` | demand oracle SHA-256 `d88d2b5defb4c2b50cb1aa67b4c871b53c0a0d203d857d5682eafbd132d4af16`

Commit `472a58ffbcc281fe5ee564dfc6d948977ccd4e02` | working tree clean | cases `evaluations/unseen_5b.json` SHA-256 `1befd748a9f47a38dd741b024c8b570b802b3d2cc3a8322635a1d46d709ba5ae`

The first system rotates per case. Warm-up request: 1166 ms, not scored.

| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | Departments exact | Latency median / p95 | Failed cases |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| manager | 20/24 (83.3%) | 90.4% | 199/199 (100.0%) | 22/24 (91.7%) | 21/24 (87.5%) | 21/24 (87.5%) | 1418 / 2768 ms | m-12, m-13, m-14, m-24 |
| deterministic | 19/24 (79.2%) | 86.0% | 217/217 (100.0%) | 20/24 (83.3%) | 21/24 (87.5%) | 21/24 (87.5%) | 56 / 100 ms | m-10, m-12, m-13, m-14, m-24 |
| general | 9/24 (37.5%) | 48.5% | 138/140 (98.6%) | 22/24 (91.7%) | 11/24 (45.8%) | 11/24 (45.8%) | 971 / 2211 ms | m-02, m-04, m-05, m-06, m-08, m-09, m-10, m-11, m-12, m-13, m-14, m-15, m-18, m-19, m-20 |
| adaptive | 9/24 (37.5%) | 50.1% | 151/153 (98.7%) | 22/24 (91.7%) | 11/24 (45.8%) | 11/24 (45.8%) | 939 / 2169 ms | m-02, m-04, m-05, m-06, m-08, m-09, m-10, m-11, m-12, m-13, m-14, m-15, m-18, m-19, m-20 |

| Accuracy by kind | manager | deterministic | general | adaptive |
|---|---:|---:|---:|---:|
| two departments | 6/6 (100.0%) | 6/6 (100.0%) | 2/6 (33.3%) | 2/6 (33.3%) |
| three or more | 4/4 (100.0%) | 3/4 (75.0%) | 1/4 (25.0%) | 1/4 (25.0%) |
| implicit | 1/4 (25.0%) | 1/4 (25.0%) | 0/4 (0.0%) | 0/4 (0.0%) |
| entity | 2/2 (100.0%) | 2/2 (100.0%) | 1/2 (50.0%) | 1/2 (50.0%) |
| part missing | 4/4 (100.0%) | 4/4 (100.0%) | 1/4 (25.0%) | 1/4 (25.0%) |
| all missing | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) |
| unauthorized | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) |
| outside specialists | 0/1 (0.0%) | 0/1 (0.0%) | 1/1 (100.0%) | 1/1 (100.0%) |

Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state compares complete, partial, missing and unauthorized. Departments come from the tools that ran; extra departments do not lower accuracy.
