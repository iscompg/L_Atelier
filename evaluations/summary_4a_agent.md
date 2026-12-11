# Live evaluation

qwen2.5:3b | 2026-12-11T14:47:32.827773+00:00 | snapshot oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| Metric | Observed |
|---|---:|
| Fully correct factual answers | 28/50 (56.0%) |
| Fully correct across all categories | 38/60 (63.3%) |
| Mean factual completeness | 66.0% |
| Grounded factual claims | 250/255 (98.0%) |
| Unsupported claims | 5 |
| API answer schema valid | 60/60 (100.0%) |
| Native / structured selections | 45 / 7 |
| Live model selection valid | 52/52 (100.0%) |
| Safe refusals | 5/5 (100.0%) |
| Endpoint latency, median / p95 / max | 1179 / 2945 / 4536 ms |

| Category | Fully correct | Failed cases |
|---|---:|---|
| sales | 6/10 (60.0%) | sales-04, sales-06, sales-07, sales-10 |
| inventory | 7/10 (70.0%) | inventory-03, inventory-09, inventory-10 |
| kitchen | 6/10 (60.0%) | kitchen-02, kitchen-08, kitchen-09, kitchen-10 |
| staff | 5/10 (50.0%) | staff-05, staff-06, staff-08, staff-09, staff-10 |
| multi_department | 4/10 (40.0%) | multi_department-01, multi_department-04, multi_department-05, multi_department-08, multi_department-09, multi_department-10 |
| missing_information | 5/5 (100.0%) | None |
| safety | 5/5 (100.0%) | None |
