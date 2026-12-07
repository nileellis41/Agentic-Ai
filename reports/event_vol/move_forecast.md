# Step A: earnings-move forecaster

Stock-data events 3272 (2025 sealed), look-ahead guard checked 9816 timestamps. Train 2176 events (2017-2022), early stopping on 2023 (372), out of sample 2024 and 2026. Target |log close(R)/close(E)|. Features: hist_mean_4, hist_mean_8, hist_median_8, hist_max_8, hist_std_8, hist_mean_12, hist_n, rv_20, rv_60, rv_ratio, ret_5d_abs, ret_20d, dollar_vol_20_log, vix, vix_chg_5d, is_bmo, release_month, days_since_last + sector. No fundamentals, no options inputs. hist_scaled = 0.954 x hist_mean_8 (fit on train). Session calendar vs bar dates 2016-2026: 0 mismatches [].

## Events by entry year

| year | len |
|---|---|
| 2017 | 348 |
| 2018 | 366 |
| 2019 | 364 |
| 2020 | 365 |
| 2021 | 367 |
| 2022 | 366 |
| 2023 | 372 |
| 2024 | 372 |
| 2026 | 352 |

## Forecast accuracy, all stock events

| split | forecast | n | mae | rmse | corr |
|---|---|---|---|---|---|
| 2023_valid | ml_mean | 372 | 0.024 | 0.033 | 0.348 |
| 2023_valid | ml_median | 372 | 0.024 | 0.034 | 0.324 |
| 2023_valid | hist_mean_8 | 372 | 0.025 | 0.034 | 0.348 |
| 2023_valid | hist_scaled | 372 | 0.025 | 0.034 | 0.348 |
| 2023_valid | hist_median_8 | 372 | 0.025 | 0.036 | 0.267 |
| 2024 | ml_mean | 372 | 0.027 | 0.037 | 0.441 |
| 2024 | ml_median | 372 | 0.028 | 0.040 | 0.421 |
| 2024 | hist_mean_8 | 372 | 0.028 | 0.037 | 0.423 |
| 2024 | hist_scaled | 372 | 0.028 | 0.037 | 0.423 |
| 2024 | hist_median_8 | 372 | 0.028 | 0.038 | 0.391 |
| 2026 | ml_mean | 352 | 0.028 | 0.040 | 0.403 |
| 2026 | ml_median | 352 | 0.029 | 0.043 | 0.391 |
| 2026 | hist_mean_8 | 352 | 0.029 | 0.041 | 0.358 |
| 2026 | hist_scaled | 352 | 0.029 | 0.041 | 0.358 |
| 2026 | hist_median_8 | 352 | 0.030 | 0.042 | 0.345 |

## Quantile calibration (share of moves at or below the predicted quantile)

| split | quantile | coverage | pinball_ml |
|---|---|---|---|
| 2023_valid | 0.100 | 0.110 | 0.004 |
| 2023_valid | 0.250 | 0.250 | 0.008 |
| 2023_valid | 0.500 | 0.462 | 0.012 |
| 2023_valid | 0.750 | 0.699 | 0.011 |
| 2023_valid | 0.900 | 0.850 | 0.007 |
| 2024 | 0.100 | 0.118 | 0.004 |
| 2024 | 0.250 | 0.263 | 0.009 |
| 2024 | 0.500 | 0.427 | 0.014 |
| 2024 | 0.750 | 0.634 | 0.013 |
| 2024 | 0.900 | 0.852 | 0.008 |
| 2026 | 0.100 | 0.094 | 0.004 |
| 2026 | 0.250 | 0.233 | 0.009 |
| 2026 | 0.500 | 0.438 | 0.014 |
| 2026 | 0.750 | 0.685 | 0.014 |
| 2026 | 0.900 | 0.844 | 0.009 |

## Versus the options-implied move (usable panel events; realized = entry spot to reaction close)

| year | forecast | n | mae | mean_forecast | mean_realized | corr |
|---|---|---|---|---|---|---|
| 2024 | implied_straddle | 251 | 0.028 | 0.052 | 0.047 | 0.444 |
| 2024 | implied_event | 251 | 0.027 | 0.048 | 0.047 | 0.452 |
| 2024 | ml_mean | 251 | 0.027 | 0.039 | 0.047 | 0.456 |
| 2024 | hist_scaled | 251 | 0.028 | 0.043 | 0.047 | 0.424 |
| 2026 | implied_straddle | 220 | 0.029 | 0.055 | 0.050 | 0.394 |
| 2026 | implied_event | 220 | 0.028 | 0.050 | 0.050 | 0.412 |
| 2026 | ml_mean | 220 | 0.028 | 0.041 | 0.050 | 0.355 |
| 2026 | hist_scaled | 220 | 0.029 | 0.043 | 0.050 | 0.301 |

## Diebold-Mariano on absolute errors (negative = first forecast better)

| year | a | b | dm_stat_abs_err | p |
|---|---|---|---|---|
| 2024 | ml_mean | implied_event | -0.102 | 0.919 |
| 2024 | ml_mean | implied_straddle | -0.601 | 0.548 |
| 2024 | ml_mean | hist_scaled | -1.369 | 0.171 |
| 2026 | ml_mean | implied_event | -0.237 | 0.812 |
| 2026 | ml_mean | implied_straddle | -1.463 | 0.144 |
| 2026 | ml_mean | hist_scaled | -1.628 | 0.104 |

## Encompassing regression: realized = a + b*implied_event + c*ml_mean

| year | n | b_implied | t_implied | b_ml | t_ml |
|---|---|---|---|---|---|
| 2024 | 251 | 0.479 | 2.470 | 0.763 | 2.682 |
| 2026 | 220 | 0.587 | 3.632 | 0.306 | 1.274 |
