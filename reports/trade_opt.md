# Trade optimization arm

Each rule changes one thing against the baseline (enter at the day-0 open, exit at the day-1 close) and runs once with settings fixed in config `trade_opt` before any result. Costs 5 bp each way; SPY hedge leg 1 bp each way; extended-hours entries add 10 bp. 'Vs basket per trade' is the trade's net return minus the equal-weight basket of the same companies over the same days, signed by side (hedged rules: the hedged return itself). Book: capital split across open positions, cash otherwise.

Minute bars: Alpaca SIP for 523 events (2016-24, 2026). After-hours entry at the VWAP of the first 1-minute bar starting at or after EDGAR acceptance + latency, never before the filing. Data check: SIP 9:30 bar open vs the daily open, median gap 0.00% over 477 events. 95% CI: bootstrap over trades, 2000 resamples, fixed seed.

### How much is priced before the filing posts

Share of the move from the prior close to the day-0 open already done at the first 1-minute bar at or after EDGAR acceptance. Companies put the release on the newswire first, so the market moves before the filing exists. Events with a gap of at least 1%.

| Release timing | Events | Median share done | Middle half |
|---|---|---|---|
| After the close | 202 | 62% | 22% to 94% |
| Before the open | 190 | 57% | 4% to 92% |

## LLM agent, 2023

Confident = |score| >= 0.5 and confidence >= 0.6. 2023 is before the model's training cutoff, so every agent row is an upper bound.

### Agent 2023, confident calls

22 calls.

Basket of the same companies, buy and hold: +36.8%, Sharpe +2.13, max drawdown -13.5%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 22 | +0.36% | -1.31% to +2.04% | +0.41 | 59% | +0.16% | +1.8% | +0.19 | -14.8% |
| E1 Enter at the day-0 close, only when the gap agrees | 16 | +0.80% | -0.38% to +2.03% | +1.27 | 62% | +0.63% | +13.1% | +1.25 | -4.5% |
| E2 Underreaction: gap under 1 vol in the call's direction | 10 | -0.93% | -3.39% to +1.51% | -0.70 | 40% | -1.27% | -9.6% | -0.49 | -17.9% |
| E3 After hours, 1 min after the filing | 22 | +0.02% | -2.36% to +2.17% | +0.01 | 55% | -0.18% | -5.1% | -0.08 | -23.4% |
| E3 After hours, 5 min after the filing | 22 | -0.01% | -2.34% to +2.08% | -0.01 | 55% | -0.21% | -4.9% | -0.10 | -22.5% |
| E3 After hours, 10 min after the filing (primary) | 22 | -0.24% | -2.61% to +2.03% | -0.21 | 50% | -0.44% | -8.7% | -0.29 | -24.3% |
| E3 After hours, 30 min after the filing | 22 | +0.15% | -2.14% to +2.35% | +0.12 | 50% | -0.05% | -3.8% | -0.08 | -19.2% |
| E3 After hours, 60 min after the filing | 22 | +0.17% | -2.20% to +2.63% | +0.14 | 59% | -0.03% | -4.2% | -0.09 | -19.1% |
| E4 Enter 30 min after the open (bar VWAP) | 22 | -0.01% | -1.43% to +1.41% | -0.02 | 50% | -0.21% | -3.8% | -0.11 | -13.3% |
| X1 SPY-hedged, hold to day 0 | 22 | -0.34% | -1.61% to +0.89% | -0.53 | 45% | -0.34% | -10.7% | -0.79 | -19.2% |
| X1 SPY-hedged, hold to day 1 | 22 | +0.36% | -1.17% to +1.82% | +0.46 | 59% | +0.36% | +2.1% | +0.20 | -14.0% |
| X1 SPY-hedged, hold to day 5 | 22 | +0.66% | -1.60% to +3.60% | +0.49 | 45% | +0.66% | +8.8% | +0.47 | -14.4% |
| X1 SPY-hedged, hold to day 20 | 22 | -0.54% | -3.65% to +2.26% | -0.36 | 55% | -0.54% | -16.1% | -0.75 | -25.6% |
| Hold to day 20, unhedged (reference) | 22 | +0.93% | -3.38% to +4.55% | +0.46 | 64% | -0.38% | -6.0% | -0.11 | -26.5% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 22 | -0.01% | -1.95% to +2.17% | -0.01 | 45% | -0.08% | -2.1% | -0.02 | -15.3% |
| X3 Trailing stop 2 vol, max 20 days | 22 | +0.95% | -1.77% to +3.96% | +0.63 | 45% | +0.16% | +26.7% | +1.08 | -13.5% |
| X4 Fade: out at day 1 unless up, else day 20 | 22 | +1.06% | -1.27% to +3.86% | +0.77 | 50% | -0.32% | +16.0% | +0.70 | -19.0% |
| S1 Sized by vol and conviction (baseline timing) | 22 | +0.36% | -1.36% to +2.00% | +0.41 | 59% | +0.16% | +0.4% | +0.11 | -16.3% |

### Agent 2023, every event (sign)

48 calls.

Basket of the same companies, buy and hold: +36.8%, Sharpe +2.13, max drawdown -13.5%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 48 | +0.13% | -0.91% to +1.20% | +0.23 | 52% | -0.25% | +2.5% | +0.22 | -19.0% |
| E1 Enter at the day-0 close, only when the gap agrees | 31 | +0.42% | -0.32% to +1.18% | +1.06 | 52% | +0.30% | +8.2% | +0.77 | -7.3% |
| E2 Underreaction: gap under 1 vol in the call's direction | 27 | +0.02% | -1.29% to +1.38% | +0.03 | 48% | -0.56% | +0.1% | +0.11 | -15.7% |
| E3 After hours, 1 min after the filing | 48 | -0.24% | -1.55% to +1.11% | -0.35 | 50% | -0.62% | -6.0% | -0.12 | -26.5% |
| E3 After hours, 5 min after the filing | 48 | -0.24% | -1.50% to +0.98% | -0.36 | 52% | -0.61% | -5.9% | -0.15 | -23.0% |
| E3 After hours, 10 min after the filing (primary) | 48 | -0.18% | -1.53% to +1.11% | -0.28 | 52% | -0.56% | -7.4% | -0.21 | -26.2% |
| E3 After hours, 30 min after the filing | 48 | +0.07% | -1.22% to +1.30% | +0.10 | 50% | -0.31% | +2.0% | +0.20 | -20.6% |
| E3 After hours, 60 min after the filing | 48 | +0.24% | -1.07% to +1.53% | +0.36 | 56% | -0.13% | +7.2% | +0.42 | -21.6% |
| E4 Enter 30 min after the open (bar VWAP) | 48 | -0.14% | -1.00% to +0.71% | -0.31 | 54% | -0.51% | -3.3% | -0.07 | -16.9% |
| X1 SPY-hedged, hold to day 0 | 48 | -0.38% | -1.22% to +0.40% | -0.94 | 48% | -0.38% | -16.6% | -1.00 | -26.7% |
| X1 SPY-hedged, hold to day 1 | 48 | -0.10% | -1.02% to +0.91% | -0.19 | 52% | -0.10% | -3.0% | -0.05 | -16.0% |
| X1 SPY-hedged, hold to day 5 | 48 | +0.22% | -1.21% to +1.81% | +0.28 | 44% | +0.22% | +11.0% | +0.54 | -21.4% |
| X1 SPY-hedged, hold to day 20 | 48 | -0.52% | -2.35% to +1.38% | -0.54 | 48% | -0.52% | -3.1% | -0.15 | -12.4% |
| Hold to day 20, unhedged (reference) | 48 | +0.58% | -1.54% to +2.68% | +0.52 | 56% | -0.84% | +6.3% | +0.43 | -15.8% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 48 | +0.00% | -1.17% to +1.17% | +0.00 | 44% | -0.07% | -10.7% | -0.46 | -19.1% |
| X3 Trailing stop 2 vol, max 20 days | 48 | +0.41% | -1.01% to +2.01% | +0.51 | 38% | -0.04% | +10.2% | +0.52 | -18.4% |
| X4 Fade: out at day 1 unless up, else day 20 | 48 | +0.90% | -0.73% to +2.61% | +1.06 | 46% | -0.32% | +21.2% | +0.90 | -18.3% |
| S1 Sized by vol and conviction (baseline timing) | 48 | +0.13% | -0.88% to +1.11% | +0.23 | 52% | -0.25% | -0.1% | +0.09 | -15.8% |

## LLM agent, 2024

Confident = |score| >= 0.5 and confidence >= 0.6. 2024 is before the model's training cutoff, so every agent row is an upper bound.

### Agent 2024, confident calls

12 calls.

Basket of the same companies, buy and hold: +18.7%, Sharpe +1.31, max drawdown -10.7%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 12 | +0.39% | -1.28% to +2.37% | +0.39 | 42% | +0.33% | +3.3% | +0.30 | -9.4% |
| E1 Enter at the day-0 close, only when the gap agrees | 9 | +0.14% | -1.43% to +1.59% | +0.17 | 56% | +0.12% | +0.8% | +0.16 | -7.7% |
| E2 Underreaction: gap under 1 vol in the call's direction | 6 | -0.47% | -2.67% to +2.39% | -0.32 | 33% | +0.29% | -3.1% | -0.24 | -7.6% |
| E3 After hours, 1 min after the filing | 12 | -0.18% | -3.26% to +2.59% | -0.12 | 50% | -0.24% | -6.2% | -0.34 | -16.8% |
| E3 After hours, 5 min after the filing | 12 | +0.14% | -2.30% to +2.76% | +0.10 | 50% | +0.08% | -2.4% | -0.10 | -14.4% |
| E3 After hours, 10 min after the filing (primary) | 12 | +0.06% | -2.47% to +2.53% | +0.05 | 50% | +0.00% | -2.6% | -0.11 | -14.5% |
| E3 After hours, 30 min after the filing | 12 | +0.11% | -1.99% to +1.92% | +0.10 | 50% | +0.05% | -0.6% | +0.03 | -10.0% |
| E3 After hours, 60 min after the filing | 12 | +0.34% | -1.68% to +2.30% | +0.32 | 58% | +0.29% | +3.7% | +0.32 | -8.1% |
| E4 Enter 30 min after the open (bar VWAP) | 12 | +0.60% | -0.87% to +2.22% | +0.72 | 42% | +0.54% | +7.0% | +0.56 | -6.5% |
| X1 SPY-hedged, hold to day 0 | 12 | +0.29% | -0.67% to +1.38% | +0.49 | 42% | +0.29% | +3.8% | +0.60 | -3.0% |
| X1 SPY-hedged, hold to day 1 | 12 | +0.23% | -1.28% to +1.92% | +0.26 | 33% | +0.23% | +2.1% | +0.24 | -8.2% |
| X1 SPY-hedged, hold to day 5 | 12 | -0.19% | -2.23% to +1.97% | -0.16 | 58% | -0.19% | -6.2% | -0.36 | -11.9% |
| X1 SPY-hedged, hold to day 20 | 12 | +1.63% | -1.64% to +5.38% | +0.86 | 58% | +1.63% | +16.6% | +0.77 | -15.9% |
| Hold to day 20, unhedged (reference) | 12 | +3.50% | -0.33% to +7.12% | +1.78 | 67% | +1.86% | +34.6% | +1.25 | -19.1% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 12 | +0.31% | -2.16% to +3.07% | +0.22 | 42% | -0.49% | +4.3% | +0.34 | -9.6% |
| X3 Trailing stop 2 vol, max 20 days | 12 | +0.15% | -2.00% to +2.55% | +0.12 | 33% | -1.07% | +0.6% | +0.12 | -10.1% |
| X4 Fade: out at day 1 unless up, else day 20 | 12 | +1.00% | -1.15% to +3.62% | +0.80 | 33% | +0.68% | +5.5% | +0.37 | -10.4% |
| S1 Sized by vol and conviction (baseline timing) | 12 | +0.39% | -1.37% to +2.55% | +0.39 | 42% | +0.33% | +3.3% | +0.30 | -9.4% |

### Agent 2024, every event (sign)

47 calls.

Basket of the same companies, buy and hold: +18.7%, Sharpe +1.31, max drawdown -10.7%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 47 | +0.09% | -0.82% to +1.00% | +0.19 | 51% | -0.21% | +2.3% | +0.22 | -22.2% |
| E1 Enter at the day-0 close, only when the gap agrees | 31 | +0.10% | -0.60% to +0.72% | +0.30 | 52% | +0.09% | +2.1% | +0.26 | -8.6% |
| E2 Underreaction: gap under 1 vol in the call's direction | 24 | -0.24% | -1.36% to +0.96% | -0.39 | 46% | -0.34% | -5.7% | -0.36 | -14.9% |
| E3 After hours, 1 min after the filing | 47 | -0.12% | -1.43% to +1.19% | -0.19 | 55% | -0.42% | +0.5% | +0.14 | -24.1% |
| E3 After hours, 5 min after the filing | 47 | +0.05% | -1.19% to +1.35% | +0.09 | 57% | -0.25% | +2.2% | +0.21 | -20.4% |
| E3 After hours, 10 min after the filing (primary) | 47 | -0.15% | -1.26% to +1.00% | -0.26 | 49% | -0.45% | -4.1% | -0.09 | -21.8% |
| E3 After hours, 30 min after the filing | 47 | -0.13% | -1.27% to +0.92% | -0.23 | 49% | -0.43% | -3.2% | -0.04 | -24.7% |
| E3 After hours, 60 min after the filing | 47 | +0.17% | -0.92% to +1.19% | +0.30 | 53% | -0.13% | +6.8% | +0.41 | -23.6% |
| E4 Enter 30 min after the open (bar VWAP) | 47 | +0.19% | -0.49% to +0.92% | +0.51 | 45% | -0.11% | +7.9% | +0.57 | -9.9% |
| X1 SPY-hedged, hold to day 0 | 47 | -0.25% | -0.94% to +0.41% | -0.70 | 43% | -0.25% | -6.2% | -0.35 | -21.7% |
| X1 SPY-hedged, hold to day 1 | 47 | -0.04% | -0.85% to +0.82% | -0.10 | 40% | -0.04% | -2.5% | -0.04 | -23.0% |
| X1 SPY-hedged, hold to day 5 | 47 | -0.07% | -1.04% to +0.92% | -0.14 | 47% | -0.07% | -11.4% | -0.47 | -20.6% |
| X1 SPY-hedged, hold to day 20 | 47 | -0.08% | -1.83% to +1.57% | -0.10 | 55% | -0.08% | -7.0% | -0.45 | -11.5% |
| Hold to day 20, unhedged (reference) | 47 | +1.67% | -0.04% to +3.37% | +1.89 | 62% | -0.31% | +5.5% | +0.42 | -13.4% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 47 | -0.11% | -1.16% to +1.00% | -0.19 | 40% | -0.71% | -12.0% | -0.59 | -22.5% |
| X3 Trailing stop 2 vol, max 20 days | 47 | -0.41% | -1.35% to +0.55% | -0.81 | 38% | -0.95% | -14.7% | -0.74 | -23.5% |
| X4 Fade: out at day 1 unless up, else day 20 | 47 | -0.21% | -1.52% to +1.18% | -0.30 | 32% | -0.63% | -14.0% | -0.70 | -22.4% |
| S1 Sized by vol and conviction (baseline timing) | 47 | +0.09% | -0.76% to +1.02% | +0.19 | 51% | -0.21% | +7.0% | +0.50 | -15.0% |

## LLM agent, 2026

Confident = |score| >= 0.5 and confidence >= 0.6. 2026 is after the model's training cutoff: the clean test. January releases sit at the training-data cutoff. Events whose 60-day vol lookback would reach the sealed 2025 have no vol, so the vol-based rules (E2, X2, X3, S1) skip them.

### Agent 2026, confident calls

20 calls.

Basket of the same companies, buy and hold: +11.6%, Sharpe +0.97, max drawdown -10.1%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 20 | +1.32% | -0.22% to +2.94% | +1.62 | 55% | +0.83% | +15.8% | +1.31 | -8.8% |
| E1 Enter at the day-0 close, only when the gap agrees | 10 | +0.30% | -1.00% to +1.67% | +0.40 | 50% | +0.14% | +1.6% | +0.34 | -4.0% |
| E2 Underreaction: gap under 1 vol in the call's direction | 8 | +2.19% | +0.06% to +4.43% | +1.79 | 62% | +1.69% | +12.6% | +1.61 | -3.9% |
| E3 After hours, 1 min after the filing | 20 | +0.96% | -1.79% to +3.90% | +0.64 | 55% | +0.47% | -0.8% | +0.09 | -15.6% |
| E3 After hours, 5 min after the filing | 20 | +1.33% | -1.27% to +4.10% | +0.93 | 60% | +0.84% | +8.2% | +0.51 | -13.9% |
| E3 After hours, 10 min after the filing (primary) | 20 | +1.67% | -0.73% to +4.45% | +1.22 | 65% | +1.18% | +14.8% | +0.79 | -14.7% |
| E3 After hours, 30 min after the filing | 20 | +1.67% | -0.57% to +3.98% | +1.39 | 55% | +1.18% | +14.2% | +0.91 | -10.7% |
| E3 After hours, 60 min after the filing | 20 | +1.86% | -0.29% to +4.29% | +1.52 | 50% | +1.36% | +15.8% | +1.00 | -10.4% |
| E4 Enter 30 min after the open (bar VWAP) | 20 | +1.09% | -0.02% to +2.20% | +1.84 | 60% | +0.60% | +14.6% | +1.61 | -6.1% |
| X1 SPY-hedged, hold to day 0 | 20 | +0.54% | -0.54% to +1.57% | +0.93 | 55% | +0.54% | +8.3% | +0.89 | -8.6% |
| X1 SPY-hedged, hold to day 1 | 20 | +1.15% | -0.31% to +2.62% | +1.50 | 50% | +1.15% | +15.8% | +1.36 | -8.2% |
| X1 SPY-hedged, hold to day 5 | 20 | +2.07% | -0.19% to +4.54% | +1.70 | 60% | +2.07% | +30.6% | +1.71 | -10.9% |
| X1 SPY-hedged, hold to day 20 | 20 | +1.34% | -1.97% to +4.64% | +0.77 | 55% | +1.34% | +37.5% | +1.60 | -15.4% |
| Hold to day 20, unhedged (reference) | 20 | +3.99% | +1.05% to +7.03% | +2.52 | 60% | +1.47% | +53.1% | +1.80 | -12.9% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 17 | +1.52% | -0.82% to +3.64% | +1.29 | 59% | +0.06% | +12.0% | +0.92 | -12.8% |
| X3 Trailing stop 2 vol, max 20 days | 17 | +1.11% | -1.08% to +3.65% | +0.90 | 41% | -0.50% | +11.4% | +0.77 | -7.6% |
| X4 Fade: out at day 1 unless up, else day 20 | 20 | +2.77% | -0.00% to +5.81% | +1.79 | 45% | +0.97% | +41.5% | +1.71 | -12.9% |
| S1 Sized by vol and conviction (baseline timing) | 17 | +1.58% | +0.03% to +3.16% | +1.87 | 59% | +0.87% | +13.9% | +1.57 | -4.2% |

### Agent 2026, every event (sign)

42 calls.

Basket of the same companies, buy and hold: +11.6%, Sharpe +0.97, max drawdown -10.1%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 42 | +0.78% | -0.41% to +1.96% | +1.23 | 50% | +0.47% | +20.1% | +1.08 | -19.8% |
| E1 Enter at the day-0 close, only when the gap agrees | 17 | -0.62% | -1.73% to +0.48% | -1.04 | 35% | -0.53% | -8.9% | -1.14 | -12.3% |
| E2 Underreaction: gap under 1 vol in the call's direction | 19 | +1.87% | -0.05% to +3.83% | +1.79 | 63% | +1.34% | +34.5% | +2.01 | -10.1% |
| E3 After hours, 1 min after the filing | 42 | -0.16% | -1.88% to +1.53% | -0.19 | 45% | -0.47% | -23.2% | -0.85 | -26.6% |
| E3 After hours, 5 min after the filing | 42 | +0.01% | -1.59% to +1.66% | +0.01 | 52% | -0.30% | -15.7% | -0.51 | -23.9% |
| E3 After hours, 10 min after the filing (primary) | 42 | +0.25% | -1.34% to +1.87% | +0.30 | 52% | -0.06% | -9.5% | -0.23 | -24.1% |
| E3 After hours, 30 min after the filing | 42 | +0.36% | -1.13% to +1.94% | +0.46 | 45% | +0.05% | -8.0% | -0.22 | -23.4% |
| E3 After hours, 60 min after the filing | 42 | +0.63% | -0.82% to +2.18% | +0.81 | 43% | +0.32% | -2.1% | +0.03 | -20.2% |
| E4 Enter 30 min after the open (bar VWAP) | 42 | +0.54% | -0.45% to +1.47% | +1.05 | 62% | +0.23% | +14.2% | +0.94 | -19.5% |
| X1 SPY-hedged, hold to day 0 | 42 | +0.49% | -0.36% to +1.36% | +1.09 | 57% | +0.49% | +10.3% | +0.70 | -14.2% |
| X1 SPY-hedged, hold to day 1 | 42 | +0.59% | -0.57% to +1.83% | +0.95 | 48% | +0.59% | +18.0% | +1.01 | -18.2% |
| X1 SPY-hedged, hold to day 5 | 42 | -0.00% | -1.52% to +1.60% | -0.00 | 45% | -0.00% | -4.2% | -0.10 | -11.7% |
| X1 SPY-hedged, hold to day 20 | 42 | +0.99% | -1.15% to +3.08% | +0.89 | 55% | +0.99% | +14.8% | +0.88 | -11.7% |
| Hold to day 20, unhedged (reference) | 42 | +2.57% | +0.34% to +4.65% | +2.35 | 55% | +1.46% | +28.5% | +1.52 | -10.3% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 32 | +1.24% | -0.37% to +2.91% | +1.46 | 53% | +0.14% | +18.8% | +1.20 | -8.8% |
| X3 Trailing stop 2 vol, max 20 days | 32 | +0.02% | -1.39% to +1.64% | +0.03 | 31% | -0.94% | -4.2% | -0.13 | -10.9% |
| X4 Fade: out at day 1 unless up, else day 20 | 42 | +1.99% | +0.08% to +4.03% | +1.96 | 38% | +1.02% | +22.7% | +1.39 | -10.3% |
| S1 Sized by vol and conviction (baseline timing) | 32 | +0.94% | -0.55% to +2.43% | +1.20 | 53% | +0.50% | +16.9% | +1.46 | -10.8% |

## Quant v4, no LLM (each rule on a larger sample)

No conviction score: S1 sizes by vol only. Quant v4 is fit on 2016-19, so those years are in-sample for the signal (not for the trade rules).

### Quant v4 confident tails, 2016-19

80 calls.

Basket of the same companies, buy and hold: +111.0%, Sharpe +1.24, max drawdown -23.3%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 80 | +0.29% | -0.37% to +1.01% | +0.81 | 50% | -0.08% | +18.3% | +0.44 | -16.8% |
| E1 Enter at the day-0 close, only when the gap agrees | 64 | +0.40% | -0.05% to +0.87% | +1.73 | 58% | +0.26% | +23.0% | +0.78 | -7.6% |
| E2 Underreaction: gap under 1 vol in the call's direction | 34 | +0.06% | -0.99% to +1.18% | +0.10 | 44% | -0.11% | -0.1% | +0.04 | -16.5% |
| E3 After hours, 1 min after the filing | 80 | +0.80% | -0.07% to +1.67% | +1.76 | 56% | +0.43% | +54.2% | +0.92 | -10.8% |
| E3 After hours, 5 min after the filing | 80 | +0.61% | -0.21% to +1.41% | +1.49 | 54% | +0.24% | +41.0% | +0.81 | -12.0% |
| E3 After hours, 10 min after the filing (primary) | 80 | +0.59% | -0.22% to +1.41% | +1.43 | 52% | +0.22% | +36.4% | +0.74 | -11.5% |
| E3 After hours, 30 min after the filing | 80 | +0.46% | -0.27% to +1.23% | +1.19 | 57% | +0.09% | +26.2% | +0.59 | -13.4% |
| E3 After hours, 60 min after the filing | 80 | +0.36% | -0.32% to +1.10% | +0.96 | 54% | -0.01% | +20.7% | +0.48 | -13.3% |
| E4 Enter 30 min after the open (bar VWAP) | 80 | +0.35% | -0.22% to +0.93% | +1.17 | 51% | -0.02% | +23.2% | +0.59 | -11.5% |
| X1 SPY-hedged, hold to day 0 | 80 | -0.05% | -0.48% to +0.37% | -0.22 | 48% | -0.05% | -5.3% | -0.13 | -21.0% |
| X1 SPY-hedged, hold to day 1 | 80 | +0.15% | -0.43% to +0.74% | +0.53 | 49% | +0.15% | +8.4% | +0.27 | -15.9% |
| X1 SPY-hedged, hold to day 5 | 80 | +0.14% | -0.56% to +0.88% | +0.38 | 48% | +0.14% | -8.1% | -0.14 | -25.3% |
| X1 SPY-hedged, hold to day 20 | 80 | +0.28% | -0.80% to +1.40% | +0.48 | 54% | +0.28% | -16.8% | -0.33 | -29.4% |
| Hold to day 20, unhedged (reference) | 80 | +0.25% | -1.05% to +1.52% | +0.37 | 48% | +0.02% | -12.0% | -0.14 | -30.1% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 80 | -0.09% | -0.86% to +0.70% | -0.21 | 45% | -0.38% | -11.6% | -0.19 | -31.4% |
| X3 Trailing stop 2 vol, max 20 days | 80 | +0.43% | -0.50% to +1.40% | +0.91 | 42% | -0.02% | +22.6% | +0.46 | -30.8% |
| X4 Fade: out at day 1 unless up, else day 20 | 80 | +0.02% | -1.05% to +1.19% | +0.04 | 31% | -0.20% | -10.7% | -0.11 | -24.0% |
| S1 Sized by vol and conviction (baseline timing) | 80 | +0.29% | -0.45% to +1.00% | +0.81 | 50% | -0.08% | +15.4% | +0.41 | -14.2% |

### Quant v4 confident tails, 2020-24

117 calls.

Basket of the same companies, buy and hold: +81.2%, Sharpe +0.59, max drawdown -40.9%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 117 | -0.02% | -0.81% to +0.75% | -0.06 | 48% | +0.04% | -13.6% | -0.05 | -35.3% |
| E1 Enter at the day-0 close, only when the gap agrees | 72 | -0.01% | -0.60% to +0.56% | -0.03 | 46% | +0.14% | -2.0% | +0.00 | -17.8% |
| E2 Underreaction: gap under 1 vol in the call's direction | 72 | -0.41% | -1.36% to +0.48% | -0.84 | 46% | -0.01% | -28.0% | -0.30 | -40.6% |
| E3 After hours, 1 min after the filing | 117 | -0.14% | -1.07% to +0.81% | -0.30 | 47% | -0.08% | -19.7% | -0.09 | -38.9% |
| E3 After hours, 5 min after the filing | 117 | -0.27% | -1.12% to +0.62% | -0.60 | 48% | -0.21% | -29.2% | -0.23 | -42.0% |
| E3 After hours, 10 min after the filing (primary) | 117 | -0.23% | -1.09% to +0.64% | -0.52 | 49% | -0.17% | -26.9% | -0.21 | -41.1% |
| E3 After hours, 30 min after the filing | 117 | -0.11% | -0.90% to +0.68% | -0.26 | 50% | -0.04% | -17.8% | -0.13 | -38.4% |
| E3 After hours, 60 min after the filing | 117 | -0.10% | -0.84% to +0.60% | -0.27 | 49% | -0.04% | -16.9% | -0.13 | -30.9% |
| E4 Enter 30 min after the open (bar VWAP) | 117 | -0.07% | -0.68% to +0.56% | -0.22 | 50% | -0.01% | -10.7% | -0.07 | -34.8% |
| X1 SPY-hedged, hold to day 0 | 117 | +0.11% | -0.50% to +0.71% | +0.34 | 50% | +0.11% | +6.2% | +0.15 | -21.6% |
| X1 SPY-hedged, hold to day 1 | 117 | +0.14% | -0.51% to +0.86% | +0.39 | 50% | +0.14% | +4.1% | +0.13 | -26.7% |
| X1 SPY-hedged, hold to day 5 | 117 | +0.24% | -0.67% to +1.14% | +0.51 | 48% | +0.24% | +15.3% | +0.24 | -32.2% |
| X1 SPY-hedged, hold to day 20 | 117 | -1.14% | -2.60% to +0.34% | -1.51 | 43% | -1.14% | -39.0% | -0.28 | -58.1% |
| Hold to day 20, unhedged (reference) | 117 | -2.02% | -3.86% to -0.39% | -2.28 | 39% | -1.01% | -49.0% | -0.32 | -61.5% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 117 | -0.46% | -1.47% to +0.61% | -0.84 | 36% | +0.14% | -40.5% | -0.34 | -52.4% |
| X3 Trailing stop 2 vol, max 20 days | 117 | -0.56% | -1.39% to +0.31% | -1.28 | 35% | -0.22% | -40.4% | -0.33 | -43.5% |
| X4 Fade: out at day 1 unless up, else day 20 | 117 | -0.93% | -2.27% to +0.52% | -1.31 | 26% | -0.37% | -60.0% | -0.47 | -67.6% |
| S1 Sized by vol and conviction (baseline timing) | 117 | -0.02% | -0.78% to +0.78% | -0.06 | 48% | +0.04% | -3.4% | +0.00 | -25.0% |

### Quant v4 every event (sign), 2016-19

198 calls.

Basket of the same companies, buy and hold: +111.0%, Sharpe +1.24, max drawdown -23.3%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 198 | +0.09% | -0.32% to +0.49% | +0.41 | 47% | -0.16% | +24.1% | +0.45 | -20.5% |
| E1 Enter at the day-0 close, only when the gap agrees | 130 | +0.21% | -0.11% to +0.50% | +1.35 | 51% | +0.07% | +25.1% | +0.72 | -10.1% |
| E2 Underreaction: gap under 1 vol in the call's direction | 103 | +0.13% | -0.43% to +0.71% | +0.46 | 50% | +0.00% | +6.8% | +0.20 | -13.0% |
| E3 After hours, 1 min after the filing | 198 | +0.42% | -0.07% to +0.94% | +1.61 | 53% | +0.17% | +88.1% | +0.99 | -13.3% |
| E3 After hours, 5 min after the filing | 198 | +0.28% | -0.17% to +0.75% | +1.14 | 52% | +0.03% | +62.8% | +0.82 | -15.2% |
| E3 After hours, 10 min after the filing (primary) | 198 | +0.29% | -0.18% to +0.74% | +1.22 | 51% | +0.05% | +60.2% | +0.80 | -16.5% |
| E3 After hours, 30 min after the filing | 198 | +0.27% | -0.19% to +0.71% | +1.17 | 54% | +0.03% | +59.8% | +0.82 | -12.9% |
| E3 After hours, 60 min after the filing | 198 | +0.27% | -0.16% to +0.71% | +1.22 | 53% | +0.02% | +61.5% | +0.87 | -10.3% |
| E4 Enter 30 min after the open (bar VWAP) | 198 | +0.21% | -0.15% to +0.56% | +1.15 | 51% | -0.04% | +37.1% | +0.70 | -12.5% |
| X1 SPY-hedged, hold to day 0 | 198 | -0.06% | -0.32% to +0.20% | -0.44 | 46% | -0.06% | -3.2% | -0.02 | -23.9% |
| X1 SPY-hedged, hold to day 1 | 198 | -0.01% | -0.34% to +0.31% | -0.06 | 44% | -0.01% | +7.7% | +0.21 | -24.1% |
| X1 SPY-hedged, hold to day 5 | 198 | -0.03% | -0.46% to +0.40% | -0.14 | 46% | -0.03% | -4.0% | -0.01 | -29.6% |
| X1 SPY-hedged, hold to day 20 | 198 | +0.32% | -0.27% to +0.94% | +1.00 | 52% | +0.32% | -8.2% | -0.17 | -18.8% |
| Hold to day 20, unhedged (reference) | 198 | +0.43% | -0.35% to +1.23% | +1.07 | 48% | -0.07% | -6.2% | -0.04 | -17.8% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 198 | -0.23% | -0.72% to +0.26% | -0.93 | 41% | -0.40% | -33.0% | -0.62 | -44.8% |
| X3 Trailing stop 2 vol, max 20 days | 198 | -0.02% | -0.55% to +0.55% | -0.08 | 36% | -0.41% | +3.0% | +0.12 | -39.9% |
| X4 Fade: out at day 1 unless up, else day 20 | 198 | -0.02% | -0.68% to +0.67% | -0.07 | 30% | -0.32% | +7.8% | +0.20 | -17.6% |
| S1 Sized by vol and conviction (baseline timing) | 198 | +0.09% | -0.32% to +0.48% | +0.41 | 47% | -0.16% | +22.6% | +0.46 | -17.9% |

### Quant v4 every event (sign), 2020-24

239 calls.

Basket of the same companies, buy and hold: +81.2%, Sharpe +0.59, max drawdown -40.9%.

| Rule | Trades | Mean net per trade | 95% CI of the mean | t | Hit rate | Vs basket per trade | Book return | Book Sharpe | Book max drawdown |
|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | 239 | +0.04% | -0.40% to +0.53% | +0.15 | 51% | +0.08% | -9.5% | +0.03 | -36.4% |
| E1 Enter at the day-0 close, only when the gap agrees | 134 | +0.09% | -0.32% to +0.46% | +0.44 | 48% | +0.27% | +2.0% | +0.09 | -14.5% |
| E2 Underreaction: gap under 1 vol in the call's direction | 156 | -0.30% | -0.87% to +0.28% | -1.02 | 47% | -0.00% | -38.6% | -0.38 | -53.4% |
| E3 After hours, 1 min after the filing | 239 | -0.11% | -0.72% to +0.52% | -0.36 | 49% | -0.07% | -29.4% | -0.13 | -51.5% |
| E3 After hours, 5 min after the filing | 239 | -0.18% | -0.76% to +0.41% | -0.60 | 49% | -0.14% | -36.8% | -0.24 | -50.3% |
| E3 After hours, 10 min after the filing (primary) | 239 | -0.17% | -0.74% to +0.41% | -0.58 | 49% | -0.13% | -36.6% | -0.24 | -47.0% |
| E3 After hours, 30 min after the filing | 239 | -0.07% | -0.61% to +0.48% | -0.26 | 49% | -0.03% | -22.7% | -0.10 | -43.5% |
| E3 After hours, 60 min after the filing | 239 | -0.17% | -0.71% to +0.36% | -0.64 | 50% | -0.13% | -28.4% | -0.18 | -39.5% |
| E4 Enter 30 min after the open (bar VWAP) | 239 | +0.01% | -0.38% to +0.41% | +0.06 | 51% | +0.05% | -3.9% | +0.05 | -27.9% |
| X1 SPY-hedged, hold to day 0 | 239 | +0.05% | -0.30% to +0.40% | +0.25 | 49% | +0.05% | +0.7% | +0.09 | -35.6% |
| X1 SPY-hedged, hold to day 1 | 239 | +0.16% | -0.28% to +0.60% | +0.70 | 51% | +0.16% | +6.1% | +0.16 | -32.7% |
| X1 SPY-hedged, hold to day 5 | 239 | +0.14% | -0.44% to +0.73% | +0.48 | 51% | +0.14% | +32.0% | +0.35 | -33.2% |
| X1 SPY-hedged, hold to day 20 | 239 | -0.23% | -1.14% to +0.66% | -0.51 | 50% | -0.23% | -8.0% | -0.01 | -26.0% |
| Hold to day 20, unhedged (reference) | 239 | -0.45% | -1.51% to +0.68% | -0.80 | 49% | -0.22% | -22.9% | -0.12 | -42.4% |
| X2 Stop 2 vol / target 3 vol, max 20 days | 239 | -0.32% | -1.01% to +0.34% | -0.90 | 40% | +0.02% | -53.5% | -0.44 | -60.2% |
| X3 Trailing stop 2 vol, max 20 days | 239 | -0.41% | -1.05% to +0.21% | -1.32 | 38% | -0.24% | -45.8% | -0.34 | -53.7% |
| X4 Fade: out at day 1 unless up, else day 20 | 239 | -0.42% | -1.36% to +0.45% | -0.93 | 32% | -0.14% | -28.0% | -0.09 | -50.4% |
| S1 Sized by vol and conviction (baseline timing) | 239 | +0.04% | -0.44% to +0.53% | +0.15 | 51% | +0.08% | +7.2% | +0.17 | -19.9% |

## Consistency across periods

Book Sharpe of each rule in each period; 'Beats baseline' counts the periods where it is above the baseline's Sharpe. Agent: 2024 halves. Quant v4 every event: each year. A rule that only wins in one period is noise.

| Rule | Agent conf. 2024 H1 | Agent conf. 2024 H2 | Agent all 2024 H1 | Agent all 2024 H2 | Quant 2016 | Quant 2017 | Quant 2018 | Quant 2019 | Quant 2020 | Quant 2021 | Quant 2022 | Quant 2023 | Quant 2024 | Beats baseline |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | +1.07 | -0.42 | -0.94 | +1.54 | -0.90 | +0.95 | +0.09 | +1.65 | -0.52 | -0.74 | +0.70 | -0.65 | +1.12 | - |
| E1 Enter at the day-0 close, only when the gap agrees | +2.74 | -2.23 | +2.48 | -1.30 | +0.76 | +0.28 | +0.21 | +1.65 | -0.62 | -0.72 | +1.25 | -0.75 | +1.26 | 7 of 13 |
| E2 Underreaction: gap under 1 vol in the call's direction | -0.29 | -0.20 | -1.58 | +0.82 | -0.48 | +0.68 | +0.56 | +0.23 | -0.74 | -1.77 | -0.50 | +0.10 | +0.89 | 4 of 13 |
| E3 After hours, 1 min after the filing | +0.87 | -1.30 | -1.09 | +1.38 | -0.34 | +0.90 | +1.35 | +1.61 | -0.76 | -1.28 | +0.54 | -0.69 | +1.05 | 2 of 13 |
| E3 After hours, 5 min after the filing | +1.06 | -1.06 | -0.96 | +1.34 | -0.61 | +0.60 | +1.04 | +1.88 | -0.94 | -1.25 | +0.53 | -0.76 | +0.81 | 3 of 13 |
| E3 After hours, 10 min after the filing (primary) | +0.88 | -1.03 | -1.13 | +1.01 | -0.75 | +0.70 | +0.97 | +1.97 | -0.75 | -1.09 | +0.65 | -0.95 | +0.60 | 3 of 13 |
| E3 After hours, 30 min after the filing | +0.83 | -0.63 | -1.51 | +1.71 | -0.52 | +0.72 | +0.92 | +1.98 | -1.19 | -0.72 | +1.48 | -1.10 | +1.00 | 6 of 13 |
| E3 After hours, 60 min after the filing | +0.76 | -0.02 | -1.27 | +2.16 | -0.32 | +0.96 | +1.04 | +1.65 | -1.05 | +0.09 | +1.05 | -1.33 | +0.73 | 7 of 13 |
| E4 Enter 30 min after the open (bar VWAP) | +0.94 | +0.26 | +0.70 | +0.45 | -0.70 | +0.92 | +0.86 | +1.45 | -0.40 | -0.65 | +1.25 | -0.78 | +0.88 | 7 of 13 |
| X1 SPY-hedged, hold to day 0 | +0.76 | +0.38 | -2.32 | +2.23 | -1.45 | +0.39 | -0.38 | +1.54 | -1.76 | -0.63 | +0.88 | +0.91 | +0.66 | 5 of 13 |
| X1 SPY-hedged, hold to day 1 | +0.85 | -0.43 | -1.30 | +1.47 | -0.87 | +0.45 | -0.73 | +1.90 | -1.01 | -0.50 | +1.07 | -0.19 | +1.09 | 5 of 13 |
| X1 SPY-hedged, hold to day 5 | +0.27 | -0.01 | -0.69 | +0.54 | -0.32 | +0.09 | -1.26 | +1.62 | +0.09 | -0.75 | +1.40 | -1.17 | +1.68 | 6 of 13 |
| X1 SPY-hedged, hold to day 20 | -0.25 | +1.84 | -0.94 | +0.67 | -0.31 | -1.11 | +0.03 | +1.32 | -0.30 | -0.13 | +0.97 | +0.24 | +0.29 | 7 of 13 |
| Hold to day 20, unhedged (reference) | +0.22 | +2.45 | -0.11 | +1.20 | -0.47 | -0.66 | +0.33 | +1.01 | +0.20 | -0.52 | +0.87 | -0.51 | -0.46 | 8 of 13 |
| X2 Stop 2 vol / target 3 vol, max 20 days | +1.05 | -0.36 | -1.41 | +0.23 | -0.13 | -1.10 | -1.92 | +0.24 | -0.26 | +0.29 | +0.44 | -2.22 | -0.67 | 4 of 13 |
| X3 Trailing stop 2 vol, max 20 days | +0.35 | +0.60 | -1.26 | +0.43 | +0.17 | -0.39 | -1.50 | +2.05 | -0.47 | +0.09 | -0.03 | -0.49 | -0.96 | 6 of 13 |
| X4 Fade: out at day 1 unless up, else day 20 | +1.35 | -0.07 | -1.68 | +0.67 | +0.16 | -0.56 | +0.23 | +1.34 | +0.34 | -0.56 | +0.24 | -0.30 | -0.86 | 7 of 13 |
| S1 Sized by vol and conviction (baseline timing) | +1.07 | -0.42 | -0.62 | +1.59 | -0.84 | +0.95 | +0.23 | +1.46 | -1.19 | -0.40 | +0.90 | -0.57 | +1.45 | 8 of 13 |

## Before vs after the training cutoff (agent)

Book Sharpe by year. 2023 and 2024 are pre-cutoff; 2026 is post-cutoff. A rule that only works pre-cutoff may be riding memory.

| Rule | Agent conf. 2023 | Agent conf. 2024 | Agent conf. 2026 | Agent all 2023 | Agent all 2024 | Agent all 2026 | Beats baseline |
|---|---|---|---|---|---|---|---|
| Baseline: open of day 0 to close of day 1 | +0.19 | +0.30 | +1.31 | +0.22 | +0.22 | +1.08 | - |
| E1 Enter at the day-0 close, only when the gap agrees | +1.25 | +0.16 | +0.34 | +0.77 | +0.26 | -1.14 | 3 of 6 |
| E2 Underreaction: gap under 1 vol in the call's direction | -0.49 | -0.24 | +1.61 | +0.11 | -0.36 | +2.01 | 2 of 6 |
| E3 After hours, 1 min after the filing | -0.08 | -0.34 | +0.09 | -0.12 | +0.14 | -0.85 | 0 of 6 |
| E3 After hours, 5 min after the filing | -0.10 | -0.10 | +0.51 | -0.15 | +0.21 | -0.51 | 0 of 6 |
| E3 After hours, 10 min after the filing (primary) | -0.29 | -0.11 | +0.79 | -0.21 | -0.09 | -0.23 | 0 of 6 |
| E3 After hours, 30 min after the filing | -0.08 | +0.03 | +0.91 | +0.20 | -0.04 | -0.22 | 0 of 6 |
| E3 After hours, 60 min after the filing | -0.09 | +0.32 | +1.00 | +0.42 | +0.41 | +0.03 | 3 of 6 |
| E4 Enter 30 min after the open (bar VWAP) | -0.11 | +0.56 | +1.61 | -0.07 | +0.57 | +0.94 | 3 of 6 |
| X1 SPY-hedged, hold to day 0 | -0.79 | +0.60 | +0.89 | -1.00 | -0.35 | +0.70 | 1 of 6 |
| X1 SPY-hedged, hold to day 1 | +0.20 | +0.24 | +1.36 | -0.05 | -0.04 | +1.01 | 2 of 6 |
| X1 SPY-hedged, hold to day 5 | +0.47 | -0.36 | +1.71 | +0.54 | -0.47 | -0.10 | 3 of 6 |
| X1 SPY-hedged, hold to day 20 | -0.75 | +0.77 | +1.60 | -0.15 | -0.45 | +0.88 | 2 of 6 |
| Hold to day 20, unhedged (reference) | -0.11 | +1.25 | +1.80 | +0.43 | +0.42 | +1.52 | 5 of 6 |
| X2 Stop 2 vol / target 3 vol, max 20 days | -0.02 | +0.34 | +0.92 | -0.46 | -0.59 | +1.20 | 2 of 6 |
| X3 Trailing stop 2 vol, max 20 days | +1.08 | +0.12 | +0.77 | +0.52 | -0.74 | -0.13 | 2 of 6 |
| X4 Fade: out at day 1 unless up, else day 20 | +0.70 | +0.37 | +1.71 | +0.90 | -0.70 | +1.39 | 5 of 6 |
| S1 Sized by vol and conviction (baseline timing) | +0.11 | +0.30 | +1.57 | +0.09 | +0.50 | +1.46 | 3 of 6 |

