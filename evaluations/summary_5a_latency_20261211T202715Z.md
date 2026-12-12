# Phase 5A latency diagnosis

qwen2.5:3b | 2026-12-11T20:27:15.913246+00:00 | 12 inventory/kitchen cases x 2 repeats x 2 systems
Commit `cf177fe21b041c73b69960ab938c263d840965be` | working tree dirty | cases SHA-256 `63a2c5819927e38c131a825eb47eda6c7d17de76b92881ebf72f37dca37134c1`

Order alternates per case and repeat. Model time wraps every Ollama HTTP request; SQL time wraps every statement on the evaluation engine.

| System | Total median / p95 | Model median | Model calls | Prompt chars median | SQL median | SQL statements median | Other median |
|---|---:|---:|---:|---:|---:|---:|---:|
| specialist | 1150 / 2506 | 1092 | 22 | 1590 | 17 | 16 | 38 |
| general | 1017 / 1857 | 942 | 18 | 4326 | 16 | 16 | 46 |

| System | Prompt tokens evaluated median | Prompt eval median | Output tokens median | Output median | Load median |
|---|---:|---:|---:|---:|---:|
| specialist | 340 | 34 | 32 | 474 | 15 |
| general | 821 | 33 | 19 | 302 | 15 |

Specialist node medians (ms): plan 1100, run_tools 10, analyse 6, verify 4

| Position | System | Total median | Model median |
|---|---|---:|---:|
| first | specialist | 1150 | 1092 |
| first | general | 998 | 930 |
| second | specialist | 1156 | 1094 |
| second | general | 1017 | 942 |

First request of the run: specialist inv-01, 9860 ms total, 9441 ms model.

Slowest five:
- #1 specialist inv-01: 9860 ms (model 9441, SQL 78 over 16 statements)
- #16 specialist kit-02: 2506 ms (model 2434, SQL 30 over 18 statements)
- #45 general kit-05: 2152 ms (model 2023, SQL 71 over 21 statements)
- #13 specialist kit-01: 2143 ms (model 2048, SQL 58 over 18 statements)
- #39 specialist kit-02: 2109 ms (model 2041, SQL 28 over 18 statements)
