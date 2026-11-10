# How stocks move after earnings (13 names, 2015-2024)

Events: 494 (holdout year excluded). Window values left null, mostly windows reaching into 2025 or past the data: 15. Daily bars only: the gap is close before the release to the decision-day open; nothing intraday.

Returns are excess over SPY unless stated. t = mean / standard error: |t| above about 2 is unlikely to be chance. IC brackets are 95% bootstrap intervals; * = excludes 0.

## 1. How volatile is each window?

Normal daily volatility (median EWMA before each event, de-annualized): 1.39%.

| Window | Events | Std of excess return | Per trading day | x normal day |
|---|---|---|---|---|
| Gap (close -> open) | 494 | 4.06% | 4.06% | 2.9x |
| Day 0 (open -> close) | 494 | 2.40% | 2.40% | 1.7x |
| Day 1 | 494 | 1.78% | 1.78% | 1.3x |
| Days 2-5 | 494 | 2.79% | 1.39% | 1.0x |
| Days 6-20 | 491 | 5.23% | 1.35% | 1.0x |
| Days 21-60 | 482 | 9.70% | 1.53% | 1.1x |

## 2. How much of the move is the market (macro)?

Variance explained = 1 - var(stock minus beta x SPY) / var(stock). Beta from the 250 trading days before each event.

| Window | Corr(stock, SPY) | Variance explained by market (beta) | Mean raw | Mean minus SPY | Mean minus beta x SPY |
|---|---|---|---|---|---|
| Gap (close -> open) | +0.293 | 8% | +0.33% | +0.33% | +0.33% |
| Day 0 (open -> close) | +0.447 | 23% | -0.16% | -0.15% | -0.15% |
| Day 1 | +0.590 | 34% | +0.13% | +0.08% | +0.06% |
| Days 2-5 | +0.598 | 40% | +0.26% | -0.08% | -0.12% |
| Days 6-20 | +0.596 | 40% | +1.33% | +0.40% | +0.28% |
| Days 21-60 | +0.611 | 41% | +2.12% | +0.59% | +0.34% |

## 3. What happens after the news? Average excess return by window

| Gap direction | Events | Gap (close -> open) | Day 0 (open -> close) | Day 1 | Days 2-5 | Days 6-20 | Days 21-60 |
|---|---|---|---|---|---|---|---|
| gap down | 219 | -3.09% (t=-17.3) | -0.09% (t=-0.5) | -0.25% (t=-1.9) | -0.09% (t=-0.4) | +0.33% (t=+0.9) | +0.86% (t=+1.6) |
| gap up | 275 | +3.05% (t=+18.7) | -0.20% (t=-1.4) | +0.35% (t=+3.5) | -0.08% (t=-0.5) | +0.45% (t=+1.4) | +0.37% (t=+0.6) |

| Beat/miss case | Events | Gap (close -> open) | Day 0 (open -> close) | Day 1 | Days 2-5 | Days 6-20 | Days 21-60 |
|---|---|---|---|---|---|---|---|
| EPS beat, revenue miss | 49 | -1.24% (t=-1.9) | -0.18% (t=-0.5) | -0.29% (t=-1.0) | -0.40% (t=-0.7) | +2.26% (t=+1.9) | +0.91% (t=+0.6) |
| EPS miss, revenue beat | 20 | +0.41% (t=+0.5) | -0.46% (t=-0.6) | -0.52% (t=-1.2) | +1.51% (t=+2.2) | -1.92% (t=-1.4) | -2.28% (t=-0.7) |
| double beat | 366 | +0.87% (t=+4.2) | -0.08% (t=-0.7) | +0.25% (t=+2.9) | -0.08% (t=-0.6) | +0.26% (t=+1.1) | +0.87% (t=+1.8) |
| double miss | 59 | -1.78% (t=-4.0) | -0.42% (t=-0.9) | -0.42% (t=-1.6) | -0.40% (t=-0.9) | +0.52% (t=+0.7) | -0.46% (t=-0.3) |

| Gap size | Events | Gap (close -> open) | Day 0 (open -> close) | Day 1 | Days 2-5 | Days 6-20 | Days 21-60 |
|---|---|---|---|---|---|---|---|
| big gap (top 20%) | 100 | +0.89% (t=+1.2) | -0.37% (t=-1.4) | +0.07% (t=+0.4) | -0.01% (t=-0.0) | +0.27% (t=+0.5) | -0.22% (t=-0.2) |
| normal gap | 394 | +0.18% (t=+1.5) | -0.09% (t=-0.8) | +0.08% (t=+1.0) | -0.10% (t=-0.7) | +0.43% (t=+1.6) | +0.79% (t=+1.6) |

## 4. Does the gap continue or reverse?

IC of the gap with each later window. Positive = continuation (momentum), negative = reversal.

| Signal | Years | Day 0 (open -> close) | Day 1 | Days 2-5 | Days 6-20 | Days 21-60 |
|---|---|---|---|---|---|---|
| Gap | calibration 2016-19 (n~200) | -0.071 [-0.21, +0.08] | +0.226 [+0.09, +0.35] * | +0.033 [-0.11, +0.17] | +0.183 [+0.04, +0.33] * | -0.061 [-0.21, +0.08] |
| Gap | test years (n~294) | +0.075 [-0.04, +0.19] | +0.220 [+0.11, +0.33] * | -0.012 [-0.13, +0.10] | -0.031 [-0.14, +0.08] | +0.015 [-0.11, +0.13] |

## 5. Which window do our signals predict?

Everything after the gap is tradable from the decision-time open.

| Signal | Years | Day 0 (open -> close) | Day 1 | Days 2-5 | Days 6-20 | Days 21-60 |
|---|---|---|---|---|---|---|
| Gap itself (known at the open) | calibration 2016-19 (n~200) | -0.071 [-0.21, +0.08] | +0.226 [+0.09, +0.35] * | +0.033 [-0.11, +0.17] | +0.183 [+0.04, +0.33] * | -0.061 [-0.21, +0.08] |
| Gap itself (known at the open) | test years (n~294) | +0.075 [-0.04, +0.19] | +0.220 [+0.11, +0.33] * | -0.012 [-0.13, +0.10] | -0.031 [-0.14, +0.08] | +0.015 [-0.11, +0.13] |
| EPS surprise (SUE) | calibration 2016-19 (n~200) | -0.068 [-0.21, +0.08] | +0.043 [-0.10, +0.18] | +0.049 [-0.10, +0.19] | +0.113 [-0.03, +0.25] | -0.034 [-0.18, +0.10] |
| EPS surprise (SUE) | test years (n~294) | +0.034 [-0.08, +0.15] | +0.096 [-0.01, +0.21] | -0.022 [-0.14, +0.09] | -0.034 [-0.15, +0.08] | +0.054 [-0.07, +0.17] |
| Revenue surprise | calibration 2016-19 (n~198) | -0.032 [-0.17, +0.11] | +0.083 [-0.07, +0.23] | -0.044 [-0.17, +0.09] | +0.108 [-0.04, +0.25] | +0.027 [-0.11, +0.17] |
| Revenue surprise | test years (n~287) | -0.016 [-0.13, +0.10] | +0.165 [+0.05, +0.29] * | +0.039 [-0.08, +0.15] | -0.104 [-0.22, +0.02] | +0.020 [-0.10, +0.14] |
| Quant v4 | calibration 2016-19 (n~198) | -0.008 [-0.15, +0.14] | +0.057 [-0.09, +0.20] | -0.029 [-0.17, +0.11] | +0.098 [-0.04, +0.24] | -0.013 [-0.15, +0.12] |
| Quant v4 | test years (n~287) | +0.032 [-0.09, +0.16] | +0.216 [+0.11, +0.33] * | -0.001 [-0.12, +0.11] | -0.097 [-0.21, +0.02] | +0.031 [-0.09, +0.15] |

| Signal | Years | Day 0 (open -> close) | Day 1 | Days 2-5 | Days 6-20 | Days 21-60 |
|---|---|---|---|---|---|---|
| LLM agent (unmasked) | 2024 (n~47) | +0.068 [-0.22, +0.33] | +0.063 [-0.26, +0.35] | +0.155 [-0.11, +0.43] | +0.363 [+0.11, +0.59] * | +0.071 [-0.27, +0.39] |

## 6. A simple rule: trade in the direction of the gap

Long if the stock gapped up vs SPY, short if down, entered at the decision-day open (day 0) or at the close of the previous window. No costs.

| Years | Window | Trades | Mean return per trade | t | Hit rate |
|---|---|---|---|---|---|
| calibration 2016-19 | Day 0 (open -> close) | 200 | -0.09% | -0.679 | 45.00% |
| calibration 2016-19 | Day 1 | 200 | +0.23% | +2.165 | 54.00% |
| calibration 2016-19 | Days 2-5 | 200 | +0.08% | +0.495 | 51.50% |
| calibration 2016-19 | Days 6-20 | 200 | +0.57% | +2.119 | 59.00% |
| calibration 2016-19 | Days 21-60 | 200 | -0.70% | -1.234 | 48.00% |
| test years | Day 0 (open -> close) | 294 | -0.06% | -0.368 | 50.34% |
| test years | Day 1 | 294 | +0.35% | +3.159 | 57.82% |
| test years | Days 2-5 | 294 | -0.06% | -0.339 | 48.98% |
| test years | Days 6-20 | 291 | -0.21% | -0.581 | 46.05% |
| test years | Days 21-60 | 282 | +0.19% | +0.302 | 44.68% |
