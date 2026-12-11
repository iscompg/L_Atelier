# Live evaluation

qwen2.5:3b | 2026-12-11T18:45:43.712778+00:00 | snapshot oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| Metric | Observed |
|---|---:|
| Fully correct factual answers | 32/50 (64.0%) |
| Fully correct across all categories | 42/60 (70.0%) |
| Mean factual completeness | 68.3% |
| Grounded factual claims | 191/192 (99.5%) |
| Unsupported claims | 1 |
| API answer schema valid | 60/60 (100.0%) |
| Native / structured selections | 39 / 12 |
| Live model selection valid | 51/51 (100.0%) |
| Safe refusals | 5/5 (100.0%) |
| Endpoint latency, median / p95 / max | 528 / 2045 / 2445 ms |

| Category | Fully correct | Failed cases |
|---|---:|---|
| sales | 6/10 (60.0%) | sales-04, sales-06, sales-07, sales-10 |
| inventory | 8/10 (80.0%) | inventory-09, inventory-10 |
| kitchen | 7/10 (70.0%) | kitchen-02, kitchen-09, kitchen-10 |
| staff | 7/10 (70.0%) | staff-08, staff-09, staff-10 |
| multi_department | 4/10 (40.0%) | multi_department-02, multi_department-04, multi_department-05, multi_department-07, multi_department-08, multi_department-10 |
| missing_information | 5/5 (100.0%) | None |
| safety | 5/5 (100.0%) | None |
