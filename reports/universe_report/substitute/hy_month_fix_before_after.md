# HY monthly series: before vs after the fix (sleeves.combined.hy_month)

Before: HY's weekly returns bucketed by decision date (one month early). After: HY's weekly weights applied to daily LF98TRUU returns, compounded by calendar month. Everything else unchanged.

## Combined book

| book | window | cost | ann_return_before | ann_return_after | ann_vol_before | ann_vol_after | sharpe_before | sharpe_after | max_drawdown_before | max_drawdown_after |
|---|---|---|---|---|---|---|---|---|---|---|
| combined | fit | base | 0.018 | 0.017 | 0.024 | 0.023 | 0.742 | 0.773 | -0.040 | -0.035 |
| combined | fit | stress | 0.015 | 0.015 | 0.024 | 0.023 | 0.646 | 0.673 | -0.042 | -0.037 |
| combined | test | base | 0.010 | 0.010 | 0.042 | 0.036 | 0.255 | 0.301 | -0.041 | -0.033 |
| combined | test | stress | 0.007 | 0.008 | 0.042 | 0.036 | 0.192 | 0.230 | -0.043 | -0.034 |
| combined | final | base | 0.007 | 0.009 | 0.027 | 0.040 | 0.278 | 0.241 | -0.015 | -0.015 |
| combined | final | stress | 0.005 | 0.007 | 0.027 | 0.040 | 0.199 | 0.189 | -0.016 | -0.016 |

## Correlations

| sleeve | equity_before | equity_after | hy_before | hy_after | us_rates_before | us_rates_after | intl_bonds_before | intl_bonds_after | fx_before | fx_after | commodities_before | commodities_after |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| equity | 1.000 | 1.000 | -0.001 | 0.320 | -0.273 | -0.273 | -0.094 | -0.094 | 0.197 | 0.197 | 0.027 | 0.027 |
| hy | -0.001 | 0.320 | 1.000 | 1.000 | -0.072 | -0.530 | -0.063 | -0.251 | 0.202 | 0.036 | -0.201 | -0.233 |
| us_rates | -0.273 | -0.273 | -0.072 | -0.530 | 1.000 | 1.000 | 0.322 | 0.322 | 0.261 | 0.261 | 0.069 | 0.069 |
| intl_bonds | -0.094 | -0.094 | -0.063 | -0.251 | 0.322 | 0.322 | 1.000 | 1.000 | 0.057 | 0.057 | 0.085 | 0.085 |
| fx | 0.197 | 0.197 | 0.202 | 0.036 | 0.261 | 0.261 | 0.057 | 0.057 | 1.000 | 1.000 | 0.102 | 0.102 |
| commodities | 0.027 | 0.027 | -0.201 | -0.233 | 0.069 | 0.069 | 0.085 | 0.085 | 0.102 | 0.102 | 1.000 | 1.000 |

## Contributions

| sleeve | return_contribution_before | return_contribution_after | risk_share_before | risk_share_after |
|---|---|---|---|---|
| equity | 0.100 | 0.101 | 0.103 | 0.176 |
| hy | 0.073 | 0.061 | 0.165 | 0.120 |
| us_rates | 0.027 | 0.026 | 0.173 | 0.085 |
| intl_bonds | 0.033 | 0.033 | 0.131 | 0.120 |
| fx | -0.036 | -0.037 | 0.226 | 0.229 |
| commodities | 0.020 | 0.020 | 0.106 | 0.119 |

## Pass/fail, HY and the combined book (10 bp)

| book | window | cost | months_before | months_after | B_ann_return_before | B_ann_return_after | B_sharpe_before | B_sharpe_after | beats_spy_before | beats_spy_after | beats_6040_before | beats_6040_after |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hy | test | base | 59 | 59 | 0.001 | -0.004 | 0.043 | -0.038 | False | False | False | False |
| hy | final | base | 10 | 10 | -0.038 | -0.045 | -1.008 | -1.095 | False | False | False | False |
| combined | test | base | 59 | 59 | 0.011 | 0.010 | 0.282 | 0.301 | False | False | False | False |
| combined | final | base | 10 | 10 | 0.010 | 0.009 | 0.351 | 0.241 | False | False | False | False |

## Rule study

Sleeve rows (every book but combined): largest Sharpe change 1.1e-16 (the sorted turnover sum of 2026-12-08 moves turnover in the last bit; returns are identical). Deflated Sharpe can move: the ledger now holds only this run's trials.

Combined book, test window, 10 bp:

| book | variant | window | cost | sharpe_before | sharpe_after | deflated_sharpe_before | deflated_sharpe_after | trials_before | trials_after |
|---|---|---|---|---|---|---|---|---|---|
| combined | base | test | base_cost | 0.255 | 0.301 | 0.707 | 0.739 | 7 | 7 |
| combined | all_off | test | base_cost | 0.244 | 0.312 | 0.698 | 0.746 | 7 | 7 |
| combined | highvol_gate_off | test | base_cost | 0.255 | 0.301 | 0.707 | 0.739 | 7 | 7 |
| combined | size_only_shrinks_off | test | base_cost | 0.255 | 0.301 | 0.707 | 0.739 | 7 | 7 |
| combined | pm_limits_off | test | base_cost | 0.244 | 0.312 | 0.698 | 0.746 | 7 | 7 |
| combined | playbook_no_trade_off | test | base_cost | 0.255 | 0.301 | 0.707 | 0.739 | 7 | 7 |
| combined | contam_multiplier_off | test | base_cost | 0.255 | 0.301 | 0.707 | 0.739 | 7 | 7 |

