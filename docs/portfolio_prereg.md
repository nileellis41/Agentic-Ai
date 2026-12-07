# Pre-registration: quant portfolios (agents v2), written 2026-12-06, BEFORE any run

Design: `docs/agents_v2.md`. Everything below is fixed before any portfolio return is computed.
After the freeze (section 6), a change means a new pre-registration with a new date, and the
old result stays reported. No LLM is used anywhere in this document.

## 0. Common rules

- **Goal (user 2026-12-06):** a book that is profitable on its own, after costs; then the LLM
  raises its Sharpe by adding risk management only (cut or veto a trade, never add, enlarge or
  flip one). Beating the market or a benchmark is not the goal; benchmarks are reported for context.

- Point-in-time: every input is timestamped at or before the decision time (rule 1).
- 2025 is sealed (rule 2). No book reads 2025 returns.
- **Fit by method, not by search.** Evidence signs are fixed here from prior findings; evidence
  weights are equal; each threshold is set by a stated statistic of the fit window (median,
  percentile), never by maximizing a backtest result. That leaves one or two numbers per book.
- Bull and Bear: each evidence item is a z-score (fit-window mean and std). Bull's score is the
  mean of the positive parts of the signed z-scores; Bear's the mean of the negative parts
  (as a positive number). `net = bull - bear`.
- Every book is reported with costs and with a 2x cost stress. Metrics: mean, t-stat, Sharpe,
  deflated Sharpe (number of variants tried = the count in section 5), max drawdown, turnover,
  trade count. Block bootstrap (block >= holding period) for confidence intervals.

## 1. Book E: equity earnings direction (day-1 continuation)

**Prior finding it builds on** (`reports/day1_arm.md`, 13 names): following the earnings gap
from day-0 close to day-1 close earned +0.25% per trade in test years (t 2.3) at 10 bp, weaker in
calibration (+0.13%, t 1.2). It needs the bigger universe; this book is that test.

- **Universe:** the 95 event-vol names across 11 GICS sectors (`data/parquet/event_vol/moves.parquet`
  event dates).
- **Windows:** fit 2017-2019 (calibration_window 2016-2019, intersected with the data);
  test 2020-2024; 2026 scored once, only if the test gate passes.
- **Trade:** enter at the reaction-day close (day 0), exit at the next close (day 1). Long if
  the PM says long, short if short. Hedged with SPY at beta 1 (dollar-neutral).
- **Bull/Bear evidence (signs fixed: continuation):**
  1. reaction-day return divided by the name's 8-quarter historical move std (`hist_std_8`)
  2. 20-day return before the event
  (quant v4 is excluded: its fundamentals cover only the 13 original names.)
- **Amendment 2026-12-06, before any freeze or return (user decision):** EPS surprise (SUE) and
  revenue surprise are dropped. Reason: the FMP key returns consensus for 29 of the 95 names
  (66 restricted, fetch log `data/parquet/ev_earnings_log/`), and an EDGAR XBRL surprise is not
  point-in-time at the day-0 close (the quarter's 10-Q is filed after the release). No return
  was computed before this change.
- **PM:** trade when `|net| >= band`; `band` = median `|net|` over fit-window events.
  Direction = sign of net. Size = 0.5% daily risk per position / name's 20-day realized vol,
  capped at 10% of book per name, 100% gross. Risk Manager may cut, never enlarge.
- **High-vol gate (condition 1 only, see note):** trade only when VIX at the prior close is at
  or above its fit-window median. Note: condition 2 (implied vs historical) needs options data,
  which starts 2024-01-18, so it cannot apply to 2017-2023; book E is run gated and ungated,
  and the gate is part of the rules study (section 5).
- **Costs:** 10 bp round trip per stock trade plus 2 bp for the SPY leg; stress 20 bp.
- **Gate to score 2026:** test-period (2020-2024) mean net per trade > 0 with t >= 2.0 at 10 bp,
  and still > 0 at 20 bp.

## 2. Book O: options vol around earnings (both high-vol conditions)

- **Data:** the event-vol panel (`events.parquet`, 452 usable events). Fit 2024, test 2026.
  2026 is spent for the step B policy family; this is a new family (Bull/Bear/PM plus the
  two-condition gate), pre-registered here, judged on 2024 first.
- **Honest prior:** step B's grid already included `vix_min` and `rich_min` filters and no
  policy was profitable on 2024 at 5%/leg. Expect a null; the book is run because the
  Bull/Bear structure and the frozen gate are different, and because it is the options half of
  the combined book.
- **High-vol gate (both conditions, user 2026-12-06):**
  1. VIX at entry >= the 2016-2019 daily VIX median (same number as book E).
  2. implied move / 8-quarter historical mean move >= the 2024 median of that ratio.
- **Bull (long vol) evidence:** step A forecast move / implied move (+); VIX 5-day change (+);
  `term_slope` = back-month IV minus front-month IV (+: a cheap front month favours long vol).
  **Bear (short vol):** the negatives of those (a rich front month, negative slope, means the
  event is already priced), plus implied / historical ratio (+). Sign of `term_slope` clarified
  2026-12-06 from `tc.eventvol.panel` before any run; the earlier wording gave no sign.
- **PM:** `net >= band` -> long ATM straddle; `net <= -band` -> short iron fly (defined risk,
  wings at +/-1 implied move); else no trade. `band` = median `|net|` on 2024 gated events.
  Equal premium-at-risk per trade, 1% of book.
- **Costs:** 5% of premium per leg (Alpaca has no historical quotes); stress 10%. Replaced by
  Theta Data bid/ask only through a new pre-registration.
- **Gate to score 2026:** 2024 mean net per trade > 0 at 5%/leg with at least 25 trades.

## 3. Book H: high-yield credit (decisions 2026-12-06)

- **Data:** macro dashboard PIT layer. HY = `hy` bucket (Vanguard VWEHX total return; Bloomberg
  LF98TRUU replaces it automatically if exported). Risk-off asset = `t3_7` (Treasury 3-7y).
  Spread: Bloomberg LF98OAS if supplied before the fit is run, else Baa minus 10y Treasury
  (`BAA10Y_PROXY`, 1986+). **The spread source is chosen before the fit and not changed after.**
- **Windows:** fit 1998-2019 (user 2026-12-06); test 2020-2024; 2026 scored once after the test.
- **Decisions:** weekly, at Friday's close with data available by then; trades fill at the next
  trading day's close.
- **A1 (primary baseline):** 100% HY, held.
- **A2 (second baseline):** 60% HY / 40% Treasury 3-7y, rebalanced to target on the first
  trading day of each month.
- **B (rules):**
  - Bull (stay in HY) evidence: spread level z (wide = more carry); 4-week spread change z
    (tightening); HY total return vs its 40-week average (trend up); VIX 4-week change (falling).
  - Bear: the negatives of the same four, plus VIX level z and MOVE level z (MOVE where history
    exists, else dropped from the mean).
  - PM: HY weight = 1.0 if `net >= 0`, 0.5 if `-band < net < 0`, 0.0 if `net <= -band`; the rest
    in Treasury 3-7y. `band` = median `|net|` over 1998-2019 weeks. Max change 0.5 per week.
- **Costs:** 5 bp per unit of turnover; stress 20 bp. Note: Vanguard's fund limits frequent
  round trips, so the fund is an index proxy; a live version would trade HYG/JNK.
- **Pass:** on 2020-2024, B's Sharpe > A1's and B's max drawdown < A1's, block bootstrap
  (13-week blocks) p < 0.10 for the Sharpe difference.
- **C (rules + LLM):** not in this document. It gets its own pre-registration at the LLM phase.

## 4. Combined book

Risk parity across the books that pass their gates (inverse of fit-window volatility), monthly
rebalance. Only books that pass enter; a book that fails is reported, not reweighted to zero
after the fact.

## 5. Rules on/off study (insight, not selection)

Run on the test windows after the primary results above are recorded. Integrity rules are never
switched off. Decision rules: `highvol_gate`, `size_only_shrinks`, `pm_limits` (and
`playbook_no_trade`, `contam_multiplier`, `investigator_protocol` where the agent is in the
book; none are in the quant books). Runs: all on, all off, each one off alone. Variants counted
for the deflated Sharpe: E 2 (gated, ungated), O 1, H 1 (B), plus every on/off run reported.
Nothing from this study changes the primary books.

## 6. Freeze

Before the first portfolio return is computed: config blocks `portfolio_e`, `portfolio_o`,
`portfolio_h` are written; a hash of this file and those blocks goes to
`reports/portfolio/frozen.txt`; the scoring scripts refuse to run if the hashes change (same
mechanism as `scripts/ev_runup.py test`).

## 7. Order of work

1. LangGraph and regression test (no returns).
2. Bull, Bear, PM nodes with unit tests on synthetic data (no returns).
3. FMP surprises for the 95 names; HY data pull from the dashboard (no returns).
4. Freeze (section 6). Bloomberg data, if it has arrived, is in before this point.
5. Fit, then test, book H, then E, then O; combined; rules study; stop for review.

## 8. Book F: multi-factor equity, core candidate (added 2026-12-06, before any run)

User 2026-12-06: the portfolio is a held, quantitatively built book, not event trades; the LLM
later only manages risk on it (`docs/testing_map.md`). F and M (section 9) are compared.

- **Data:** the 95 event-vol names, Alpaca daily bars with `adjustment=all` (dividends and
  splits; dataset `core_bars`, 2025 never fetched); cash = macro dashboard `cash` bucket (3m bill).
- **Survivorship:** the names are today's index members, so A and B are biased upward; C vs B is
  compared on the same names. Stated in every report.
- **Periods:** 2017-2019 calibration (reported, nothing is fitted in F), **2020-2024 test (the
  gate)**, 2026 final (scored once, after the test). Lookbacks run over the series with 2025
  removed (2024 history joined to 2026); no 2025 value is read.
- **A (static):** equal weight across all 95 names, fully invested.
- **B (quant):** at each close: momentum = return from t-252 to t-21; volatility = std of daily
  returns over 252 days (at least 200). Score = z(momentum) - z(volatility) across names (equal
  weights, signs fixed). Target = the top 30 by score, weights proportional to 1/volatility.
  Volatility target 10% a year: ex-ante vol of the target from the last 63 days of its members'
  returns; scale = min(1, 0.10 / vol); the rest in cash. No leverage, no shorts.
- **Costs:** 10 bp per unit of turnover; stress 20 bp.
- **Gate (profitable on its own):** on 2020-2024, B's annualized return in excess of cash > 0
  and its Sharpe (excess of cash) > 0 at 10 bp, and still > 0 at 20 bp. SPY and A for context.

## 9. Book M: multi-asset risk parity, core candidate (added 2026-12-06, before any run)

- **Assets** (macro dashboard PIT layer): US stocks = SPY (dividend-adjusted), Treasury 7-10y
  (`t7_10`), TIPS (`tips`), IG (`ig`), HY (`hy`, Vanguard VWEHX proxy; fixed for M), gold =
  front-month COMEX future (`YF_GC`) price change plus the cash return (roll jumps not
  corrected, stated). Cash = `cash` bucket.
- **Periods:** 2002-2019 calibration (reported; A's static weights come from it), **2020-2024
  test (the gate)**, 2026 final. 2025 handled as in book F.
- **A (static):** weights proportional to 1 / each asset's daily-return std over 2002-2019,
  fixed, fully invested.
- **B (quant):** at each close: weights proportional to 1 / 63-day std; an asset whose price is
  below its 200-day average gets half its weight (the freed weight goes to cash). Volatility
  target 8% a year from the 63-day covariance of the assets; scale = min(1, 0.08 / vol); rest
  in cash. No leverage, no shorts.
- **Costs:** 5 bp per unit of turnover; stress 10 bp.
- **Gate:** as book F, on 2020-2024. 60/40 SPY / Treasury 7-10y and A for context.

## 10. Drift rebalancing (books F and M, versions A and B)

- Holdings drift with returns. At each close t the target T is computed from data up to t.
  When the one-way distance sum(|w - T|) / 2 (cash included) exceeds **0.10**, the book trades to
  T at the next close; cost = cost rate x sum(|change in w|).
- Each scored period starts holding its target (the initial purchase is charged).
- In version C the LLM may also call a rebalance or a cut at any close (its own
  pre-registration, written before any LLM run).
- Each of F and M freezes on its own: sections 0, its own section and this section, its
  config block and the code.

## 11. Stock-picking v2: enhanced index (B2), added 2026-12-06, before any B2 run

User instruction 2026-12-06 (design pasted by the user). **Bar:** before any LLM, the quant book
must beat SPY on return, on Sharpe, and on both. The LLM (version C, own pre-registration) is
then judged on Sharpe and max drawdown against B2, not on return. The balanced multi-asset
portfolio (M) is parked as a diversifier: it cannot pass this bar without leverage.

- **Universe:** the same 95 names (survivorship bias stated); a full S&P 500 with past members
  replaces it when IBKR / paid FMP history is in (new pre-registration).
- **Prices:** Alpaca daily bars, dividend-adjusted (`core_bars`) for returns and momentum, raw
  (`core_bars_raw`) for market cap. SPY from `core_bars`.
- **Filed data (EDGAR XBRL, `b2_facts`):** a fact is used only from the day after its EDGAR
  filing date; latest filing wins for restated periods; trailing 12 months (TTM) = the last 4
  contiguous quarters (a missing Q4 = fiscal year minus 9-month year-to-date). **2025 seal:**
  facts filed in 2025 or for periods ending in 2025 are never read, so 2026 signals use the
  latest earlier figures.
- **Signals (signs fixed, equal weights), refreshed at each month-end close:**
  momentum 12-1 (+); gross profitability = TTM gross profit / total assets (+; gross profit =
  GrossProfit, else revenue minus cost of revenue for the same quarters); earnings yield = TTM
  net income / market cap (+). Market cap = latest filed shares outstanding (cover page, else
  diluted weighted-average shares) x raw close. Low volatility is dropped as a signal.
- **Combine:** each signal z-scored **within its sector** (at least 3 names with the signal);
  composite = mean of the available z's; no signal = 0 (cap weight). Missing signals are
  counted, never filled. Financials and REITs mostly lack gross profit (stated).
- **V1 (primary), enhanced index:** w = cap weight x (1 + 0.5 z), clipped to [0, 3 x cap
  weight], then rescaled within each sector so sector totals equal the cap-weighted 95-name
  sector totals (SPY sector history is not available point-in-time; the cap-weighted 95 is the
  benchmark used). Fully invested, no risk target, no leverage, no shorts.
- **V2, concentrated:** the user's "top 40 within each sector" cannot hold with ~9 names per
  sector, so: 40 names in total, each sector's count proportional to its number of names
  (rounded, at least 1); a name enters at a sector rank within its count and is held until its
  rank passes 1.5x the count (enter top 40 / exit below 60); equal weight within sector, sector
  totals as V1.
- **V3:** V1 plus SUE (+): (latest quarterly diluted EPS - same quarter a year earlier) / std of
  that difference over the last 8 quarters (at least 4). Q4 EPS derived as fiscal year minus
  9-month EPS is approximate (stated).
- **Rebalancing:** targets move with prices between month-ends (cap x tilt). Trade at the next
  close when the one-way distance sum|w - target| / 2 exceeds 10% of the target's active share
  (sum|target - cap weight| / 2). Goal: turnover under 1.5x a year (reported, not enforced).
- **Costs:** 10 bp per unit traded; stress 20 bp.
- **Baselines:** A = equal weight 95; A2 = cap-weighted 95 (separates stock selection from the
  universe effect: beating SPY but not A2 means the edge is the universe, e.g. survivorship);
  SPY = the bar.
- **Periods:** 2017-2019 calibration; 2020-2024 test, **labelled a second look** (seen for F
  v1); 2026 scored once after the test.
- **Pass (the bar):** on 2020-2024, V1 beats SPY on annualized return AND on Sharpe (excess of
  cash), at base costs, and still on both at 20 bp. Reported for every variant, but the pass is
  V1's (primary).
- **Report:** return, Sharpe, alpha, beta, tracking error and information ratio vs SPY and vs
  A2; Fama-French 5 factors + momentum regression (Ken French data library, daily); turnover;
  deflated Sharpe with trials = F v1 quant + V1 + V2 + V3. Power: with ~4% tracking error and
  IR 0.5, five years gives an active-return t of about 1.1, so a pass supports but does not
  prove skill (stated in the report).
