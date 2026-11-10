# Day-1 arm: follow the news one more day

Enter at the decision-day close, exit at the next close, return in excess of SPY. Equal-size trades, direction only. Costs: 0.10% round trip (5 bp each way, all 13 are large caps), and 0.20% as a stress case. No 2025 data is read.

## 1. IC by target window

Same signals, scored against three different returns. All events with the signal; the agent and investigator exist for 2024 only. Brackets: 95% bootstrap interval.

All years (quant v4's calibration years 2016-19 are in-sample):

| Signal | Events | Gap (not tradable) | Day 0 | Day 1 |
|---|---|---|---|---|
| Gap direction | 494 | (itself) | +0.024 [-0.06, +0.11] | +0.228 [+0.14, +0.31] |
| Quant v4 | 485 | +0.331 [+0.26, +0.40] | +0.017 [-0.08, +0.11] | +0.160 [+0.07, +0.25] |
| LLM agent (2024) | 47 | +0.434 [+0.17, +0.66] | +0.068 [-0.22, +0.33] | +0.063 [-0.26, +0.35] |
| Investigator (2024) | 47 | +0.375 [+0.12, +0.60] | +0.046 [-0.24, +0.29] | +0.001 [-0.28, +0.28] |

2024 only, the agent's events:

| Signal | Events | Gap (not tradable) | Day 0 | Day 1 |
|---|---|---|---|---|
| Gap direction | 47 | (itself) | -0.079 [-0.37, +0.20] | +0.081 [-0.23, +0.38] |
| Quant v4 | 47 | +0.076 [-0.17, +0.33] | -0.019 [-0.31, +0.29] | +0.330 [+0.07, +0.58] |
| LLM agent (2024) | 47 | +0.434 [+0.17, +0.66] | +0.068 [-0.22, +0.33] | +0.063 [-0.26, +0.35] |
| Investigator (2024) | 46 | +0.364 [+0.09, +0.59] | +0.041 [-0.22, +0.29] | +0.029 [-0.27, +0.30] |

## 2. Day-1 trades by rule

Calibration and test years (gap and quant rules; no agent scores outside 2024):

| Period | Rule | Round-trip cost | Trades | Mean net per trade | t | Hit rate | Sum of net returns |
|---|---|---|---|---|---|---|---|
| calibration 2016-19 | Follow the gap | 0.10% | 200 of 200 | +0.13% | +1.23 | 53% | +26.39% |
| calibration 2016-19 | Follow the gap | 0.20% | 200 of 200 | +0.03% | +0.30 | 48% | +6.39% |
| calibration 2016-19 | Quant v4 alone | 0.10% | 198 of 198 | -0.05% | -0.49 | 48% | -10.60% |
| calibration 2016-19 | Quant v4 alone | 0.20% | 198 of 198 | -0.15% | -1.41 | 44% | -30.40% |
| calibration 2016-19 | Gap, only when quant v4 agrees | 0.10% | 130 of 198 | +0.10% | +0.85 | 52% | +13.37% |
| calibration 2016-19 | Gap, only when quant v4 agrees | 0.20% | 130 of 198 | +0.00% | +0.02 | 48% | +0.37% |
| test years | Follow the gap | 0.10% | 294 of 294 | +0.25% | +2.26 | 55% | +73.38% |
| test years | Follow the gap | 0.20% | 294 of 294 | +0.15% | +1.35 | 53% | +43.98% |
| test years | Quant v4 alone | 0.10% | 287 of 287 | +0.15% | +1.35 | 58% | +44.34% |
| test years | Quant v4 alone | 0.20% | 287 of 287 | +0.05% | +0.48 | 56% | +15.64% |
| test years | Gap, only when quant v4 agrees | 0.10% | 167 of 287 | +0.43% | +2.84 | 63% | +72.23% |
| test years | Gap, only when quant v4 agrees | 0.20% | 167 of 287 | +0.33% | +2.19 | 62% | +55.53% |

2024, the same events for every rule:

| Period | Rule | Round-trip cost | Trades | Mean net per trade | t | Hit rate | Sum of net returns |
|---|---|---|---|---|---|---|---|
| 2024 | Follow the gap | 0.10% | 47 of 47 | -0.05% | -0.16 | 49% | -2.15% |
| 2024 | Follow the gap | 0.20% | 47 of 47 | -0.15% | -0.52 | 47% | -6.85% |
| 2024 | Agent score alone | 0.10% | 47 of 47 | +0.11% | +0.40 | 53% | +5.16% |
| 2024 | Agent score alone | 0.20% | 47 of 47 | +0.01% | +0.04 | 53% | +0.46% |
| 2024 | Gap, only when agent agrees | 0.10% | 31 of 47 | +0.10% | +0.32 | 55% | +3.10% |
| 2024 | Gap, only when agent agrees | 0.20% | 31 of 47 | +0.00% | +0.00 | 55% | +0.00% |
| 2024 | Quant v4 alone | 0.10% | 47 of 47 | +0.41% | +1.51 | 64% | +19.07% |
| 2024 | Quant v4 alone | 0.20% | 47 of 47 | +0.31% | +1.14 | 62% | +14.37% |
| 2024 | Gap, only when quant v4 agrees | 0.10% | 24 of 47 | +0.45% | +1.40 | 62% | +10.76% |
| 2024 | Gap, only when quant v4 agrees | 0.20% | 24 of 47 | +0.35% | +1.09 | 58% | +8.36% |
