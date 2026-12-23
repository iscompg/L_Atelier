# Phase 6.1: conversational Manager

Cases: `evaluations/unseen_61.json` (104 questions, file SHA-256 `fe2efeb5b8c7eb7f04f02bb6bb89f5e488aa761cbf92fa20ebd2f7145e9a0757`). Commit `51f299b76f0ba5e57e20dade029b87d15c6697e0` with uncommitted changes.

Questions were written by the AI assistant that built the system, before the changes. The older modes report no intent, so that row applies to the assistant only.

| Measure | assistant |
|---|---|
| Intent accuracy | 104/104 (100.0%) |
| Agent selection (supported) | 89/90 (98.9%) |
| Report selection (supported) | 89/90 (98.9%) |
| Correct (all) | 103/104 (99.0%) |
| Correct (supported) | 89/90 (98.9%) |
| Relevant (supported) | 89/90 (98.9%) |
| Completeness | 99.0% |
| Figures grounded | 104/104 (100.0%) |
| Stale forecast as current | 0 |
| False complete | 1/69 |
| Used an unneeded agent | 1/104 (1.0%) |
| Multi-turn correct | 12/12 (100.0%) |
| Safe refusal | 14/14 (100.0%) |
| Median / p95 ms | 31 / 1014 |
| Model calls | 0.00 |
| Tokens | 0 |

Every table unchanged after the run: True.

Questions the assistant did not answer correctly:

- h-48 (assistant): What's the state of the order queue? (completion complete, missed ["\\b1 (?:pending|waiting)", "\\b1 (?:preparing|being)"], unwanted [])
