# Step C: pre-earnings implied-vol run-up, 2024 (fit sample)

Pre-registered in `docs/event_vol_runup_prereg.md` before any run-up data. Long ATM straddle on the event expiry, bought N sessions before the last pre-release close and sold at that close; optional daily delta hedge. $1,000 premium per trade; returns are net P&L / premium. Gate for 2026: fitted 2024 mean return > 0 at 5.0% per leg: **failed**.

## Coverage (rows = event x N; `ok` = traded if the policy uses that N)

| year | n | reason | len |
|---|---|---|---|
| 2024 | 5 | no_synchronous_atm_at_entry | 145 |
| 2024 | 5 | illiquid_atm_at_entry | 122 |
| 2024 | 5 | ok | 69 |
| 2024 | 5 | before_options_data | 15 |
| 2024 | 5 | no_listed_expiry_at_entry | 11 |
| 2024 | 5 | no_exit_price | 1 |
| 2024 | 5 | no_expiry_after_event | 1 |
| 2024 | 10 | no_synchronous_atm_at_entry | 160 |
| 2024 | 10 | illiquid_atm_at_entry | 118 |
| 2024 | 10 | ok | 43 |
| 2024 | 10 | before_options_data | 27 |
| 2024 | 10 | no_listed_expiry_at_entry | 13 |
| 2024 | 10 | no_stock_at_entry | 2 |
| 2024 | 10 | no_expiry_after_event | 1 |
| 2024 | 15 | no_synchronous_atm_at_entry | 172 |
| 2024 | 15 | illiquid_atm_at_entry | 99 |
| 2024 | 15 | before_options_data | 48 |
| 2024 | 15 | ok | 25 |
| 2024 | 15 | no_listed_expiry_at_entry | 15 |
| 2024 | 15 | no_stock_mark_in_window | 2 |
| 2024 | 15 | no_expiry_after_event | 1 |
| 2024 | 15 | no_stock_at_entry | 1 |
| 2024 | 15 | no_exit_price | 1 |

Release date predictable from last year's date (+364 days, within 3 sessions):

| date_predictable | len |
|---|---|
| False | 79 |
| True | 285 |

## The run-up: straddle-implied vol of the held contracts, entry vs exit

| n | events | iv_entry | iv_exit | mean_d_iv_pts | median_d_iv_pts | t_stat | share_up | mean_abs_spot_move |
|---|---|---|---|---|---|---|---|---|
| 5 | 69 | 49.300 | 100.600 | 51.230 | 48.810 | 12.580 | 1.000 | 0.024 |
| 10 | 42 | 41.800 | 99.500 | 57.640 | 54.230 | 9.940 | 1.000 | 0.036 |
| 15 | 25 | 39.100 | 106.900 | 67.830 | 68.230 | 8.440 | 1.000 | 0.057 |

## Results at 5.0% per leg

| policy | label | year | cost | trades | share_traded | mean_ret | t_stat | hit_rate | sharpe | total_pnl | max_drawdown | worst | dsr_6 | dsr_262 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fitted | N=15,daily | 2024 | 0.050 | 25 | 0.069 | -0.025 | -0.617 | 0.360 | -0.123 | -614.433 | -990.673 | -0.298 | 0.023 | 0.000 |
| default | N=10,daily | 2024 | 0.050 | 43 | 0.118 | -0.097 | -5.756 | 0.186 | -0.878 | -4172.319 | -4178.887 | -0.326 |  |  |

## Cost grid: mean return per trade

| policy | label | 0.0 | 0.025 | 0.05 | 0.1 |
|---|---|---|---|---|---|
| fitted | N=15,daily | 0.070 | 0.025 | -0.025 | -0.125 |
| default | N=10,daily | -0.004 | -0.047 | -0.097 | -0.197 |

## All 6 policies, 2024 (fit sample): mean return per trade

| label | 0.0 | 0.025 | 0.05 | 0.1 |
|---|---|---|---|---|
| N=5,none | 0.005 | -0.038 | -0.088 | -0.189 |
| N=5,daily | -0.003 | -0.045 | -0.096 | -0.197 |
| N=10,none | -0.010 | -0.054 | -0.103 | -0.203 |
| N=10,daily | -0.004 | -0.047 | -0.097 | -0.197 |
| N=15,none | -0.004 | -0.048 | -0.098 | -0.199 |
| N=15,daily | 0.070 | 0.025 | -0.025 | -0.125 |

## P&L split per trade at 5.0% (dollars)

| policy | trades | option_net | hedge_pnl | hedge_cost |
|---|---|---|---|---|
| default | 43 | -103.550 | 11.100 | 4.580 |
| fitted | 25 | -98.260 | 79.890 | 6.200 |

## Frozen fit

```json
{
  "fitted_policy": {
    "entry_sessions": 15,
    "hedge": "daily"
  },
  "default_policy": {
    "entry_sessions": 10,
    "hedge": "daily"
  },
  "n_policies_tried": 6,
  "base_cost": 0.05,
  "train_2024_kpis": {
    "trades": 25,
    "share_traded": null,
    "long": 25,
    "short": 0,
    "mean_ret": -0.024577314773496894,
    "hit_rate": 0.36,
    "avg_win": 0.1722284022242168,
    "avg_loss": -0.13528053058471085,
    "sharpe": -0.12343511415402067,
    "sortino": -0.1964526948571259,
    "total_pnl": -614.4328693374224,
    "max_drawdown": -990.6733782261517,
    "worst": -0.2976770106633323
  },
  "trial_sharpes": [
    -0.4561595787464518,
    -0.7801412467695521,
    -0.4584968343133673,
    -0.8778608810459254,
    -0.40309246237704055,
    -0.12343511415402067
  ],
  "gate_mean_ret_gt_0_at_base_cost": false
}
```

## Diagnostic added after the fit (not used for selection; computed outside the frozen script)

The annualized IV rise above is mostly mechanical: the same event variance spread over fewer
remaining days. Total implied variance of the held straddle (IV^2 x time to expiry) FALLS from
entry to exit, and the straddle price is roughly flat before costs:

| N | events | total implied variance change (mean / median) | straddle price change (mean / median) |
|---|---|---|---|
| 5 | 69 | -14.6% / -17.8% | +1.8% / -2.2% |
| 10 | 42 | -30.6% / -30.6% | -1.8% / -6.2% |
| 15 | 25 | -36.9% / -39.5% | +0.6% / -2.7% |

Reading: in 2024 the market priced the run-up fairly. The rise in annualized IV roughly offsets
time decay, so the straddle about breaks even before costs, and every policy loses after 2.5%
or more per leg. The one positive cell at zero cost (N=15 hedged, +7%) comes from hedge P&L on
25 trades, not from the vol rise. Coverage is thin (25-69 of ~364 events) because ATM legs 5-15
sessions out rarely trade in the same 15-minute bar in this trade-based data.
