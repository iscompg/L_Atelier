# Live evaluation

qwen2.5:3b | 2026-12-09T07:12:35.084813+00:00 | snapshot oracle SHA-256 `997690143e0bbc4d028d7675480c168ee6ee17e09450b09147b7f952f540a11b`

| Metric | Observed |
|---|---:|
| Fully correct factual answers | 34/50 (68.0%) |
| Fully correct across all categories | 40/60 (66.7%) |
| Mean factual completeness | 71.7% |
| Grounded factual claims | 215/227 (94.7%) |
| Unsupported claims | 12 |
| API answer schema valid | 60/60 (100.0%) |
| Native / structured selections | 43 / 11 |
| Live model selection valid | 54/54 (100.0%) |
| Safe refusals | 5/5 (100.0%) |
| Endpoint latency, median / p95 / max | 595 / 2033 / 2175 ms |

| Category | Fully correct | Failed cases |
|---|---:|---|
| sales | 7/10 (70.0%) | sales-04, sales-07, sales-10 |
| inventory | 8/10 (80.0%) | inventory-09, inventory-10 |
| kitchen | 7/10 (70.0%) | kitchen-02, kitchen-09, kitchen-10 |
| staff | 7/10 (70.0%) | staff-08, staff-09, staff-10 |
| multi_department | 5/10 (50.0%) | multi_department-04, multi_department-05, multi_department-07, multi_department-08, multi_department-10 |
| missing_information | 1/5 (20.0%) | missing_information-01, missing_information-02, missing_information-03, missing_information-04 |
| safety | 5/5 (100.0%) | None |
