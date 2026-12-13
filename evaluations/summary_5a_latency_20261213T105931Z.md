# Phase 5A latency diagnosis

qwen2.5:3b | 2026-12-13T10:59:31.025654+00:00 | 12 inventory/kitchen cases x 3 repeats x 2 systems
Commit `9f531df98f7842bda85d00b0a289bdf4ee80fecc` | working tree clean | cases SHA-256 `63a2c5819927e38c131a825eb47eda6c7d17de76b92881ebf72f37dca37134c1`

Order alternates per case and repeat. Model time wraps every Ollama HTTP request; SQL time wraps every statement on the evaluation engine.
Warm-up before timing: POST /agents/staff took 1168 ms (HTTP 200), not measured.

| System | Total median / p95 | Model median | Model calls | Prompt chars median | SQL median | SQL statements median | Other median |
|---|---:|---:|---:|---:|---:|---:|---:|
| specialist | 768 / 1466 | 747 | 24 | 1584 | 5 | 16 | 11 |
| general | 627 / 2304 | 607 | 27 | 4326 | 5 | 16 | 13 |

| System | Prompt tokens evaluated median | Prompt eval median | Output tokens median | Output median | Load median |
|---|---:|---:|---:|---:|---:|
| specialist | 340 | 23 | 30 | 630 | 10 |
| general | 821 | 23 | 19 | 397 | 12 |

Specialist node medians (ms): plan 749, run_tools 3, analyse 2, verify 1

| Position | System | Total median | Model median |
|---|---|---:|---:|
| first | specialist | 688 | 663 |
| first | general | 630 | 610 |
| second | specialist | 810 | 792 |
| second | general | 618 | 599 |

First request of the run: specialist inv-01, 733 ms total, 712 ms model.

Slowest five:
- #70 general kit-05: 2480 ms (model 2450, SQL 9 over 12 statements)
- #22 general kit-05: 2304 ms (model 2289, SQL 4 over 12 statements)
- #45 general kit-05: 1808 ms (model 1792, SQL 4 over 12 statements)
- #27 specialist inv-02: 1493 ms (model 1478, SQL 4 over 17 statements)
- #4 specialist inv-02: 1466 ms (model 1450, SQL 5 over 17 statements)
