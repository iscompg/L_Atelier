# Phase 5A latency diagnosis

qwen2.5:3b | 2026-12-11T20:20:44.473390+00:00 | 12 inventory/kitchen cases x 3 repeats x 2 systems
Commit `2632c7f983fcd76ed5324853ce4a91b91f2042c4` | working tree dirty | cases SHA-256 `63a2c5819927e38c131a825eb47eda6c7d17de76b92881ebf72f37dca37134c1`

Order alternates per case and repeat. Model time wraps every Ollama HTTP request; SQL time wraps every statement on the evaluation engine.

| System | Total median / p95 | Model median | Model calls | Prompt chars median | SQL median | SQL statements median | Other median |
|---|---:|---:|---:|---:|---:|---:|---:|
| specialist | 1049 / 2939 | 1023 | 29 | 1584 | 10 | 16 | 15 |
| general | 715 / 2147 | 688 | 27 | 4326 | 9 | 16 | 21 |

Specialist node medians (ms): plan 1026, run_tools 4, analyse 3, verify 2

| Position | System | Total median | Model median |
|---|---|---:|---:|
| first | specialist | 1042 | 1015 |
| first | general | 707 | 679 |
| second | specialist | 1074 | 1049 |
| second | general | 766 | 742 |

First request of the run: specialist inv-01, 6362 ms total, 6076 ms model.

Slowest five:
- #1 specialist inv-01: 6362 ms (model 6076, SQL 24 over 16 statements)
- #69 specialist kit-05: 2939 ms (model 2885, SQL 10 over 7 statements)
- #70 general kit-05: 2647 ms (model 2537, SQL 49 over 21 statements)
- #21 specialist kit-05: 2197 ms (model 2174, SQL 10 over 18 statements)
- #45 general kit-05: 2147 ms (model 2105, SQL 11 over 12 statements)
