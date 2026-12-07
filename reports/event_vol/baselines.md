# Event-vol Phase 2: baselines

Fit on 2024 only (thresholds at the base cost 5.0% per leg), frozen in `baseline_fits.json`, then scored once on 2026. Returns are net P&L / entry premium per trade (fixed premium $1,000, commission $0.65/contract, costs on entry and exit). 2025 is sealed. Sharpe and Sortino are per trade, not annualized.

Sample: 463 usable events; tradable = both exit legs priced at that exit.

| exit | train_2024 | test_2026 |
|---|---|---|
| close | 205 | 189 |
| open15 | 235 | 210 |

## Test 2026, exit = close, cost 5.0%

| strategy | trades | share_traded | long | short | mean_ret | hit_rate | avg_win | avg_loss | sharpe | sortino | total_pnl | max_drawdown | worst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| always_short | 189 | 1.000 | 0 | 189 | -0.138 | 0.518 | 0.320 | -0.631 | -0.216 | -0.232 | -26078.418 | -27093.428 | -3.163 |
| always_long | 189 | 1.000 | 189 | 0 | -0.078 | 0.344 | 0.558 | -0.411 | -0.135 | -0.206 | -14726.741 | -15944.658 | -0.978 |
| hist_rule | 19 | 0.101 | 19 | 0 | -0.160 | 0.316 | 0.390 | -0.414 | -0.333 | -0.433 | -3038.616 | -3161.583 | -0.681 |
| logistic | 28 | 0.148 | 28 | 0 | -0.097 | 0.250 | 0.782 | -0.391 | -0.155 | -0.263 | -2726.240 | -5561.102 | -0.650 |
| logistic_wf | 24 | 0.127 | 24 | 0 | -0.090 | 0.250 | 0.663 | -0.341 | -0.152 | -0.274 | -2164.774 | -4005.932 | -0.645 |
| lgbm | 44 | 0.233 | 0 | 44 | -0.089 | 0.523 | 0.317 | -0.534 | -0.172 | -0.196 | -3908.484 | -4209.150 | -1.362 |
| lgbm_wf | 59 | 0.312 | 0 | 59 | -0.193 | 0.441 | 0.346 | -0.618 | -0.321 | -0.336 | -11381.863 | -11816.622 | -1.672 |

## Cost grid (test 2026): mean net return per trade

| strategy | 0.0 | 0.025 | 0.05 | 0.1 |
|---|---|---|---|---|
| always_short | -0.044 | -0.087 | -0.138 | -0.239 |
| always_long | 0.016 | -0.028 | -0.078 | -0.179 |
| hist_rule | -0.069 | -0.112 | -0.160 | -0.257 |
| logistic | -0.003 | -0.047 | -0.097 | -0.198 |
| logistic_wf | 0.005 | -0.040 | -0.090 | -0.191 |
| lgbm | 0.002 | -0.040 | -0.089 | -0.188 |
| lgbm_wf | -0.097 | -0.141 | -0.193 | -0.297 |

## Cost grid (test 2026): per-trade Sharpe

| strategy | 0.0 | 0.025 | 0.05 | 0.1 |
|---|---|---|---|---|
| always_short | -0.072 | -0.140 | -0.216 | -0.357 |
| always_long | 0.026 | -0.046 | -0.135 | -0.328 |
| hist_rule | -0.136 | -0.226 | -0.333 | -0.564 |
| logistic | -0.005 | -0.074 | -0.155 | -0.332 |
| logistic_wf | 0.008 | -0.066 | -0.152 | -0.340 |
| lgbm | 0.003 | -0.079 | -0.172 | -0.347 |
| lgbm_wf | -0.169 | -0.241 | -0.321 | -0.472 |

## Train 2024 (in-sample for hist_rule; out-of-fold for models), cost 5.0%

| strategy | trades | share_traded | long | short | mean_ret | hit_rate | avg_win | avg_loss | sharpe | sortino | total_pnl | max_drawdown | worst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| always_short | 205 | 1.000 | 0 | 205 | -0.098 | 0.517 | 0.398 | -0.629 | -0.146 | -0.164 | -20102.233 | -27532.379 | -2.775 |
| always_long | 205 | 1.000 | 205 | 0 | -0.116 | 0.371 | 0.500 | -0.479 | -0.191 | -0.270 | -23742.564 | -23742.564 | -1.050 |
| hist_rule | 22 | 0.107 | 22 | 0 | 0.253 | 0.591 | 0.768 | -0.492 | 0.268 | 0.729 | 5564.643 | -1303.305 | -0.805 |
| logistic | 37 | 0.180 | 37 | 0 | 0.035 | 0.405 | 0.833 | -0.510 | 0.040 | 0.082 | 1287.393 | -3787.352 | -0.967 |
| logistic_wf | 37 | 0.180 | 37 | 0 | 0.035 | 0.405 | 0.833 | -0.510 | 0.040 | 0.082 | 1287.393 | -3787.352 | -0.967 |
| lgbm | 47 | 0.229 | 0 | 47 | -0.082 | 0.489 | 0.378 | -0.524 | -0.151 | -0.180 | -3872.611 | -6156.299 | -1.658 |
| lgbm_wf | 47 | 0.229 | 0 | 47 | -0.082 | 0.489 | 0.378 | -0.524 | -0.151 | -0.180 | -3872.611 | -6156.299 | -1.658 |

## Secondary exit = open15 (test 2026, cost 5.0%)

| strategy | trades | mean_ret | hit_rate | sharpe | total_pnl | max_drawdown | worst |
|---|---|---|---|---|---|---|---|
| always_short | 210 | -0.129 | 0.500 | -0.259 | -27025.448 | -28879.278 | -2.396 |
| always_long | 210 | -0.086 | 0.338 | -0.192 | -18061.698 | -18061.698 | -0.754 |
| hist_rule | 23 | -0.215 | 0.217 | -0.636 | -4954.241 | -4954.241 | -0.615 |
| logistic | 26 | -0.038 | 0.308 | -0.064 | -993.619 | -3244.739 | -0.532 |
| logistic_wf | 27 | 0.056 | 0.370 | 0.097 | 1520.472 | -2087.501 | -0.525 |
| lgbm | 35 | -0.027 | 0.343 | -0.059 | -930.316 | -2528.540 | -0.533 |
| lgbm_wf | 21 | -0.144 | 0.286 | -0.448 | -3017.855 | -3099.957 | -0.611 |

## Classifier quality: P(realized > implied)

| exit | model | split | n | base_rate | auc | brier | brier_base |
|---|---|---|---|---|---|---|---|
| close | logistic | train_oof | 198 | 0.429 | 0.516 | 0.272 | 0.245 |
| close | logistic | test_fixed | 179 | 0.413 | 0.458 | 0.282 | 0.242 |
| close | logistic | test_wf | 179 | 0.413 | 0.469 | 0.270 | 0.242 |
| close | lgbm | train_oof | 205 | 0.434 | 0.461 | 0.292 | 0.246 |
| close | lgbm | test_fixed | 189 | 0.397 | 0.444 | 0.298 | 0.239 |
| close | lgbm | test_wf | 189 | 0.397 | 0.453 | 0.298 | 0.239 |
| open15 | logistic | train_oof | 223 | 0.359 | 0.518 | 0.255 | 0.230 |
| open15 | logistic | test_fixed | 201 | 0.373 | 0.509 | 0.255 | 0.234 |
| open15 | logistic | test_wf | 201 | 0.373 | 0.504 | 0.254 | 0.234 |
| open15 | lgbm | train_oof | 235 | 0.357 | 0.487 | 0.278 | 0.230 |
| open15 | lgbm | test_fixed | 210 | 0.371 | 0.493 | 0.288 | 0.234 |
| open15 | lgbm | test_wf | 210 | 0.371 | 0.450 | 0.293 | 0.234 |

## Test 2026 by sector (mean net return, cost 5.0%)

| sector | hist_rule | lgbm | always_short | logistic |
|---|---|---|---|---|
| Communication Services | 0.079 | 0.162 | -0.241 |  |
| Consumer Discretionary | 0.026 | -0.030 | 0.007 |  |
| Consumer Staples |  | -0.123 | -0.233 |  |
| Energy | -0.455 | -0.037 | -0.165 |  |
| Financials | -0.519 | 0.064 | -0.075 |  |
| Health Care | -0.354 | 0.303 | -0.078 | -0.096 |
| Industrials | 0.097 | -0.822 | -0.317 | -0.049 |
| Information Technology | -0.304 | 0.140 | -0.101 |  |
| Materials | -0.252 | -0.278 | -0.080 | -0.135 |
| Real Estate |  |  | 0.087 |  |
| Utilities |  | -0.085 | -0.172 |  |

## Test 2026 by VIX regime (split at the 2024 median VIX 15.8)

| strategy | vix_regime | n | mean_ret |
|---|---|---|---|
| always_short | high | 167 | -0.145 |
| always_short | low | 22 | -0.088 |
| hist_rule | high | 19 | -0.160 |
| lgbm | high | 40 | -0.116 |
| lgbm | low | 4 | 0.179 |
| logistic | high | 27 | -0.079 |
| logistic | low | 1 | -0.595 |

## Frozen fits

```json
{
  "close/hist_rule": {
    "params": {
      "k": 0.8,
      "m": 99.0
    },
    "train_total_ret": 5.56464319907164,
    "train_trades": 22
  },
  "close/logistic": {
    "params": {
      "upper": 0.6,
      "lower": -0.01
    },
    "train_total_ret": 1.287392846883716,
    "train_trades": 37
  },
  "close/lgbm": {
    "params": {
      "upper": 1.01,
      "lower": 0.3
    },
    "train_total_ret": -3.872611044914523,
    "train_trades": 47
  },
  "open15/hist_rule": {
    "params": {
      "k": 0.8,
      "m": 99.0
    },
    "train_total_ret": -0.30664662454771285,
    "train_trades": 22
  },
  "open15/logistic": {
    "params": {
      "upper": 0.6,
      "lower": -0.01
    },
    "train_total_ret": -2.570688682180403,
    "train_trades": 37
  },
  "open15/lgbm": {
    "params": {
      "upper": 0.7,
      "lower": -0.01
    },
    "train_total_ret": 0.5442211954130044,
    "train_trades": 32
  }
}
```
