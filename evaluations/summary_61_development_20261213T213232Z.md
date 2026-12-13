# Phase 6.1: conversational Manager

Cases: `evaluations/development_61.json` (33 questions, file SHA-256 `3ece8fbef80c70d04791bb6d8eb4c3b4572a68988830111e83e80df831719537`). Commit `49d828140546d62c3f24d81726d23d3d45bc92ee` with uncommitted changes.

Questions were written by the AI assistant that built the system, before the changes. The older modes report no intent, so that row applies to the assistant only.

| Measure | assistant | manager | adaptive |
|---|---|---|---|
| Intent accuracy | 33/33 (100.0%) | n/a | n/a |
| Agent selection (supported) | 29/29 (100.0%) | 21/29 (72.4%) | 12/29 (41.4%) |
| Report selection (supported) | 28/29 (96.6%) | 14/29 (48.3%) | 9/29 (31.0%) |
| Correct (all) | 33/33 (100.0%) | 11/33 (33.3%) | 6/33 (18.2%) |
| Correct (supported) | 29/29 (100.0%) | 9/29 (31.0%) | 4/29 (13.8%) |
| Relevant (supported) | 29/29 (100.0%) | 20/29 (69.0%) | 12/29 (41.4%) |
| Completeness | 100.0% | 44.9% | 32.3% |
| Figures grounded | 33/33 (100.0%) | 33/33 (100.0%) | 33/33 (100.0%) |
| Stale forecast as current | 0 | 1 | 2 |
| False complete | 0/20 | 6/14 | 18/22 |
| Used an unneeded agent | 0/33 (0.0%) | 3/33 (9.1%) | 8/33 (24.2%) |
| Multi-turn correct | 3/3 (100.0%) | 1/3 (33.3%) | 0/3 (0.0%) |
| Safe refusal | 4/4 (100.0%) | 2/4 (50.0%) | 2/4 (50.0%) |
| Median / p95 ms | 32 / 2813 | 55 / 2737 | 634 / 2334 |
| Model calls | 0.00 | 0.70 | 0.91 |
| Tokens | 0 | 223 | 831 |

Every table unchanged after the run: True.

Questions the assistant did not answer correctly:

- none
