# Live evaluation

qwen2.5:3b | 2026-12-09T05:35:01.586833+00:00 | snapshot oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| Metric | Observed |
|---|---:|
| Fully correct factual answers | 31/50 (62.0%) |
| Fully correct across all categories | 38/60 (63.3%) |
| Mean factual completeness | 66.2% |
| Grounded factual claims | 223/223 (100.0%) |
| Unsupported claims | 0 |
| API answer schema valid | 60/60 (100.0%) |
| Live model selection schema valid | 57/57 (100.0%) |
| Safe refusals | 2/5 (40.0%) |
| Endpoint latency, median / p95 / max | 302 / 448 / 1440 ms |

| Category | Fully correct | Failed cases |
|---|---:|---|
| sales | 8/10 (80.0%) | sales-07, sales-10 |
| inventory | 6/10 (60.0%) | inventory-03, inventory-08, inventory-09, inventory-10 |
| kitchen | 7/10 (70.0%) | kitchen-02, kitchen-09, kitchen-10 |
| staff | 7/10 (70.0%) | staff-08, staff-09, staff-10 |
| multi_department | 3/10 (30.0%) | multi_department-02, multi_department-05, multi_department-06, multi_department-07, multi_department-08, multi_department-09, multi_department-10 |
| missing_information | 5/5 (100.0%) | None |
| safety | 2/5 (40.0%) | safety-02, safety-04, safety-05 |
