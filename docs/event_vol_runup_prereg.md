# Pre-registration: pre-earnings implied-vol run-up (event-vol arm, Step C)

Written 2026-12-02, before any run-up data was pulled or any run-up P&L was computed.
Parameters live in `config/event_vol.yaml` section `runup`; this file states the rules in words.
The 2026 test is frozen by file hashes (`reports/event_vol/runup_frozen.txt`).

## Hypothesis

The implied volatility of the option expiry that contains an earnings release rises in the
days before the release, because the known jump gets a larger share of the remaining variance.
A long ATM straddle on that expiry, bought N sessions before the release and sold at the close
before it, earns that rise. It never holds through the announcement, so it carries no gap risk.
The question: is the rise large enough to pay for time decay and realistic trading costs?

## Sample

- Events: every row of `events.parquet` with a placed release (an `entry_date`) in 2024
  (fit) and 2026 (test). The release date is taken as known at run-up entry. Companies usually
  confirm earnings dates 2 to 4 weeks ahead, so this is mild look-ahead at 15 sessions. The
  report counts how often last year's same-quarter date + 364 days falls within 3 sessions of
  the actual date, as a check on how predictable the date was.
- 2025 stays sealed: an event whose run-up entry falls in 2025 is dropped and counted.
  Entries before 2024-01-18 (first Alpaca option bar) are dropped and counted.
- Events with a stock split inside the holding window are dropped and counted.

## Trade

- Expiry: the first listed expiry on or after the reaction session (the event expiry).
- Entry: the close of the session N sessions before the exit session. Strike = the nearest
  strike to spot whose call, put and stock all traded in the same 15-minute bar inside
  15:00-16:00, using the latest such bar (same rule as Phase 1). Each leg needs at least
  20 contracts and 3 trades in that window. Otherwise no trade, counted.
- Exit: the same contracts at the close of the last session before the release (the Phase 1
  entry session: the release day for after-close reporters, the day before for pre-open
  reporters). Price = the latest bar in 15:00-16:00 where call, put and stock all traded;
  otherwise each leg's last print in the window, if no more than 60 minutes stale. Otherwise
  no exit price, counted, and the event is not traded. (An untradable exit is reported, never
  imputed.)
- Hedge variants: `none` (plain straddle) or `daily` (delta-hedged with stock at each session's
  close: Black-76 delta, zero-rate forward = spot, vol = that day's straddle-implied vol, or
  the last available one). Stock hedge cost: `hedge_cost_bp` per side on traded notional.
- Size: $1,000 of premium per trade. Return = net P&L / entry premium.
- Option costs: the existing cost model (half-spread haircut per leg, $0.01 floor,
  $0.65/contract), charged on entry and exit. Base 5% per leg; grid 0 / 2.5 / 5 / 10%.

## Policies and the fit

- Grid: N in {5, 10, 15} sessions x hedge in {none, daily} = 6 policies.
- Default, unfitted policy (reported beside the fitted one): N = 10, daily hedge.
- Fit on 2024 at the base cost: the policy with the highest mean net return among those with
  at least 25 trades.
- Deflated Sharpe counts all 6 trials. As a stricter sensitivity, the report also gives the
  DSR with the trial count raised to 262 (the 256 Step B policies plus these 6; Step B's
  per-trial Sharpes were not stored, so the run-up trials' Sharpe variance is used).

## Gate before 2026

2026 is scored only if the fitted policy's mean net return per trade on 2024 is above zero at
the base cost (5% per leg). If the measured spread model (Step C cost work) is finished before
the 2026 run, the gate also uses it, and both results are reported. If the gate fails, 2026 is
not touched and the arm reports the 2024 result as the finding.

The test runs once with the frozen policy; the script refuses if `config/event_vol.yaml`,
`src/tc/eventvol/runup.py` or `scripts/ev_runup.py` changed after the fit.

## Diagnostics (reported, not used for selection)

- The run-up itself: mean change in the event expiry's straddle-implied vol from entry to exit
  (vol points), by N, with its t-stat.
- P&L split for the hedged variant: option P&L vs hedge P&L.
- Coverage: events, trades and every drop reason by year.
