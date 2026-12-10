# Base strategies before the LLM: are they profitable? (2026-12-10)

Version B = the rule-based book (Bull/Bear/PM/Risk Manager, no LLM), after base costs.
Version A = the passive benchmark for that asset class (gross). Windows: fit 2017-2019 (HY
1998-2019), test 2020-2024, final 2026 (to the data end). 2025 is sealed and never read.
Source: `reports/universe_report/bloomberg_test/` (run 2026-12-08, Bloomberg test files where
present, substitutes otherwise) and `reports/portfolio/enhanced_index_report.md` (equity V1).

## Bottom line

- **Equities are the only sleeve that makes money in every window**, and the stock-picking book
  (V1 enhanced index) beats SPY 2020-2024. But the edge comes from the 95-stock universe
  (today's index members, picked with hindsight), not from the signals: the same 95 names
  cap-weighted with no signals do as well.
- **Commodities make money in test and 2026**, but lose in the fit years and do not beat random
  timing (placebo 87th percentile in test, 44th in 2026).
- **HY, US rates, international bonds and FX are not profitable as built.** Small gains in one
  window, losses in another; none beats random timing.
- **The combined book (risk parity across the six) earns about 1% a year** (Sharpe 0.30 in test,
  0.24 in 2026) and fails against SPY and 60/40 in every window.

## Equity, stock-picking book (V1 enhanced index, the design you specified)

Test 2020-2024, after costs:

| | Return / yr | Sharpe | Max fall |
|---|---|---|---|
| **V1 enhanced index** | **24.0%** | **0.93** | -30.5% |
| Cap-weighted 95, no signals | 24.2% | 0.94 | -30.4% |
| SPY | 14.5% | 0.63 | -33.8% |

Passes the bar (beats SPY on return and Sharpe, also at 20 bp costs). V1 vs the no-signal
cap-weighted 95: alpha -0.2% a year.

## Every sleeve, version B (rules, base costs) vs version A (passive)

Sharpe, with annual return in brackets:

| sleeve | fit B | fit A | test B | test A | 2026 B | 2026 A | profitable? |
|---|---|---|---|---|---|---|---|
| Equity (sleeve, equal-weight index) | 0.84 (9.4%) | 0.74 (9.2%) | 0.56 (9.2%) | 0.50 (8.6%) | 0.75 (9.2%) | 0.80 (10.2%) | **yes, every window** |
| Commodities | -0.74 (-5.5%) | -0.20 (-2.5%) | 0.53 (5.0%) | 0.55 (9.5%) | 0.35 (3.9%) | 0.65 (15.9%) | test and 2026 only |
| US rates | 0.12 (0.1%) | 0.54 (1.4%) | 0.40 (1.5%) | -0.63 (-2.7%) | -0.20 (-0.1%) | -1.01 (-3.8%) | barely; loses in 2026 |
| International bonds | 0.12 (0.2%) | 1.43 (3.6%) | 0.41 (1.3%) | -0.49 (-2.7%) | -0.62 (-0.6%) | -0.87 (-3.6%) | no |
| HY credit | 0.97 (3.2%) | 1.05 (5.0%) | -0.02 (-0.2%) | 0.22 (1.6%) | -1.27 (-4.1%) | -1.10 (-3.5%) | no (only fit years) |
| FX | -0.43 (-1.3%) | -0.44 (-2.6%) | -0.28 (-1.4%) | -0.38 (-3.4%) | 0.02 (0.0%) | -1.14 (-9.1%) | no |

Rules lose less than passive in falling bond and FX markets (US rates, intl bonds, FX in test and
2026), but losing less is not making money.

## Combined book (risk parity, 10% vol target) vs SPY and 60/40

| window | combined (base costs) | SPY | 60/40 |
|---|---|---|---|
| fit 2017-2019 | 1.7% / Sharpe 0.77 | 12.4% / 1.04 | 8.7% / 1.23 |
| test 2020-2024 | 1.0% / 0.30 | 11.9% / 0.71 | 6.0% / 0.52 |
| 2026 | 0.9% / 0.24 | 7.1% / 0.53 | 2.5% / 0.30 |

Pass rule (beat SPY on return and Sharpe): **fails in every window**, also at stress costs. The
combined book runs at about 2-4% volatility, far below its 10% target, so its returns are small.

## Do the rules beat random timing? (placebo, 1,000 random timings each)

| sleeve | test percentile | 2026 percentile |
|---|---|---|
| Commodities | 87% | 44% |
| US rates | 84% | 49% |
| International bonds | 83% | 54% |
| HY | 73% | 68% |
| Equity | 49% | 28% |
| FX | 27% | 57% |

None reaches the 95th percentile: no sleeve's timing is distinguishable from chance.

## Caveats

- Bond, FX and commodity returns are built from yields, forwards and curves, not traded total
  return series; no cross-currency basis.
- Some Bloomberg series were not pulled (substitutes used: intl bonds from FRED, equal index
  weights in the equity sleeve, DTB3 short rate).
- The equity edge comes from the universe (survivorship), as above.
