# Phase 9.5 conversation evaluation: phase95_brief

Cases: `evaluations/conversation_95.json` (44 questions, file SHA-256 `e8c1cd2968e1cc9f9d20aa342c7ecddd7eee340d2a58c79afcccda74f523cf92`). Commit `cd66c3e6cbb4317b2fe4fdf5020c28a40ec147b0` with uncommitted changes. Preference sent: brief.

| Measure | Value |
|---|---|
| Questions | 44 |
| Correct | 0.977 |
| Completeness | 0.992 |
| Grounded | 1.0 |
| False complete | 0 |
| Words, mean | 38.3 |
| Words, median | 28.0 |
| Within word target | 1.0 |
| Answer in first 25 words | 0.909 |
| Reading ease (higher is easier) | 67.405 |
| Repeated sentences | 0 |
| Section headings | 1 |
| Replies with technical words | 0 |
| Latency ms, median | 27 |

By class (words mean, within target, correct):

- simple: 15.8 words, within 1.0, correct 1.0
- operational: 42.9 words, within 1.0, correct 1.0
- forecast: 50.2 words, within 1.0, correct 1.0
- multi: 75.0 words, within 1.0, correct 0.75
- followup: 22.0 words, within 1.0, correct 1.0
- missing: 20.2 words, within 1.0, correct 1.0
- unauthorized: 25.8 words, within 1.0, correct 1.0
- detailed: 102.0 words, within 1.0, correct 1.0

Every table unchanged after the run: True.

Not correct:

- c-25: Are we good for tonight? (completion partial, missed ["chef"], unwanted [])
