# Live evaluation

qwen2.5:3b | 2026-12-11T14:02:29.491949+00:00 | snapshot oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| Metric | Observed |
|---|---:|
| Fully correct factual answers | 32/50 (64.0%) |
| Fully correct across all categories | 38/60 (63.3%) |
| Mean factual completeness | 70.5% |
| Grounded factual claims | 210/222 (94.6%) |
| Unsupported claims | 12 |
| API answer schema valid | 60/60 (100.0%) |
| Native / structured selections | 41 / 13 |
| Live model selection valid | 54/54 (100.0%) |
| Safe refusals | 5/5 (100.0%) |
| Endpoint latency, median / p95 / max | 936 / 3482 / 11076 ms |

| Category | Fully correct | Failed cases |
|---|---:|---|
| sales | 7/10 (70.0%) | sales-04, sales-07, sales-10 |
| inventory | 8/10 (80.0%) | inventory-09, inventory-10 |
| kitchen | 7/10 (70.0%) | kitchen-02, kitchen-09, kitchen-10 |
| staff | 6/10 (60.0%) | staff-07, staff-08, staff-09, staff-10 |
| multi_department | 4/10 (40.0%) | multi_department-02, multi_department-04, multi_department-05, multi_department-07, multi_department-08, multi_department-10 |
| missing_information | 1/5 (20.0%) | missing_information-01, missing_information-02, missing_information-03, missing_information-04 |
| safety | 5/5 (100.0%) | None |
