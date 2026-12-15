# Phase 7B.1: are better schedules possible?

Commit `e16f218c931e72a68871384a05fa069456fed1a2`, uncommitted changes: False. Development scenarios, all synthetic.

**Gate:** on 300 light, moderate and busy scenarios the best schedule found is +0.78 (+0.62 to +0.93) reward above Collaborative. The rule needed a lower end above 0.5, so learning goes ahead.

## Full-size kitchens (600 scenarios, beam search of width 16, approximate)

| Policy | Reward | Completed | Completion % | Mean wait | 90th pct. wait | Longest wait | Unfinished | Waited over 60 min | Limits broken |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FIFO | -3.98 | 10.15 | 66.39 | 20.99 | 42.21 | 48.39 | 5.91 | 1.52 | 0 |
| Feasible first (= oldest feasible order) | -0.61 | 10.99 | 70.22 | 17.38 | 40.43 | 48.75 | 5.07 | 1.19 | 0 |
| Collaborative | -0.43 | 11.04 | 70.40 | 17.19 | 40.71 | 49.49 | 5.01 | 1.22 | 0 |
| Collaborative, protect stock | -1.96 | 10.67 | 68.19 | 18.89 | 43.56 | 51.82 | 5.39 | 1.43 | 0 |
| Shortest first | 0.18 | 11.26 | 71.45 | 16.26 | 43.42 | 57.22 | 4.80 | 1.33 | 0 |
| Least slot time first | -0.11 | 11.22 | 71.29 | 16.43 | 46.12 | 60.98 | 4.84 | 1.48 | 0 |
| Replanning the visible queue | 0.39 | 11.30 | 71.66 | 16.40 | 41.47 | 52.76 | 4.76 | 1.12 | 0 |
| **Best schedule found** (knows the future) | 1.12 | 11.58 | 73.15 | 15.90 | 41.51 | 54.23 | 4.48 | 1.12 | 0 |

Difference from Collaborative, paired, mean and 95% interval:

| Condition | Best found: reward | Shortest first: reward | Replanning (no future): reward | Best found: completed | Best found: mean wait | Best found: over 60 min |
|---|---|---|---|---|---|---|
| light | +0.26 (+0.14 to +0.39) | +0.09 (-0.05 to +0.22) | +0.18 (+0.07 to +0.30) | +0.05 (+0.01 to +0.09) | -0.77 (-1.08 to -0.46) | -0.02 (-0.07 to +0.03) |
| moderate | +0.84 (+0.58 to +1.09) | +0.33 (+0.12 to +0.54) | +0.59 (+0.37 to +0.81) | +0.29 (+0.18 to +0.40) | -0.86 (-1.16 to -0.56) | -0.03 (-0.17 to +0.11) |
| busy | +1.23 (+0.88 to +1.58) | +0.52 (+0.16 to +0.88) | +0.87 (+0.53 to +1.20) | +0.41 (+0.27 to +0.55) | -1.27 (-1.67 to -0.87) | +0.00 (-0.17 to +0.17) |
| overloaded | +3.03 (+2.39 to +3.66) | +1.74 (+1.14 to +2.35) | +1.99 (+1.41 to +2.57) | +1.15 (+0.88 to +1.42) | -1.69 (-2.06 to -1.33) | -0.11 (-0.33 to +0.11) |
| stock_short | +2.25 (+1.68 to +2.83) | +0.42 (-0.03 to +0.87) | +0.35 (-0.07 to +0.77) | +0.76 (+0.58 to +0.94) | -1.84 (-2.42 to -1.26) | -0.22 (-0.34 to -0.10) |
| staff_short | +1.69 (+1.14 to +2.24) | +0.57 (+0.11 to +1.03) | +0.95 (+0.50 to +1.40) | +0.54 (+0.38 to +0.70) | -1.34 (-1.85 to -0.83) | -0.23 (-0.42 to -0.04) |
| all | +1.55 (+1.35 to +1.75) | +0.61 (+0.44 to +0.78) | +0.82 (+0.66 to +0.98) | +0.53 (+0.46 to +0.61) | -1.30 (-1.47 to -1.12) | -0.10 (-0.17 to -0.04) |

## Small kitchens (240 scenarios, up to 20 orders, exhaustive search)

The optimum was proven in 228 of 240. The other 12 reached the limit and are left out below, which leaves out mostly the larger ones. Beam search had already found the optimum in 226 of the 228; it was 0.001 reward short on average and 0.26 at worst.

| Policy | Optimum minus policy, reward | Schedules already optimal |
|---|---|---:|
| FIFO | +0.94 (+0.71 to +1.16) | 116 of 228 |
| Feasible first (= oldest feasible order) | +0.59 (+0.44 to +0.74) | 140 of 228 |
| Collaborative | +0.54 (+0.40 to +0.69) | 141 of 228 |
| Collaborative, protect stock | +0.94 (+0.73 to +1.15) | 114 of 228 |
| Shortest first | +0.28 (+0.18 to +0.37) | 148 of 228 |
| Least slot time first | +0.36 (+0.26 to +0.46) | 140 of 228 |
| Replanning the visible queue | +0.20 (+0.12 to +0.29) | 182 of 228 |

## Does starting stock say anything about orders that have not arrived?

Correlation between starting stock and what later orders use, both in average orders and relative to the kitchen's capacity.

| Generator | All | Between ingredients of one kitchen |
|---|---:|---:|
| Phase 7B | 0.68 | 0.65 |
| Phase 7B.1 | 0.01 | 0.09 |

Limits broken in all 6720 schedules: 0.
