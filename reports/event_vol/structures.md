# Step B: structure choice

Each event: build long straddle, short straddle, short iron fly (wings [1.0, 1.5] implied moves), short condor, long strangle and a T2/T3 calendar from the chain snapshot; value each under the calibrated move forecast (scale 1.2); pick the best expected value per dollar of risk subject to the policy. Policy fit on 2024 at 5.0% per leg over 256 combinations, frozen in `structures_fit.json`, then 2026 scored once. Returns are P&L per dollar of risk ($1,000 per trade). DSR uses every policy tried.

## Coverage

| year | events_with_chain | with_any_candidate |
|---|---|---|
| 2024 | 251 | 251 |
| 2026 | 220 | 220 |

## Results at 5.0% per leg

| policy | year | cost | trades | share_traded | long | short | mean_ret | hit_rate | sharpe | sortino | total_pnl | max_drawdown | worst | dsr |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| default | 2024 | 0.050 | 109 | 0.434 | 62 | 47 | -0.099 | 0.459 | -0.128 | -0.193 | -10793.309 | -14853.148 | -1.053 |  |
| default | 2026 | 0.050 | 93 | 0.423 | 59 | 34 | -0.050 | 0.409 | -0.058 | -0.101 | -4625.641 | -12972.703 | -1.202 |  |
| fitted | 2024 | 0.050 | 39 | 0.155 | 34 | 5 | -0.013 | 0.385 | -0.018 | -0.031 | -527.184 | -4309.801 | -0.932 | 0.028 |
| fitted | 2026 | 0.050 | 44 | 0.200 | 37 | 7 | -0.309 | 0.136 | -0.666 | -0.647 | -13581.400 | -13581.400 | -0.966 | 0.000 |

## Cost grid: mean return per trade

| policy | year | 0.0 | 0.025 | 0.05 | 0.1 |
|---|---|---|---|---|---|
| default | 2024 | -0.015 | -0.052 | -0.099 | -0.194 |
| default | 2026 | 0.046 | 0.003 | -0.050 | -0.156 |
| fitted | 2024 | 0.077 | 0.039 | -0.013 | -0.119 |
| fitted | 2026 | -0.177 | -0.232 | -0.309 | -0.463 |

## Fitted policy: structures chosen

| year | structure | n | mean_ret |
|---|---|---|---|
| 2024 | long_strangle | 34 | -0.011 |
| 2024 | short_condor | 1 | 0.303 |
| 2024 | short_ifly_1.5 | 4 | -0.113 |
| 2026 | calendar | 3 | -0.281 |
| 2026 | long_straddle | 1 | -0.252 |
| 2026 | long_strangle | 36 | -0.336 |
| 2026 | short_ifly_1.0 | 1 | -0.091 |
| 2026 | short_ifly_1.5 | 3 | -0.095 |

## 2024 menu check: does the score rank realized return? (close exit, base cost)

| structure | n | mean_score | mean_realized | score_corr |
|---|---|---|---|---|
| calendar | 146 | -0.385 | -0.356 | -0.035 |
| long_straddle | 212 | -0.078 | -0.114 | 0.115 |
| long_strangle | 206 | -0.064 | -0.205 | -0.062 |
| short_condor | 140 | -0.056 | -0.060 | -0.079 |
| short_ifly_1.0 | 183 | -0.205 | -0.225 | -0.078 |
| short_ifly_1.5 | 163 | -0.120 | -0.155 | -0.053 |
| short_straddle | 212 | -0.032 | -0.050 | -0.122 |

## Frozen fit

```json
{
  "calibration_scale": 1.2,
  "fitted_policy": {
    "min_score": 0.2,
    "vix_min": 0.0,
    "rich_min": 0.0,
    "exit": "open15",
    "allow_naked": false
  },
  "default_policy": {
    "min_score": 0.0,
    "vix_min": 0.0,
    "rich_min": 0.0,
    "exit": "close",
    "allow_naked": false
  },
  "n_policies_tried": 256,
  "train_2024_kpis": {
    "trades": 39,
    "share_traded": 0.1553784860557769,
    "long": 34,
    "short": 5,
    "mean_ret": -0.013517543479683702,
    "hit_rate": 0.38461538461538464,
    "avg_win": 0.7523065797349273,
    "avg_loss": -0.49215762048881556,
    "sharpe": -0.0184334331251662,
    "sortino": -0.031152374197172962,
    "total_pnl": -527.1841957076648,
    "max_drawdown": -4309.800470942337,
    "worst": -0.9319070373588187
  }
}
```
