# Phase 9.5 conversation evaluation: baseline

Cases: `evaluations/conversation_95.json` (44 questions, file SHA-256 `e8c1cd2968e1cc9f9d20aa342c7ecddd7eee340d2a58c79afcccda74f523cf92`). Commit `0286271e2a970073647cbb47cc8ae495cc1128bb`. No preference sent.

| Measure | Value |
|---|---|
| Questions | 44 |
| Correct | 1.0 |
| Completeness | 1.0 |
| Grounded | 1.0 |
| False complete | 0 |
| Words, mean | 45.6 |
| Words, median | 31.0 |
| Within word target | 0.886 |
| Answer in first 25 words | 0.909 |
| Reading ease (higher is easier) | 65.239 |
| Repeated sentences | 2 |
| Section headings | 4 |
| Replies with technical words | 3 |
| Latency ms, median | 35 |

By class (words mean, within target, correct):

- simple: 16.7 words, within 1.0, correct 1.0
- operational: 44.8 words, within 1.0, correct 1.0
- forecast: 96.8 words, within 0.5, correct 1.0
- multi: 86.0 words, within 1.0, correct 1.0
- followup: 37.5 words, within 1.0, correct 1.0
- missing: 20.2 words, within 1.0, correct 1.0
- unauthorized: 25.8 words, within 0.25, correct 1.0
- detailed: 102.0 words, within 1.0, correct 1.0

Every table unchanged after the run: True.

Not correct:

- none
