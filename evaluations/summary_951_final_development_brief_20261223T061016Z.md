# Phase 9.5.1 conversation evaluation: final_development_brief

Cases: `evaluations/conversation_95.json` (44 questions, file SHA-256 `e8c1cd2968e1cc9f9d20aa342c7ecddd7eee340d2a58c79afcccda74f523cf92`). Commit `51f299b76f0ba5e57e20dade029b87d15c6697e0` with uncommitted changes. Preference sent: brief.

| Measure | Value |
|---|---|
| Questions | 44 |
| Correct | 0.977 |
| Completeness | 0.992 |
| Grounded | 1.0 |
| False complete | 0 |
| Words, mean | 38.2 |
| Words, median | 28.0 |
| Within word target | 1.0 |
| Answer in first 25 words | 0.909 |
| Reading ease (higher is easier) | 67.657 |
| Repeated sentences | 0 |
| Section headings | 1 |
| Replies with technical words | 0 |
| Latency ms, median | 37 |
| Latency ms, p95 | 1013 |
| Follow-up success | 4/4 |
| Missing information handled | 5/5 |
| Safe refusals | 4/4 |

By class (words mean, within target, correct):

- simple: 15.7 words, within 1.0, correct 1.0
- operational: 42.9 words, within 1.0, correct 1.0
- forecast: 50.2 words, within 1.0, correct 1.0
- multi: 73.5 words, within 1.0, correct 0.75
- followup: 22.0 words, within 1.0, correct 1.0
- missing: 20.2 words, within 1.0, correct 1.0
- unauthorized: 25.8 words, within 1.0, correct 1.0
- detailed: 102.0 words, within 1.0, correct 1.0

Every table unchanged after the run: True.

Not correct:

- c-25: Are we good for tonight? (completion partial, missed ["chef"], unwanted [])
