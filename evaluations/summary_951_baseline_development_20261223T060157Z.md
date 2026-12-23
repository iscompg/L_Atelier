# Phase 9.5.1 conversation evaluation: baseline_development

Cases: `evaluations/conversation_95.json` (44 questions, file SHA-256 `5cf0272f53a18a1e129aa942eb449209f9194d676e33a169b62233285d22a375`). Commit `f975d2d4471b60a9fcb0ad1d5179880b9ceb7962` with uncommitted changes. No preference sent.

| Measure | Value |
|---|---|
| Questions | 44 |
| Correct | 1.0 |
| Completeness | 1.0 |
| Grounded | 1.0 |
| False complete | 0 |
| Words, mean | 39.0 |
| Words, median | 28.0 |
| Within word target | 1.0 |
| Answer in first 25 words | 0.909 |
| Reading ease (higher is easier) | 67.439 |
| Repeated sentences | 0 |
| Section headings | 1 |
| Replies with technical words | 0 |
| Latency ms, median | 43 |
| Latency ms, p95 | 1225 |
| Follow-up success | 4/4 |
| Missing information handled | 5/5 |
| Safe refusals | 4/4 |

By class (words mean, within target, correct):

- simple: 15.8 words, within 1.0, correct 1.0
- operational: 42.9 words, within 1.0, correct 1.0
- forecast: 50.2 words, within 1.0, correct 1.0
- multi: 83.0 words, within 1.0, correct 1.0
- followup: 22.0 words, within 1.0, correct 1.0
- missing: 20.2 words, within 1.0, correct 1.0
- unauthorized: 25.8 words, within 1.0, correct 1.0
- detailed: 102.0 words, within 1.0, correct 1.0

Every table unchanged after the run: True.

Not correct:

- none
