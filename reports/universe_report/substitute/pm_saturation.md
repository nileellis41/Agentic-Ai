# PM requested size vs the limit, and net vs band (base rules, every event)

Register values:

- `sleeves.macro.pm_rule`: direction and size from net vs a band fit on the fit window; instruments within a sleeve inverse-vol weighted
- `sleeves.macro.max_position`: 1.0
- `sleeves.equity.tilt`: w = index weight x max(0, 1 + clip(net / band, -1, 1)), then name cap pm.equity.name_cap, renormalized to 1
- `sleeves.equity.max_tilt`: 2.0
- `pm.hy.weights`: {'risk_on': 1.0, 'hold': 0.5, 'risk_off': 0.0}
- `pm.hy.max_change`: 0.5

## Net vs band

abs_net_over_band = |bull score - bear score| / band; the band is the median of that |net| over the fit window, so the fit window has half its events at or below 1 by construction.

| sleeve | window | events | band | share_no_evidence | share_abs_net_le_band | abs_net_over_band_p10 | abs_net_over_band_p50 | abs_net_over_band_p90 |
|---|---|---|---|---|---|---|---|---|
| us_rates | fit | 144 | 0.344 | 0.000 | 0.500 | 0.201 | 1.003 | 2.658 |
| us_rates | test | 236 | 0.344 | 0.000 | 0.195 | 0.549 | 2.366 | 5.013 |
| us_rates | final | 40 | 0.344 | 0.000 | 0.825 | 0.097 | 0.408 | 1.118 |
| intl_bonds | fit | 257 | 0.370 | 0.000 | 0.502 | 0.228 | 1.000 | 2.458 |
| intl_bonds | test | 425 | 0.370 | 0.000 | 0.256 | 0.410 | 1.791 | 4.397 |
| intl_bonds | final | 58 | 0.370 | 0.000 | 0.586 | 0.333 | 0.839 | 1.668 |
| fx | fit | 324 | 0.516 | 0.000 | 0.500 | 0.135 | 1.001 | 2.333 |
| fx | test | 531 | 0.516 | 0.000 | 0.435 | 0.183 | 1.161 | 3.112 |
| fx | final | 90 | 0.516 | 0.000 | 0.511 | 0.184 | 0.961 | 2.780 |
| commodities | fit | 396 | 0.430 | 0.000 | 0.500 | 0.271 | 1.004 | 2.525 |
| commodities | test | 649 | 0.430 | 0.000 | 0.381 | 0.265 | 1.390 | 5.300 |
| commodities | final | 110 | 0.430 | 0.000 | 0.536 | 0.170 | 0.915 | 3.887 |
| hy | fit | 261 | 0.293 | 0.000 | 0.502 | 0.218 | 1.000 | 2.952 |
| hy | test | 261 | 0.293 | 0.000 | 0.303 | 0.456 | 1.695 | 6.280 |
| hy | final | 48 | 0.293 | 0.000 | 0.354 | 0.234 | 1.699 | 4.612 |
| equity | fit | 17560 | 0.321 | 0.000 | 0.500 | 0.185 | 1.000 | 2.817 |
| equity | test | 29385 | 0.321 | 0.000 | 0.513 | 0.179 | 0.967 | 2.798 |
| equity | final | 5029 | 0.321 | 0.003 | 0.817 | 0.106 | 0.485 | 1.816 |

## Requested size vs the limit

Macro and equity: the pm_limits bound (sleeves.macro.max_position, sleeves.equity.max_tilt); share_risk_cut_by_limit = events where the Risk Manager's size is below the PM's request. HY: the PM's target from pm.hy.weights and the share of weeks pm.hy.max_change moved it.

| sleeve | window | requested_values | requested_p10 | requested_p50 | requested_p90 | share_requested_eq_limit_all | share_requested_eq_limit_nonzero | share_risk_cut_by_limit | share_limited_by_max_change |
|---|---|---|---|---|---|---|---|---|---|
| us_rates | fit | 0: 72, 1: 72 | 0.000 | 1.000 | 1.000 | 0.500 | 1.000 | 0.000 | - |
| us_rates | test | 0: 46, 1: 190 | 0.000 | 1.000 | 1.000 | 0.805 | 1.000 | 0.000 | - |
| us_rates | final | 0: 33, 1: 7 | 0.000 | 0.000 | 1.000 | 0.175 | 1.000 | 0.000 | - |
| intl_bonds | fit | 0: 129, 1: 128 | 0.000 | 0.000 | 1.000 | 0.498 | 1.000 | 0.000 | - |
| intl_bonds | test | 0: 109, 1: 316 | 0.000 | 1.000 | 1.000 | 0.744 | 1.000 | 0.000 | - |
| intl_bonds | final | 0: 34, 1: 24 | 0.000 | 0.000 | 1.000 | 0.414 | 1.000 | 0.000 | - |
| fx | fit | 0: 162, 1: 162 | 0.000 | 1.000 | 1.000 | 0.500 | 1.000 | 0.000 | - |
| fx | test | 0: 231, 1: 300 | 0.000 | 1.000 | 1.000 | 0.565 | 1.000 | 0.000 | - |
| fx | final | 0: 46, 1: 44 | 0.000 | 0.000 | 1.000 | 0.489 | 1.000 | 0.000 | - |
| commodities | fit | 0: 198, 1: 198 | 0.000 | 1.000 | 1.000 | 0.500 | 1.000 | 0.000 | - |
| commodities | test | 0: 247, 1: 402 | 0.000 | 1.000 | 1.000 | 0.619 | 1.000 | 0.000 | - |
| commodities | final | 0: 59, 1: 51 | 0.000 | 0.000 | 1.000 | 0.464 | 1.000 | 0.000 | - |
| hy | fit | 0: 62, 0.5: 86, 1: 113 | 0.000 | 0.500 | 1.000 | - | - | - | 0.054 |
| hy | test | 0: 152, 0.5: 67, 1: 42 | 0.000 | 0.000 | 1.000 | - | - | - | 0.042 |
| hy | final | 0: 22, 0.5: 16, 1: 10 | 0.000 | 0.500 | 1.000 | - | - | - | 0.062 |
| equity | fit | - | 0.000 | 0.926 | 2.000 | 0.240 | 0.325 | 0.000 | - |
| equity | test | - | 0.000 | 0.856 | 2.000 | 0.224 | 0.304 | 0.000 | - |
| equity | final | - | 0.097 | 0.679 | 2.000 | 0.104 | 0.113 | 0.000 | - |
