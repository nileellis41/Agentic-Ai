# Confident-only portfolio vs the companies' basket

Rules set in config before any result (portfolio section). Entry at the decision-day open; the overnight gap is not tradable. Equal weight across open positions, cash otherwise. Costs 5 bp each way. Benchmark: equal-weight basket of the same 13 companies, rebalanced daily, fully invested; and SPY. The event portfolio is in cash most days, so compare Sharpe and the per-trade 'hedged vs basket' column, not only total return.

## LLM agent, 2024

Confident = |score| >= 0.5 and model confidence >= 0.6: 12 of 47 events. 2024 is likely before the model's training cutoff: an upper bound.

### Agent books

2024-01-02 to 2024-12-31, 252 trading days.

Hold: open of day 0 to close of day 0.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Agent, confident only (long and short) | 12 | +4.7% | +4.7% | 7.8% | +0.63 | -3.7% | 4% |
| Agent, confident longs only | 10 | +7.1% | +7.1% | 7.6% | +0.94 | -2.4% | 4% |
| Agent, every event (sign of score) | 47 | -2.3% | -2.3% | 16.3% | -0.06 | -21.7% | 14% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Agent, confident only (long and short) | 12 | +0.4% | +0.3% |
| Agent, confident longs only | 10 | +0.8% | +0.6% |
| Agent, every event (sign of score) | 47 | -0.1% | -0.4% |

Hold: open of day 0 to close of day 1 (primary).

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Agent, confident only (long and short) | 12 | +3.3% | +3.3% | 13.9% | +0.30 | -9.4% | 9% |
| Agent, confident longs only | 10 | -2.0% | -2.0% | 12.1% | -0.10 | -9.4% | 7% |
| Agent, every event (sign of score) | 47 | +2.3% | +2.3% | 19.6% | +0.22 | -22.2% | 26% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Agent, confident only (long and short) | 12 | +0.4% | +0.3% |
| Agent, confident longs only | 10 | -0.1% | +0.1% |
| Agent, every event (sign of score) | 47 | +0.1% | -0.2% |

Hold: open of day 0 to close of day 5.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Agent, confident only (long and short) | 12 | +6.6% | +6.6% | 17.5% | +0.45 | -13.8% | 23% |
| Agent, confident longs only | 10 | -3.6% | -3.6% | 16.3% | -0.14 | -13.8% | 20% |
| Agent, every event (sign of score) | 47 | -1.4% | -1.4% | 22.2% | +0.05 | -21.5% | 62% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Agent, confident only (long and short) | 12 | +1.4% | +0.1% |
| Agent, confident longs only | 10 | +0.2% | -0.5% |
| Agent, every event (sign of score) | 47 | +0.8% | -0.4% |

Hold: open of day 0 to close of day 20.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Agent, confident only (long and short) | 12 | +34.6% | +34.6% | 26.5% | +1.25 | -19.1% | 66% |
| Agent, confident longs only | 10 | +27.2% | +27.2% | 26.4% | +1.04 | -19.1% | 62% |
| Agent, every event (sign of score) | 47 | +5.5% | +5.5% | 15.7% | +0.42 | -13.4% | 97% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Agent, confident only (long and short) | 12 | +3.5% | +1.9% |
| Agent, confident longs only | 10 | +3.4% | +1.5% |
| Agent, every event (sign of score) | 47 | +1.7% | -0.3% |

## Quant v4, all years

Tails: signal >= +0.0116 (long) or <= -0.0096 (short), the 20% quantiles of calibration-window predictions.

### Calibration years 2016-19 (in-sample)

2016-01-04 to 2019-12-31, 1006 trading days.

Hold: open of day 0 to close of day 0.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +111.0% | +20.6% | 16.1% | +1.24 | -23.3% | 100% |
| SPY | - | +57.9% | +12.1% | 12.9% | +0.95 | -20.2% | 100% |
| Quant v4, confident tails (long and short) | 80 | -2.2% | -0.6% | 8.7% | -0.02 | -20.4% | 6% |
| Quant v4, top tail longs only | 40 | -10.6% | -2.8% | 6.7% | -0.39 | -16.9% | 4% |
| Quant v4, every event (sign) | 198 | +0.4% | +0.1% | 11.7% | +0.07 | -21.2% | 15% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 80 | -0.0% | -0.3% |
| Quant v4, top tail longs only | 40 | -0.3% | -0.6% |
| Quant v4, every event (sign) | 198 | -0.0% | -0.2% |

Hold: open of day 0 to close of day 1 (primary).

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +111.0% | +20.6% | 16.1% | +1.24 | -23.3% | 100% |
| SPY | - | +57.9% | +12.1% | 12.9% | +0.95 | -20.2% | 100% |
| Quant v4, confident tails (long and short) | 80 | +18.3% | +4.3% | 10.8% | +0.44 | -16.8% | 12% |
| Quant v4, top tail longs only | 40 | -10.7% | -2.8% | 8.1% | -0.31 | -21.7% | 8% |
| Quant v4, every event (sign) | 198 | +24.1% | +5.5% | 14.2% | +0.45 | -20.5% | 27% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 80 | +0.3% | -0.1% |
| Quant v4, top tail longs only | 40 | -0.4% | -0.5% |
| Quant v4, every event (sign) | 198 | +0.1% | -0.2% |

Hold: open of day 0 to close of day 5.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +111.0% | +20.6% | 16.1% | +1.24 | -23.3% | 100% |
| SPY | - | +57.9% | +12.1% | 12.9% | +0.95 | -20.2% | 100% |
| Quant v4, confident tails (long and short) | 80 | +7.9% | +1.9% | 12.9% | +0.21 | -19.5% | 30% |
| Quant v4, top tail longs only | 40 | -3.6% | -0.9% | 11.6% | -0.02 | -29.6% | 21% |
| Quant v4, every event (sign) | 198 | +15.3% | +3.6% | 16.7% | +0.30 | -30.5% | 59% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 80 | +0.5% | -0.1% |
| Quant v4, top tail longs only | 40 | -0.2% | -0.5% |
| Quant v4, every event (sign) | 198 | +0.1% | -0.3% |

Hold: open of day 0 to close of day 20.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +111.0% | +20.6% | 16.1% | +1.24 | -23.3% | 100% |
| SPY | - | +57.9% | +12.1% | 12.9% | +0.95 | -20.2% | 100% |
| Quant v4, confident tails (long and short) | 80 | -12.0% | -3.2% | 14.8% | -0.14 | -30.1% | 68% |
| Quant v4, top tail longs only | 40 | +21.8% | +5.1% | 15.9% | +0.39 | -23.8% | 55% |
| Quant v4, every event (sign) | 198 | -6.2% | -1.6% | 14.0% | -0.04 | -17.8% | 98% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 80 | +0.2% | +0.0% |
| Quant v4, top tail longs only | 40 | +1.3% | -0.7% |
| Quant v4, every event (sign) | 198 | +0.4% | -0.1% |

### Test years 2020-24

2020-01-02 to 2024-12-31, 1258 trading days.

Hold: open of day 0 to close of day 0.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +81.2% | +12.7% | 25.9% | +0.59 | -40.9% | 100% |
| SPY | - | +82.1% | +12.8% | 21.1% | +0.68 | -34.1% | 100% |
| Quant v4, confident tails (long and short) | 117 | +7.3% | +1.4% | 16.9% | +0.17 | -21.2% | 7% |
| Quant v4, top tail longs only | 28 | -20.7% | -4.5% | 7.2% | -0.61 | -22.6% | 2% |
| Quant v4, every event (sign) | 239 | -0.4% | -0.1% | 18.8% | +0.09 | -31.5% | 14% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 117 | +0.1% | +0.0% |
| Quant v4, top tail longs only | 28 | -0.9% | -0.4% |
| Quant v4, every event (sign) | 239 | +0.0% | +0.0% |

Hold: open of day 0 to close of day 1 (primary).

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +81.2% | +12.7% | 25.9% | +0.59 | -40.9% | 100% |
| SPY | - | +82.1% | +12.8% | 21.1% | +0.68 | -34.1% | 100% |
| Quant v4, confident tails (long and short) | 117 | -13.6% | -2.9% | 20.2% | -0.05 | -35.3% | 14% |
| Quant v4, top tail longs only | 28 | -27.1% | -6.1% | 8.2% | -0.73 | -28.6% | 3% |
| Quant v4, every event (sign) | 239 | -9.5% | -2.0% | 22.9% | +0.03 | -36.4% | 25% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 117 | -0.0% | +0.0% |
| Quant v4, top tail longs only | 28 | -1.2% | -0.6% |
| Quant v4, every event (sign) | 239 | +0.0% | +0.1% |

Hold: open of day 0 to close of day 5.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +81.2% | +12.7% | 25.9% | +0.59 | -40.9% | 100% |
| SPY | - | +82.1% | +12.8% | 21.1% | +0.68 | -34.1% | 100% |
| Quant v4, confident tails (long and short) | 117 | -20.1% | -4.4% | 26.5% | -0.04 | -44.6% | 34% |
| Quant v4, top tail longs only | 28 | -12.2% | -2.6% | 13.9% | -0.12 | -27.7% | 9% |
| Quant v4, every event (sign) | 239 | -13.0% | -2.7% | 28.0% | +0.04 | -49.4% | 57% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 117 | -0.2% | +0.3% |
| Quant v4, top tail longs only | 28 | +0.1% | -0.7% |
| Quant v4, every event (sign) | 239 | -0.1% | +0.2% |

Hold: open of day 0 to close of day 20.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +81.2% | +12.7% | 25.9% | +0.59 | -40.9% | 100% |
| SPY | - | +82.1% | +12.8% | 21.1% | +0.68 | -34.1% | 100% |
| Quant v4, confident tails (long and short) | 117 | -49.0% | -12.6% | 29.1% | -0.32 | -61.5% | 78% |
| Quant v4, top tail longs only | 28 | -8.2% | -1.7% | 17.6% | -0.01 | -23.4% | 25% |
| Quant v4, every event (sign) | 239 | -22.9% | -5.1% | 22.2% | -0.12 | -42.4% | 98% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 117 | -2.0% | -1.0% |
| Quant v4, top tail longs only | 28 | -0.4% | -2.9% |
| Quant v4, every event (sign) | 239 | -0.5% | -0.2% |

### 2024 only (compare with the agent)

2024-01-02 to 2024-12-31, 252 trading days.

Hold: open of day 0 to close of day 0.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Quant v4, confident tails (long and short) | 23 | -0.8% | -0.8% | 12.0% | -0.01 | -7.0% | 7% |
| Quant v4, top tail longs only | 1 | -0.5% | -0.5% | 0.5% | -1.00 | -0.5% | 0% |
| Quant v4, every event (sign) | 48 | +9.1% | +9.1% | 16.0% | +0.62 | -9.7% | 14% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 23 | -0.0% | -0.2% |
| Quant v4, top tail longs only | 1 | -0.5% | -1.4% |
| Quant v4, every event (sign) | 48 | +0.0% | -0.1% |

Hold: open of day 0 to close of day 1 (primary).

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Quant v4, confident tails (long and short) | 23 | +17.2% | +17.2% | 15.5% | +1.10 | -9.3% | 14% |
| Quant v4, top tail longs only | 1 | +1.0% | +1.0% | 1.6% | +0.63 | -0.5% | 1% |
| Quant v4, every event (sign) | 48 | +22.9% | +22.9% | 20.1% | +1.12 | -11.0% | 27% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 23 | +1.2% | +0.4% |
| Quant v4, top tail longs only | 1 | +1.0% | +0.9% |
| Quant v4, every event (sign) | 48 | +0.6% | +0.2% |

Hold: open of day 0 to close of day 5.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Quant v4, confident tails (long and short) | 23 | +18.1% | +18.1% | 18.8% | +0.98 | -12.0% | 33% |
| Quant v4, top tail longs only | 1 | +2.6% | +2.6% | 2.3% | +1.16 | -0.6% | 2% |
| Quant v4, every event (sign) | 48 | +33.7% | +33.7% | 22.7% | +1.39 | -14.6% | 63% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 23 | +1.4% | +1.0% |
| Quant v4, top tail longs only | 1 | +2.7% | +1.9% |
| Quant v4, every event (sign) | 48 | +0.7% | +0.6% |

Hold: open of day 0 to close of day 20.

| Portfolio | Trades | Total return | Annualized | Volatility | Sharpe | Max drawdown | Days invested |
|---|---|---|---|---|---|---|---|
| Equal-weight basket of the companies (buy and hold) | - | +18.7% | +18.7% | 13.7% | +1.31 | -10.7% | 100% |
| SPY | - | +23.3% | +23.3% | 12.6% | +1.73 | -8.4% | 100% |
| Quant v4, confident tails (long and short) | 23 | -18.2% | -18.2% | 21.8% | -0.81 | -31.9% | 76% |
| Quant v4, top tail longs only | 1 | +4.4% | +4.4% | 4.0% | +1.10 | -1.6% | 8% |
| Quant v4, every event (sign) | 48 | -7.7% | -7.7% | 15.0% | -0.46 | -16.7% | 97% |

| Per trade | Trades | Mean net return | Hedged vs basket, same days |
|---|---|---|---|
| Quant v4, confident tails (long and short) | 23 | -1.5% | +0.4% |
| Quant v4, top tail longs only | 1 | +4.4% | +3.3% |
| Quant v4, every event (sign) | 48 | -0.5% | +0.5% |

