# Phase 7C: scheduling when preparation times are uncertain

Commit `f5e896e38c61fe10eaf15da468f33fc36800c6a5`, uncommitted changes: False. `unseen_7c.json` SHA-256 `dfe64b5d7307e933387fa89134dd645cd7a0af55b39ae49a1d3ad23f85127781`. 800 synthetic scenarios under each of 5 noise settings, 28000 runs in 2 minutes.

**Qualified** (reward above Collaborative at every noise setting): Shortest first, Replanning. **Chosen by the rule:** Replanning.

## Reward minus Collaborative, paired, mean and 95% interval

| Strategy | exact | 10% | 20% | 30% | underestimated |
|---|---|---|---|---|---|
| FIFO | -4.65 (-5.28 to -4.02) | -4.71 (-5.33 to -4.09) | -4.87 (-5.52 to -4.22) | -5.05 (-5.71 to -4.40) | -6.99 (-7.84 to -6.14) |
| Feasible first | -0.19 (-0.26 to -0.11) | -0.20 (-0.28 to -0.12) | -0.18 (-0.25 to -0.10) | -0.21 (-0.28 to -0.13) | -0.29 (-0.40 to -0.19) |
| Shortest first | +0.82 (+0.64 to +0.99) | +0.79 (+0.61 to +0.96) | +0.84 (+0.66 to +1.03) | +1.02 (+0.78 to +1.25) | +1.31 (+1.07 to +1.56) |
| Shortest first with aging | +0.14 (+0.02 to +0.25) | +0.17 (+0.06 to +0.28) | +0.20 (+0.09 to +0.30) | +0.19 (+0.07 to +0.30) | -0.06 (-0.20 to +0.09) |
| Replanning | +1.02 (+0.85 to +1.19) | +0.96 (+0.78 to +1.13) | +0.97 (+0.79 to +1.15) | +1.05 (+0.84 to +1.25) | +1.24 (+1.02 to +1.46) |
| Order-level agent (research) | +1.03 (+0.85 to +1.21) | +1.00 (+0.83 to +1.18) | +1.01 (+0.82 to +1.20) | +0.96 (+0.74 to +1.19) | +1.26 (+1.02 to +1.50) |

## All settings together

| Strategy | Reward | Completed | Completion % | Mean wait | 90th pct. wait | Longest wait | Unfinished | Waited over 60 min | Wait, long orders | Wait, orders on 2+ stations | Limits broken | Fallbacks | ms per decision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FIFO | -4.74 | 12.76 | 65.19 | 23.03 | 45.12 | 51.75 | 6.72 | 2.06 | 23.68 | 24.91 | 0 | 0 | 0.012 |
| Feasible first | 0.30 | 13.90 | 69.80 | 18.30 | 42.53 | 51.59 | 5.58 | 1.47 | 20.13 | 23.92 | 0 | 0 | 0.015 |
| Collaborative | 0.51 | 13.97 | 70.08 | 18.10 | 42.86 | 52.79 | 5.51 | 1.48 | 20.15 | 24.41 | 0 | 0 | 0.051 |
| Shortest first | 1.47 | 14.28 | 71.41 | 16.94 | 46.13 | 62.88 | 5.20 | 1.57 | 24.83 | 25.55 | 0 | 0 | 0.019 |
| Shortest first with aging | 0.64 | 13.98 | 70.10 | 17.74 | 42.85 | 52.75 | 5.50 | 1.46 | 22.23 | 24.63 | 0 | 0 | 0.020 |
| Replanning | 1.56 | 14.25 | 71.30 | 17.12 | 43.77 | 57.75 | 5.23 | 1.34 | 23.46 | 25.03 | 0 | 420 | 0.220 |
| Order-level agent (research) | 1.57 | 14.30 | 71.59 | 17.06 | 45.18 | 60.64 | 5.17 | 1.44 | 23.59 | 25.51 | 0 | 0 | 0.053 |

## Who waits: difference from Collaborative, all settings

| Strategy | Completed | Mean wait | 90th pct. wait | Longest wait | Waited over 60 min | Wait, long orders | Wait, orders on 2+ stations |
|---|---|---|---|---|---|---|---|
| FIFO | -1.21 (-1.28 to -1.14) | +4.93 (+4.74 to +5.13) | +2.26 (+2.05 to +2.46) | -1.04 (-1.27 to -0.82) | +0.58 (+0.51 to +0.64) | +3.53 (+3.29 to +3.76) | +0.50 (+0.34 to +0.66) |
| Feasible first | -0.07 (-0.08 to -0.05) | +0.20 (+0.17 to +0.22) | -0.33 (-0.42 to -0.23) | -1.21 (-1.37 to -1.04) | -0.01 (-0.02 to +0.00) | -0.03 (-0.06 to +0.00) | -0.49 (-0.57 to -0.42) |
| Shortest first | +0.31 (+0.28 to +0.34) | -1.16 (-1.24 to -1.09) | +3.27 (+2.92 to +3.62) | +10.09 (+9.53 to +10.65) | +0.09 (+0.05 to +0.13) | +4.68 (+4.38 to +4.98) | +1.14 (+0.89 to +1.40) |
| Shortest first with aging | +0.01 (-0.01 to +0.03) | -0.36 (-0.41 to -0.31) | -0.01 (-0.16 to +0.15) | -0.04 (-0.26 to +0.18) | -0.02 (-0.04 to -0.00) | +2.07 (+1.89 to +2.26) | +0.22 (+0.06 to +0.38) |
| Replanning | +0.28 (+0.26 to +0.31) | -0.98 (-1.05 to -0.91) | +0.91 (+0.64 to +1.18) | +4.96 (+4.54 to +5.38) | -0.14 (-0.17 to -0.10) | +3.31 (+3.05 to +3.56) | +0.62 (+0.40 to +0.83) |
| Order-level agent (research) | +0.34 (+0.31 to +0.36) | -1.04 (-1.11 to -0.96) | +2.32 (+2.01 to +2.64) | +7.85 (+7.35 to +8.34) | -0.04 (-0.08 to -0.01) | +3.44 (+3.19 to +3.68) | +1.09 (+0.85 to +1.34) |

## Each condition, reward minus Collaborative, all noise settings

| Condition | Shortest first | Shortest first with aging | Replanning | Order-level agent (research) |
|---|---|---|---|---|
| light | +0.14 (+0.08 to +0.19) | +0.04 (-0.01 to +0.09) | +0.16 (+0.11 to +0.21) | +0.12 (+0.07 to +0.17) |
| moderate | +0.20 (+0.07 to +0.34) | -0.08 (-0.20 to +0.04) | +0.31 (+0.20 to +0.43) | +0.21 (+0.07 to +0.34) |
| busy | +0.63 (+0.45 to +0.80) | +0.03 (-0.07 to +0.13) | +0.66 (+0.50 to +0.83) | +0.64 (+0.47 to +0.82) |
| overloaded | +1.79 (+1.46 to +2.12) | +0.05 (-0.13 to +0.24) | +1.93 (+1.64 to +2.23) | +1.78 (+1.46 to +2.10) |
| stock_short | +0.40 (+0.19 to +0.62) | +0.28 (+0.13 to +0.43) | +0.48 (+0.28 to +0.68) | +1.30 (+1.04 to +1.56) |
| staff_short | +1.06 (+0.83 to +1.29) | -0.13 (-0.29 to +0.03) | +1.12 (+0.91 to +1.34) | +1.06 (+0.83 to +1.30) |
| demand_surge | +1.21 (+1.00 to +1.42) | +0.63 (+0.46 to +0.79) | +1.06 (+0.88 to +1.24) | +1.01 (+0.82 to +1.20) |
| long_period | +2.22 (+1.76 to +2.67) | +0.19 (-0.01 to +0.39) | +2.64 (+2.21 to +3.07) | +2.31 (+1.87 to +2.74) |

## Replanning against the simpler rules

| Noise | Replanning minus shortest first | Replanning minus aging | Agent minus replanning |
|---|---|---|---|
| exact | +0.20 (+0.13 to +0.28) | +0.88 (+0.72 to +1.05) | +0.01 (-0.07 to +0.09) |
| 10% | +0.17 (+0.09 to +0.25) | +0.79 (+0.63 to +0.95) | +0.05 (-0.04 to +0.14) |
| 20% | +0.12 (+0.04 to +0.20) | +0.77 (+0.61 to +0.93) | +0.04 (-0.05 to +0.14) |
| 30% | +0.03 (-0.06 to +0.13) | +0.86 (+0.66 to +1.06) | -0.08 (-0.19 to +0.02) |
| underestimated | -0.07 (-0.17 to +0.02) | +1.30 (+1.06 to +1.53) | +0.02 (-0.09 to +0.13) |

Limits broken in all 28000 runs: 0.
