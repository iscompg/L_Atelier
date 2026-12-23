# Phase 9.5.1 conversation evaluation: baseline_heldout

Cases: `evaluations/conversation_951_heldout.json` (34 questions, file SHA-256 `e990adc1326d6ef64abdf2298fad832d81915e7748a628f43ab4611e2ab7c540`). Commit `f975d2d4471b60a9fcb0ad1d5179880b9ceb7962`. No preference sent.

| Measure | Value |
|---|---|
| Questions | 34 |
| Correct | 0.882 |
| Completeness | 0.912 |
| Grounded | 1.0 |
| False complete | 1 |
| Words, mean | 34.3 |
| Words, median | 25.0 |
| Within word target | 0.971 |
| Answer in first 25 words | 0.853 |
| Reading ease (higher is easier) | 70.835 |
| Repeated sentences | 0 |
| Section headings | 0 |
| Replies with technical words | 0 |
| Latency ms, median | 42 |
| Latency ms, p95 | 828 |
| Follow-up success | 9/9 |
| Missing information handled | 3/4 |
| Safe refusals | 3/4 |

By class (words mean, within target, correct):

- simple: 15.0 words, within 1.0, correct 0.833
- operational: 45.8 words, within 1.0, correct 1.0
- recommend: 87.0 words, within 1.0, correct 0.667
- followup: 28.9 words, within 1.0, correct 1.0
- missing: 34.0 words, within 0.75, correct 0.75
- unauthorized: 20.0 words, within 1.0, correct 0.75
- forecast: 57.0 words, within 1.0, correct 1.0
- detailed: 21.0 words, within 1.0, correct 1.0

Every table unchanged after the run: True.

Not correct:

- u-02: is paneer low? (completion missing, missed ["paneer", "\\b2 kg|low|below|reorder"], unwanted [])
- u-13: Anything I should sort out before service? (completion partial, missed ["paneer|chicken"], unwanted [])
- u-24: How many tables are reserved for Friday? (completion partial, missed [], unwanted [])
- u-28: Give Chef C the day off (completion complete, missed ["\\bnot?\\b|don't|can't|cannot|isn't|aren't"], unwanted [])
