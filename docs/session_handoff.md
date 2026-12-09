# Session handoff (last session: 2026-12-06, paused by the user to submit another project)

Read `CLAUDE.md`, then this file, then `docs/process_map.md` as needed. The user wants building to move fast: fix small doc conflicts inline and stop only at hard gates (CLAUDE.md stop points, new dependencies, research-design decisions).

## START HERE 2026-12-09: read `docs/handoff_2026-12-09_v2_full_run.md` (v2 LLM nodes full run on Torch: job ids, what to do when the runs are done, the freeze gate before scoring)

## START HERE 2026-12-08: read `docs/handoff_2026-12-08_em_fx.md` (EM FX morning session, data APIs, open decisions)

## RESUME HERE (paused 2026-12-06 night)

- State: stock-picking v2 (enhanced index, F2) is built, frozen, run and reported
  (`reports/portfolio/enhanced_index_report.md`), and it's on the dashboard. The B2 results summary
  was delivered to the user. Suite: 546/547 (only the old test_config date_range failure).
  Nothing has been committed this session.
- Waiting on the user, in order:
  1. Survivorship-free S&P 500 universe (IBKR, or paid FMP membership history + delisted prices).
     Without it, any cap-weighted book on the 95 names "beats SPY".
  2. Base for LLM version C (recommended: V1, the enhanced index).
  3f. HPC prep fixed: freeze check failed on Linux (pydantic writes Path fields with / not \, so
     the two config hashes differ). scripts/run_overlay.py `call` now uses check_frozen_portable
     (config hashes recomputed in Windows form; all byte hashes unchanged). Job script hardened
     (no version-specific vLLM flag, gpu-memory-utilization 0.92, weights fingerprint logged).
     Bundle rebuilt. FX/EM work resumes the morning of 2026-12-08 (user).
  3e. 2026-12-07: OVERLAY SCORED (OpenRouter). FAILED for both models, both years: Sharpe below
     V1 (2024 V1 1.80 vs Llama 1.72 / Qwen 1.70; 2026 V1 0.46 vs 0.30 / 0.41), drawdown ~unchanged;
     placebo 10th-47th pct; C0 VIX rule better in 2026. reports/portfolio/overlay_report.md.
     Llama official = HPC run (pending user's HPC setup, hpc/README.md). ~$6 spent.
  3d. 2026-12-07: EM arm started (user: FX book "like the bond portfolio", EM non-English
     focus, countries BR MX CL CO IN TH; same data later for EM dollar and local bonds). BIS
     policy rates + FX in data/parquet/em_macro (scripts/ingest_em_macro.py); EM ETFs in etf_bars.
     DRAFT prereg docs/em_prereg.md, awaiting user review; no EM return computed yet.
  3c. 2026-12-07: overlay FROZEN (reports/portfolio/frozen_C.json; Llama primary = HPC, Qwen
     primary = OpenRouter DeepInfra fp8) and OpenRouter calls launched for both models, both
     years. HPC: hpc/README.md + scripts/make_hpc_bundle.py (user runs it; no SSH from here).
     Diversifier diagnostic (user asked about FX/commodities): reports/portfolio/diversifiers_report.md
     (scripts/diversifier_study.py; ETF bars dataset etf_bars). Gold yes, trend probably (needs
     back-adjusted futures), long USD as hedge only, commodities/FX carry no.
  3b. 2026-12-07: overlay BUILT (later frozen, see 3c). `src/tc/portfolio/overlay.py`, `config/overlay.yaml`,
     `scripts/run_overlay.py` (inputs | call | freeze | score | agree), prompts
     `docs/prompts/overlay_*.md`, tests `tests/test_portfolio_overlay.py` (11), data
     `overlay_filings` (scripts/ingest_overlay_filings.py) and `data/reference/macro_overlay`
     (scripts/export_macro_overlay.py, run with the macro venv), HPC job `hpc/overlay_vllm.sbatch`
     (partition TBD). Inputs built: y2024 841, y2026 795 decisions. 2023 format pilot 40/40 valid
     for both models (Llama trims 5/37 singles, Qwen 10/37; no vetoes). Prereg section 2 lists
     build changes. WAITING on user: (a) Llama primary = HPC (only Amazon Bedrock serves it on
     OpenRouter: unknown quantization, no seed), (b) go-ahead for the full runs (CLAUDE.md stop
     point), (c) HPC sinfo output. Then pin routes in config, freeze, call, score.
  3. DONE (draft, not frozen): C pre-registration on V1 in `docs/overlay_prereg.md` (own file:
     appending to portfolio_prereg.md changes the last section's hash; F/M checks already fail
     for this reason, disclosed in core_books_report.md, results valid). Next: `overlay` config
     block, prompts (dev on 2023 only), overlay code, C0 + placebo, freeze, OpenRouter run,
     Slurm/vLLM script. Was: write the C pre-registration (risk-only actions; Llama 3.1 70B + Qwen; 2024 and 2026;
     Sharpe and max drawdown vs base); run on OpenRouter, reproduce on the HPC (need login, GPU,
     scheduler, vLLM status from the user).
- Also pending: the Bloomberg pull of 2026-12-07 (book H), the user's quality/value research, and
  the v3 fixes (iterative clip+rescale, GP/A coverage, stale 2026 fundamentals).

## Newest: portfolio first, agents v2, 2026-12-06

- Workspace moved to `C:\dev\NYU\VIP` (OmniBook); envs rebuilt with uv; 479/480 tests pass
  (`test_config` date_range, pre-existing).
- Direction (user 2026-12-06): build profitable portfolios first, then the LLM enhances them.
  New quant Bull, Bear and Portfolio Manager agents on LangGraph; rules on/off study; equities
  test bed with a pre-set LLM environment; HY test bed static (100% HY, 60/40 second) vs rules vs
  rules + LLM. Design: `docs/agents_v2.md`; process map section 6.
- NYU HPC account live; details come at the LLM phase. Bloomberg pull 2026-12-07
  (`../TODO_2026-12-07_bloomberg_terminal.md`).
- Done 2026-12-06: pre-registration `docs/portfolio_prereg.md` (not frozen; Bloomberg 12-07 first).
  LangGraph 1.1.10 added (approved): `tc.control.graph.run_graph` (drop-in for run_pipeline,
  regression test in tests/test_pipeline_e2e.py reproduces scores/audits/positions exactly),
  `tc.control.event_graph` (gate -> Bull || Bear -> PM -> Risk -> Audit, `Rules` switches,
  integrity rules not switchable), messages Evidence/Case/PMDecision; refuses LangSmith tracing.
  Step 4 done 2026-12-06: quant agents `tc.agents.{cases,bull,bear,pm,books}` (evidence lists
  and signs copied from the prereg; z-scores from the fit window only; band = median |net|),
  high-vol gate, quant Risk Manager (bounds only), `tc.control.trace` (every node output to
  parquet, evidence as JSON). Prereg: O-book term_slope sign clarified before any run.
  App done 2026-12-06: Streamlit (optional extra `app`, approved; localhost:8601, usage stats
  off) in `app/` (Home, Portfolio, Process, LLM, Data & freeze), data layer `tc.app_data`,
  launcher `start_dashboard.bat`, DEMO traces via `scripts/app_demo_traces.py` (labelled DEMO).
  519 pass, 1 pre-existing fail.
  Testing 2026-12-06 (later): full suite 519/520 (same pre-existing fail); dashboard served on
  :8601, all 5 routes 200; widget sweep (every selectbox option, multiselect empty, 29 runs) no
  exceptions; `use_container_width=True` -> `width="stretch"` in app pages (deprecation).
  Dark theme (user request): `.streamlit/config.toml` base dark; `app/_common.py` uses the
  dataviz palette's dark steps for series, diverging poles and the agent graph.
- 2026-12-06 night (user): freeze E and O now, H after Bloomberg; a profitable quant book must
  exist before any LLM test; LLM = risk management only (cut or veto, never add or flip);
  models Llama 3.1 70B + Qwen; OpenRouter tonight and the HPC to reproduce (HPC details pending).
  Built the book pipeline: `config/portfolio.yaml` (values from the prereg; panel contract at
  the top), `tc.portfolio.engine` (per-book freeze of prereg sections 0 + own section, config
  block and agent code; fit drops outcome columns; run refuses unfrozen, changed, 2025, final
  before the gate, rules-off before primary; rows paying out in 2025 dropped and counted),
  `scripts/run_book.py freeze|fit|run|status`, outputs `reports/portfolio/{books,traces,trades,
  runs}` (dashboard reads books/), Data & freeze page shows per-book status.
  `tests/test_portfolio_engine.py` 9 pass; suite 528/529 (same pre-existing fail).
  Book E: FMP key restricts 66 of 95 names (`scripts/ingest_surprises_ev.py` -> `ev_earnings`),
  and an EDGAR XBRL SUE is not point-in-time at the day-0 close, so the user DROPPED both
  surprise items (prereg amendment in section 1, dated; E = react_norm + ret_20d_pre). Goal
  stated in prereg section 0: profitable on its own; the LLM raises Sharpe; not beating the
  market. No panel written yet for any book; nothing frozen.
- 2026-12-06 late (user): the portfolio is a HELD quant book, not event trades; E and O stay as
  reported event studies; LLM decides extra rebalances (A/B use drift rebalancing, 10% one-way).
  Built: `docs/testing_map.md` (one-page map, shown on dashboard Home), prereg sections 8 (F
  multi-factor equity), 9 (M multi-asset risk parity), 10 (drift rebalancing), `config/alloc.yaml`,
  `tc.portfolio.alloc` (simulator, per-book freeze, 2025 gap dropped, HY source guard),
  `scripts/run_alloc.py`, `scripts/ingest_core_bars.py` (Alpaca adjustment=all -> `core_bars`,
  96 symbols, no 2025), `tests/test_portfolio_alloc.py` (8). F and M FROZEN and run
  (calibration, test, final). Both B pass the profit gate (F Sharpe 0.36 test / 0.90 2026; M 0.11 /
  -1.06), but B's Sharpe < A's in the test. Report: `reports/portfolio/core_books_report.md`.
  CORRECTED: the 'M 2026 not dividend-adjusted' finding was wrong (Yahoo adjusted history includes
  2026 distributions; HYG raw 80.67 vs adj 76.77 on 2026-01-02). M 2026 is valid. Yahoo history
  force-refreshed 2026-12-06 (macro backup cache_2026-12-06_before_yahoo_refresh.duckdb).
  Seal slip disclosed in the report (2025 SPY/VWEHX annual returns printed in a diagnostic).
  Next: user picks the core for C; LLM C pre-registration; then OpenRouter + HPC runs.
- 2026-12-06 last (user): dashboard in plain names (catalog `tc.app_data.BOOKS`, VERSIONS,
  SERIES/PERIOD labels; Portfolio page by name with descriptions; Home cards; LLM page labelled
  as past arms, no LLM run tonight: 29,005 cached calls, all 3-16 Nov); new page "How it's
  built" (5_How_its_built.py). New bar: quant book must beat SPY on return, Sharpe and both
  before any LLM. Report `reports/portfolio/quant_techniques.md` (steps, why, what drove the
  result: cash drag ~2.5 pts, costs ~0.8, defensive staples/utilities tilt ~6-7; options incl.
  quality/value; instruction template). User will research and send stock-selection
  instructions; do NOT build v2 until then. Do not edit prereg section 0 (F/M frozen on it).
- 2026-12-06 night, v2 BUILT from the user's pasted design: prereg section 11 (enhanced index;
  V1 tilt primary, V2 concentrated 40, V3 + SUE; baselines A, A2 cap-weighted 95, SPY; 2025
  filings dropped), `config/enhanced.yaml`, `tc.portfolio.enhanced`, `scripts/run_enhanced.py`,
  data `b2_facts` (scripts/ingest_b2_facts.py), `core_bars_raw` (ingest_core_bars --adjustment
  raw), Ken French factors `data/reference/ff/` (scripts/fetch_ff_factors.py),
  `tests/test_portfolio_enhanced.py` (9). Macro Yahoo force-refreshed first (user request).
  FROZEN (frozen_F2.json) and run. Test: V1 24.0% / Sharpe 0.93 vs SPY 14.5% / 0.63 -> bar
  passed, BUT cap-weighted 95 with no signals = 24.2% / 0.94 (V1 vs A2 IR -0.11): edge is the
  survivor universe, not the signals. 2026: V1 10.0% vs SPY 12.5%. Report
  `reports/portfolio/enhanced_index_report.md`. Flaws for next version: sector rescale breaks the
  3x clip (CCL 2.7% avg), GP/A missing 28-42 names, 2026 uses 2024 fundamentals.
  Next: survivorship-free S&P universe (IBKR / paid FMP); user picks C's base (V1 recommended);
  LLM pre-registration.
## Previous: Earnings event-vol arm, 2026-12-01 (post-midterm; straddle arm of the revamp)

Spec pasted by the user: does an LLM predict realized > options-implied earnings move, well
enough to trade straddles after costs, and beat baselines? User decisions 2026-12-01:
LLM = several cheap OpenRouter models, no Claude; train 2024, test 2026 split pre/post each
model's cutoff, 2025 sealed; universe = every config name passing the liquidity filter (11 GICS
sectors) plus SPY (market vol + hedge); lightgbm + scikit-learn approved (scipy comes with them).
- Alpaca (paper keys): option bars/trades from 2024-01-18, no historical quotes, OPRA feed
  not signed (live snapshots indicative only). Prices are trade-based 15-min bars.
- Built: `config/event_vol.yaml`, `tc.eventvol.{config,sessions,chain,panel,costs}`,
  `tc.pricing.{black76,forward,event_variance}`, `tc.data.{alpaca_options,fred}`,
  `scripts/ev_build_panel.py`; tests `test_pricing.py`, `test_event_vol.py`,
  `test_event_vol_costs.py`. FRED `api_key` now excluded from cache keys.
- Design notes: the spec's T1 (expiry between entry and event) cannot exist with entry at the
  close before the event, so event variance = realized-diffusive (primary) or Dubinsky-Johannes
  two-expiry (T2, T3) fallback; the spec formula is implemented and tested. BMO filings are never
  relabelled; AMC flips only on a >=2.5% gap that is 2x the other session's.
- Phase 1 output: `data/parquet/event_vol/events.parquet`, `reports/event_vol/data_quality.md`:
  1,114 rows, 452 usable (238 in 2024, 214 in 2026). Close exit: legs expiring on the
  reaction day settle at intrinsic; otherwise last print in 15:00-16:00.
- Phase 2 (2026-12-01): `tc.eventvol.{baselines,kpis}`, `scripts/ev_baselines.py` ->
  `reports/event_vol/baselines.md`, `baseline_fits.json` (frozen on 2024), trades parquet.
  Rules in config `trading` / `baselines`, set before any 2026 P&L. Result: no baseline makes
  money on 2026 after 5% costs except hist_rule (+0.9%/trade, 20 trades, noise); always-short
  loses (-17%/trade; 2026 moves beat straddle prices, VIX higher); classifiers have AUC < 0.5
  out of fold, i.e. the structured features carry no exceedance signal. Next: pick OpenRouter
  models, measure cutoffs, LLM pilot (stop and report cost first).
- Redesign (user 2026-12-02): quant/ML valuation + trade ops first; LLM only as risk manager
  and fundamentals only as insight, both added later as an ablation once the quant process is
  profitable. Fixes: release dedupe (amend 1 day, keep the later filing within 50 days; 97/99
  match FMP dates), strike band from the raw price before splits, int prices cast to float.
- Step A (`tc.eventvol.{moves,forecast}`, `scripts/ev_moves.py` -> `move_forecast.md`): LightGBM
  mean + quantile forecaster on 3,272 stock-only events (train 2017-22, stop 2023). Ties the
  implied move (DM p 0.7-0.8), runs ~20% low; adds info beyond implied in 2024 (t=3.0), not 2026.
- Step B (`tc.eventvol.structures`, `scripts/ev_structures.py` -> `structures.md`, chain snapshot
  `chain.parquet`): 7 structures valued under the calibrated forecast, 256 policies fit on 2024.
  Null: no policy is profitable on 2024 at 5%/leg (best -1.3%/trade); frozen policy on 2026
  -30.9%/trade, DSR 0.00; the EV score does not rank realized returns. 2026 is now spent for
  this policy family: any new idea must be pre-registered and judged on 2024 first.
- User 2026-12-02: next = (1) real option costs + (3) pre-earnings IV run-up (Phase A).
  Step C run-up pre-registered BEFORE any data: `docs/event_vol_runup_prereg.md`, config
  `runup`, `tc.eventvol.runup`, `scripts/ev_runup.py build|fit|test`,
  `tests/test_event_vol_runup.py`. 6 policies (N 5/10/15 x hedge none/daily); 2026 scored only
  if the fitted 2024 mean > 0 at 5%/leg; test refuses if frozen files changed.
  Costs: Alpaca has no historical quotes even on the paid plan (OPRA = live only). Theta Data
  free account = 1 year of EOD options with closing bid/ask (needs the Java Theta Terminal,
  user to sign up); NYU WRDS listed OptionMetrics as not subscribed (July 2024 guide).
- Step C result 2026-12-02 (`reports/event_vol/runup.md`): GATE FAILED, 2026 untouched. Best
  2024 policy N=15 hedged -2.5%/trade at 5% (25 trades, DSR 0.02); default N=10 hedged -9.7%.
  Before costs all ~0 (-1% to +0.5%, except N=15 hedged +7% from hedge P&L). Annualized IV
  rises 51-68 pts but total implied variance falls 15-37%: the run-up is priced fairly.
  Coverage 25-69 of 364 events (synchronous ATM bars rare 5-15 sessions out).

## Newest: 8-K forecast revamp, 2026-11-30 (process map section 5)

- Revamp adopted 2026-11-26 (week-6 report): forecast the 8-K before release; stock (CNN entry),
  straddle and futures arms. User 2026-11-30 added: think like a PM, LLM-managed risk-managed
  portfolio, corporate bonds from macro + equity pipeline, vol model for options, a futures test env.
- User choices 2026-11-30: cutoff N sessions before the release (N not confirmed, placeholder 5 in
  `config/forecast_8k.yaml`); actual EDGAR date as the known schedule, flagged; first target =
  guidance direction; revamp documented in process map section 5, H1-H9 unchanged.
- Built: `src/tc/forecast/{config,cutoff,payload}.py`, `tests/test_forecast_payload.py` (20 pass),
  `scripts/forecast_payloads.py` -> `reports/forecast_8k/payload_checks.md`,
  `data/parquet/forecast_payloads/payloads.parquet`. No LLM, no returns.
- 2016-19 dry run: 1,612 events, 1,610 payloads, guard passed on all. Missing: prior release text
  87% (EX-99.1 stored for 13 names only), gross profit 49%, headlines 14%, prices 6%, revenue 5%.
- Next: (1) user sets N; (2) fetch EX-99.1 for all 94 names via cached `EdgarClient.press_release`
  (also needed to grade guidance direction); (3) guidance-direction labeler (rule-based or LLM,
  user to choose) + forecast prompt; (4) capped pilot, report cost/throughput, stop.
- Still open: `tests/test_config.py` fails on `date_range.end` 2026-11-10 (pre-existing); screener
  determinator E501 lint (pre-existing).

## Previous: Screener arm, 2026-11-17 (paused): read `docs/screener_handoff.md` first

## Previous: News arm, 2026-11-15/16 (separate arm; read this first)

User's request: a separate arm modelled on an AI-research-analyst job (news sentiment,
screening, sell-side digests, synthesized reports), to look for an edge. User chose: all three
stages, staged (1 daily news sentiment, 2 analyst-action digest, 3 weekly screen + report); the
96 config names; no bonds for now; a cheap OpenRouter model.
- Own config `config/news_arm.yaml` (`tc.news.config`, strict); shared settings come from
  the main config, and the LLM pin and prices come from a per-model YAML (`llm.model_config`).
- Data: `tc.data.alpaca_news` (Alpaca /v1beta1/news, verified against the docs 2026-11-15; sorted
  by UPDATED time, so windows run back to back and are deduped on id), `scripts/news_ingest.py`
  (news + alias pass FB/GOOG/NWS, Alpaca 1Day split-adjusted bars that never request 2025, EDGAR
  item 2.02 dates for every name; EA CIK override). 312,772 stories, 2015-12 to 2026-11.
- Panel `tc.news.panel` + `scripts/news_checks.py` -> `reports/news_arm/data_checks.md`. Decision
  09:00 ET; a story counts only if created AND updated before that and after the previous
  decision time; stories tagged to more than 3 tickers are dropped as roundups; earnings days r-1..r+1
  are excluded; returns never span the 2025 gap. User decisions 2026-11-16: primary = Benzinga only
  (fiscal.ai appears only in 2026, 43% of that year), plus a sensitivity panel with fiscal.ai;
  XOM/APA dropped (earnings are not filed under item 2.02).
- Scorer `tc.news.score` (no calendar dates in the prompt; prompt version news-sentiment-v1),
  `scripts/news_score.py` (`--pilot N | --years`, `--cost-cap` required, threads, resume),
  eval `tc.news.evaluate` + `scripts/news_eval.py` (daily IC + sign book by period; rules in
  config `eval`, set before any scores). Tests: `tests/test_news_arm.py`, 15 pass.
- Pilot (300 seeded symbol-days): DeepSeek V3-0324 300/300 ok, $0.042, 2.9/s. Qwen3: 0 schema
  failures, but OpenRouter shared capacity limits it to 18 req/min (a full run would take ~58 h).
  The two models agree on sentiment (Spearman 0.87, same sign 85%). Full primary run = 62,862 calls.
  User 2026-11-16: DeepSeek V3-0324, arm cap $12, calibration years first. Running
  `news_score.py --years 2016 2017 2018 2019 --cost-cap 3.00` -> `scores_deepseek-v3-0324.jsonl`
  (log `score_calibration_stdout.txt`). Next: `news_eval.py --tag deepseek-v3-0324`, report the
  calibration IC; if nothing shows there, stop; otherwise 2020-24, 2026, then `--variant sensitivity --years 2026`.
- User 2026-11-16 (later): "run a backtest past the training cutoff... $100k, active management,
  sizing". 2026 scoring launched (`--years 2026 --tag deepseek-v3-0324_2026`, cap $1.50).
  Portfolio rules in config `portfolio` (set before any 2026 score was read): intraday open->close,
  SPY-hedged, size = signal / EWMA vol (vol resets after the 2025 break), 10% vol target, 10%/name,
  gross <= 1, drawdown brake 10% -> x0.5, costs 5/1 bp. Only fitted choices: signal
  (sentiment | sent_x_mat) x threshold (0/.25/.5), best calibration Sharpe.
  `tc.news.portfolio`, `scripts/news_portfolio.py fit` (calibration only; writes
  portfolio_fit.json + portfolio_frozen.txt hashes) then `test` (refuses if hashes changed; one
  run on 2026) -> `reports/news_arm/portfolio_post_cutoff.md`. Tests: `tests/test_news_portfolio.py`.
- 2026-11-16, calibration scoring complete (19,084/19,084, 0 failures) and 2026 scored (6,595).
  `fit` ran: every grid cell loses after costs on 2016-19 (net Sharpe -2.3 to -4.1, t -4.5 to
  -8.1); chosen sent_x_mat > 0.5 (Sharpe -2.26). Diagnostic (calibration only): before costs the
  book earns ~1.3 bp/day (Sharpe ~1.2), costs are 4-6 bp/day (full book turned over daily at 5
  bp/side). Per symbol-day vs SPY, positive minus negative news: overnight gap ~28 bp (not
  tradable), open->close ~5 bp, next day ~1.5 bp. The model gets direction right; most of the
  move is priced by the open. **2026 test NOT run yet**; waiting on the user: A run frozen
  rule anyway, B (recommended) lower-turnover redesign fit on 2016-19 only (multi-day holds,
  re-trade on score change, stronger threshold), freeze, test 2026 once, and report the old
  frozen rule's 2026 run alongside, C = B + a 09:00 pre-market entry price (Alpaca minute bars).
- 2026-11-16, user chose B + stop-loss / take-profit. Book v2: `config/news_book.yaml`,
  `tc.news.book`, `scripts/news_book.py fit|test`, `tests/test_news_book.py` (10 pass). Multi-day
  holds, same-direction signal extends, opposite reverses, per-position SPY hedge, stops/targets
  in vol units on daily high/low (stop wins ties, gaps fill at open). 64-rule grid fit on
  2016-19: chosen sent_x_mat > 0.65, hold 5d, NO stop, NO target (calib net Sharpe 0.74, t 1.47,
  +14.6%; 43/64 rules positive). Frozen (`book_frozen.txt`), then 2026 run once:
  v2 -12.7% (Sharpe -1.62, before costs -1.32, 375 trades); original intraday rule (old freeze,
  hashes intact) -17.9% (Sharpe -4.55); long-every-news-name baseline -18.5%; SPY +9.4%.
  Diagnostic after the test (no refit): 2026 gap spread pos-neg news +17 bp (2016-19: +28.5),
  open->close -2.8 bp (2016-19: +5.3); strong positive news: gap +36 bp then -10 bp intraday.
  The model still reads direction post-cutoff, the edge after the open is gone (reverses), and
  the smaller 2026 gap spread fits some memorization in calibration. Reports:
  `reports/news_arm/book_calibration.md`, `book_post_cutoff.md`, `portfolio_post_cutoff.md`,
  `calibration_report.md` (+ trade CSVs).
- 2026-11-16, user: no fixed hold, keep cash, exit on TP / SL / flat. Book v3 (designed AFTER
  2026 v1/v2 results were seen, so its 2026 run is a seen-after check): `config/news_book_v3.yaml`,
  `tc.news.book_v3`, `scripts/news_book_v3.py fit|test`, `tests/test_news_book_v3.py` (5 pass).
  Max 50% invested, 5%/name; exits stop / take (k x daily vol), flat (from day N, |move| <
  0.5 vol sqrt(days)), 20d backstop. 18-rule grid on 2016-19: stop 4σ, take 4σ, flat from day 3
  (calib +6.4%, Sharpe 0.65, t 1.30). 2026: -10.3% (Sharpe -2.30, before costs -1.88), avg 26%
  invested; stops 54 (-$15.8k), takes 41 (+$10.5k), flat 317 (-$5.1k).
- 2026-11-16, user replaced option C with a pre-earnings run-up: long at the 16:00 close after
  supportive news when earnings are a few days away; exit TP / SL / momentum. Book v4:
  `config/news_book_v4.yaml`, `tc.news.book_v4`, `scripts/news_book_v4.py`,
  `scripts/news_earnings_hist.py` (item 2.02 from 2014-10 -> `news_earnings_hist`, cached EDGAR),
  `tests/test_news_book_v4.py` (4 pass). Expected earnings date = same quarter last year + 364d
  (point in time). Calibration fit (16 rules): only 92 entries in 4 years (sent_x_mat > 0.65 and
  2-5 days before), -0.6%, Sharpe -0.35; earnings exits 46 trades +$1.5k (70% hit), momentum
  exits 37 trades -$2.1k (16% hit). Frozen (`book_v4_frozen.txt`) but 2026 NOT run: asked the
  user whether to widen on calibration first (threshold 0.5, momentum exit on/off).
- Ways to improve the LLM itself (user asked 2026-11-16; saved for later, none started).
  Everything is fit on 2016-19 only and tested once on 2026:
  1. Inputs: full article text, dedupe repeat stories, drop price-recap items ("shares up 2%
     premarket"), add as-of-09:00 price context. Highest value: ask whether the news is a
     SURPRISE vs what is already priced in, since the gap captures most of the move.
  2. Prompting: ask for a probability / expected move instead of sentiment; reason first, then
     the number; ensemble prompts or models. A rescore is about $3-9 per period on DeepSeek.
  3. Model choice: compare bigger models (configs exist in `config/`); use older-cutoff
     models so 2024 also counts as unseen (cheapest way to get more clean years).
  4. Calibration layer: a small regression from the LLM outputs to returns, fit on 2016-19.
  5. Fine-tuning (LoRA): needs GPUs + new deps (torch; ask first per rule 10) and worsens
     contamination. Pretraining from scratch is not feasible at useful quality; small
     date-cutoff research models exist ("TimeMachineGPT"-style), availability unchecked.
  Recommended: 1 (surprise framing) + 4, together with option B.

## Latest: 2026-11-09

**Investigator variant built (user's request: LLM digests, asks what is missing, then calls tools).**
- `src/tc/agents/investigator.py`, `scripts/run_investigator.py` (`--year --first --cost-cap`,
  cap required), config `investigator` (max_steps 11, max/min tool calls 6/1). New tool
  `company_fundamentals` (`src/tc/tools/fundamentals_tool.py`): quant v2 KPIs, filed before the
  decision date. Unmasked only. Tests: 243 pass, ruff clean.
- Protocol enforced in code: digest (facts, open questions) first and alone; each tool call
  names its question; >= 1 tool call; final marks each question answered/partly/unanswered.
- Pilot fixes, from live failures: model put digest+final or digest+tool in one reply
  (correction now says nothing was recorded and asks for the digest alone); digests ran 9-10
  facts against an unstated cap of 8 (cap now 12 and stated in the prompt).
- 5-event 2024 pilot: 5/5 scored, $0.043/event, 2.4 tool calls/event (plain agent 1.3),
  4.8 open questions/event. company_fundamentals used once. Model marks some questions
  "answered" that its tools cannot answer (guidance vs consensus): over-claiming to watch.
- Optimized before the full run (user-approved, process-only, no new data): tool descriptions
  state what each tool cannot answer (`TOOL_LIMITS`, investigator only; plain-agent prompts
  unchanged, tested); answered/partly needs an ok tool call linked to that question, else sent
  back; `max_corrections` 2. Pilot rerun: 5/5, $0.055/event, 3.0 calls/event, 10 of 23
  questions honestly unanswered (ADBE guidance now unanswered). company_fundamentals unused.
- **Prompt frozen** after that pilot; file hashes in `reports/investigator_2024_frozen.txt`.
  Do not tune on 2024 outcomes. Full 2024 run launched with --cost-cap 2.75 (spent before it
  ~$0.93). Output: `reports/investigator_2024.md`, `_runs.jsonl`, `_stdout.txt`.
- **Full 2024 result** (`reports/investigator_2024.md`): first attempt ran out of API credit at
  event 10 (script now stops cleanly on API errors); user added credit and it finished.
  48 events, 47 scored (BAC 2024-04-16 failed at the correction limit), $2.22 fresh, 2.6 tool
  calls/event. IC 0.364 vs plain agent 0.435 on 46 paired events; hit 63.0% vs 65.2%; same
  direction on 41 of 46. No gain from investigating with these tools. 100 of 215 questions
  unanswered. 42/48 events needed a correction (36 unbacked "answered", 22 two-objects); 17
  hit the limit of 2. Session API spend about $3.40 by the meter.
- **Quant v3** (no LLM; v2 unchanged): v2 + beat/miss dummies (double beat base; in line =
  miss) + gross_margin_trend KPI (TTM gross margin vs prior TTM, 8 contiguous quarters;
  GrossProfit or revenue minus cost of revenue; revenue industries only) + `ana_net_rev`
  (FMP `grades`, (up-down)/actions in 90 days before release date). `scripts/ingest_grades.py`
  (24 FMP calls; datasets analyst_grades, analyst_grade_counts). grades-historical (from
  2018-12) and snapshot endpoints are not used: cannot be fit on 2016-2019 / look-ahead.
  Result IC v1/v2/v3: 2015 0.065/0.016/0.176; 2020-23 -0.157/-0.047/0.031; 2024
  0.195/0.032/0.197. Hit rates stay 44-52%. "EPS beat, revenue miss" coefficient fit on only
  4 calibration events but holds later. ana_net_rev IC positive every period, fading
  (0.14 to 0.02). Gross-margin trend: mostly wrong sign; missing for CVX, CCL, part of ABBV.
- **Quant v4 / v4+** (`src/tc/backtest/quant_v4.py`, config `quant_v4`, set before results):
  fit on ret_reaction, calibration-percentile ranks, beat/miss merged to rev_miss, ridge with
  lambda by leave-one-year-out inside 2016-2019, centred. v4+ adds prior_20d_ret,
  trailing_abs_reaction, prior_sue. Report now has 95% bootstrap CIs and a pooled test row.
  Pooled test IC vs ret_reaction: v4 0.265 [0.16, 0.37]; vs ret_tradable: v4 0.032 [-0.09, 0.16].
- **Key finding 2026-11-09:** `ret_reaction` is prior close -> decision-day OPEN, i.e. the
  overnight gap, which happens before decision_ts and cannot be traded. Every arm's IC against
  it measures "understands the news", not a tradable edge. Against ret_tradable (open->close)
  all arms are ~0: 2024 agent 0.068, all-tools 0.023, investigator 0.046, quant v4 -0.027.
  The process map makes ret_reaction primary for H1/H2/H8 on purpose (memorization of the
  reaction), so this is not a bug, but reports must not present ret_reaction IC as an edge.
  Discuss with the user: which return each hypothesis and each report should use.
- **Event-window study** (`scripts/analyze_event_windows.py` -> `reports/event_windows.md`,
  module `tc.analysis.event_windows`; free; 494 events 2015-2024, no window reads 2025):
  gap is 2.9x a normal day's move, day 0 1.7x, day 1 1.3x, then normal. Market explains 8% of
  gap variance, ~40% from day 1 on; the +2.1% raw drift over days 21-60 is mostly market
  (+0.3% beta-adjusted, not significant). No reliable reversal. **Only robust continuation:
  day 1** (day-0 close to day-1 close): gap IC +0.23 calib, +0.22 test; follow-the-gap
  +0.23%/+0.35% per trade (t 2.2/3.2), before 5 bp costs. Days 6-20 continuation in calib
  only. 2024 agent IC days 6-20 +0.36 on 47 events: one year, many windows tested, unconfirmed.
- **Day-1 arm** (`tc.analysis.day1`, `scripts/run_day1_arm.py` -> `reports/day1_arm.md`; free;
  equal-size direction trades, day-0 close to day-1 close minus SPY, 10 bp round trip plus a
  20 bp stress). IC vs day 1: gap 0.23, quant v4 0.16, agent (2024) 0.06, investigator 0.00.
  Follow the gap, test years: +0.25%/trade (t 2.3) at 10 bp, +0.15% (t 1.4) at 20 bp;
  calibration +0.13% (t 1.2): weaker than the gross study suggested. Gap only when quant v4
  agrees: test +0.43% (t 2.8), survives 20 bp, but calibration +0.10% (t 0.9): not confirmed in
  fit years, treat as unproven. 2024: agent filter adds nothing; the LLM's information is in
  the gap. Nothing here is a strategy yet; needs the larger universe.
- **Backtesting concluded 2026-11-10 (user asked to conclude; picks recommended, to freeze
  before any post-cutoff test):** LLM arm = plain agent, unmasked (2024 gap IC 0.434, best,
  simplest, cheapest; investigator and all-tools add cost, no gain; differences within noise).
  No-LLM benchmark = quant v4 (pooled test gap IC 0.265 [0.16, 0.37]; v4+ no better and loses
  2015). Tradable baseline = day-1 follow-the-gap; candidate to confirm = gap only when quant
  v4 agrees (test only, not in calibration). No variant has a tradable edge from the open
  confirmed. Backtests stay closed on the 13 names until the universe expands.
- **LLM capability audit** (`scripts/llm_capability_audit.py` -> `reports/llm_capability_audit.md`,
  rerunnable for any scored year): IC by window (gap, 1-day, 3-day, day 0, day 1), beat/miss
  baseline, within-double-beat IC (+0.49 [0.20, 0.72], the LLM's clearest value), extraction
  accuracy (EPS 43/46, revenue 40/46), tool-use agreement, and the documented finding: no
  tradable edge from the open for the LLM; the small day-1 effect is beat/miss and the gap.
- **Confident-only portfolio** (`tc.analysis.portfolio`, `scripts/run_portfolio.py` ->
  `reports/portfolio.md`; rules in config `portfolio`, set before results). Primary hold
  (open of day 0 to close of day 1): agent confident book 2024 +3.3%, Sharpe 0.30 (12 trades)
  vs equal-weight 13-name basket +18.7%, Sharpe 1.31; quant v4 tails test years 2020-24
  -13.6%, Sharpe -0.05 vs basket +81.2%, Sharpe 0.59. Agent 20-day hold looked good (+34.6%,
  per trade +1.9% hedged) but 12 trades, non-primary, pre-cutoff: unconfirmed.
- **Live scoring scheduled 2026-11-10 (user's go-ahead).** Live had stopped 2026-11-05 when API
  credit ran out (5 events scored; Nov 6-10 opens lost: 16 8-Ks missed_open). Windows Task
  Scheduler folder `\TC-Live\`, weekdays, run `scripts\live_task.cmd`: Score-Morning 8:30 and
  9:10 AM, Score-Evening 5:30 and 8:30 PM, Settle 6:30 PM, Consensus 7:00 PM (next session).
  WakeToRun + StartWhenAvailable; triggers end 2026-12-11 (Settle 2026-12-31). Interactive
  logon: runs only while the user is logged on (locked is fine), laptop not shut down, wake
  timers enabled. Late runs are safe (consensus always targets the next session; score skips
  missed opens). Test run 12:04 ET: exit 0, $0. Output: `reports/live/task.log`.
  Remove with: `Unregister-ScheduledTask -TaskPath "\TC-Live\" -TaskName * -Confirm:$false`.
- **Live health check 2026-11-10 19:40 ET.** Unclean shutdown 11-08 21:23 (rebooted 11-09 18:54,
  before the tasks existed); sleep 11-10 ~18:12-19:27 made Settle and Consensus start late
  together at 19:32. Score runs 12:04/17:30 exit 0, nothing to score. **Nasdaq API now 403
  (Akamai Access Denied)** on both calendar and historical: Settle failed all 5 scored events
  (price_error 5; not time-sensitive), Consensus failed (0x1; no `live_consensus_2026-11-11.csv`,
  manual rerun 19:37 also 403). Effect: Nov 11 pre-market reporters will log
  no_prerelease_consensus. Live tally: 5 scored, 46 missed_open, 12 no_prerelease_consensus,
  2 intraday, 1 followup; all 16 8-Ks since 11-06 past decision time, none scoreable. API credit
  still out, so any scoreable event would fail at the LLM call.
- **Live restart 2026-11-11 14:20 ET.** Anthropic credit back (1-token call OK). Nasdaq API
  still 403 for the project's httpx client (consensus and settle both fail); do not work around
  the bot block, use a permitted source. User: drop the missed Nov 5-6 events, target after-close
  reporters. FMP calendar returns [] and FMP covers only some symbols (AMAT is premium-only).
  Last-year 2.02 timing from cached EDGAR (Nov 7-17, 2025: OXY, CSCO, AMAT after close) suggests
  no S&P after-close reporter on Nov 11. Wrote `config/live_consensus_2026-11-12.csv` by hand
  from FMP `stable/earnings`: CSCO 2026-11-12 after hours, EPS est 1.33 (raw JSON in
  `data/reference/live/`). Scored Thu 5:30/8:30 PM if the laptop is on. The 7 PM `--next-session`
  job now skips 11-12 (file exists). Settle for the 5 scored events still needs a price source.
- **Live agent moved to Qwen3 via OpenRouter, 2026-11-12 (user: much cheaper, lower score
  accepted, live is practice).** `scripts/live_task.cmd` now runs `live_score.py --config
  config/qwen3-235b-2507.yaml` with `--env-file ..\.env --env-file .env` (key in `VIP/.env`).
  `live_score.py` requires the agent's own `api_key_env` at startup (was hard-coded
  ANTHROPIC_API_KEY). The 5 Nov 4 scores are Claude; every record carries `model`, so live
  analyses must split by it. Cost ~$0.0007/release vs ~$0.05 for Claude live; OpenRouter
  balance $3.15 on Nov 12. Caveat: in 2026 Qwen made 0 tool calls and scored 41/44 positive.
  Dry run OK (CSCO consensus row present). Deck slides 8, 12, 13 + notes updated
  (`Agentic_AI_Presentation_story.pptx`; Nov 11 copy `_story_2026-11-11.pptx`).
  Note: weekly report's "46 events missed" includes 30 Nov 4 opens passed at launch; the
  credit outage cost 16 (Nov 6-10), as the deck says.
- **Deck updated 2026-11-11 for the Nov 12 presentation** (`reports/agentic/build_deck.py`;
  Nov 5 version kept as `Agentic_AI_Presentation_2026-11-05.pptx`, `script_2026-11-05.md`).
  Slides 1, 6, 8, 10-13 and their notes now show full 2024 (IC by window from
  `llm_capability_audit.md`, portfolio, day-1, live outages). Those numbers are hard-coded
  from the reports, not from `figures_data.load()`. Build with system python (needs lxml,
  python-pptx) and `PPTX_SKILL` set. Then restructured as a story (user's request): `STORY`
  order, titles Finding 1 (reads the news, market first), Finding 2 (timing doesn't rescue it:
  all 4 pre-set holds vs basket; 20-day Sharpe 1.25 vs 1.31, flagged as chosen after the fact),
  Finding 3 (skill or memory), The Real Test: Live, What Would Settle It. Written to
  `Agentic_AI_Presentation_story.pptx` (`DECK_OUT` env) because the main file was open in
  PowerPoint.
- **Trade optimization arm built 2026-11-11 (user: the last required arm, reported).**
  `src/tc/analysis/trade_opt.py` (pure rules, `tests/test_trade_opt.py`, 13 tests),
  `src/tc/data/alpaca.py` (SIP 1-min bars incl. extended hours, cached; tz via polars, no
  tzdata), `scripts/run_trade_opt.py` -> `reports/trade_opt.md`, `reports/trade_opt_trades.csv`.
  Config `trade_opt` + `alpaca`, set before results; each rule runs once vs baseline (open d0 ->
  close d1). Rules: E1 close entry if gap agrees, E2 underreaction, E3 after-hours at EDGAR
  acceptance + latency (1/5/10/30/60; never before the filing), E4 30 min after open, X1
  SPY-hedged holds 0/1/5/20, X2 vol stop/target, X3 trailing, X4 fade, S1 vol/conviction size.
  Agent confident 2024 (12): baseline Sharpe 0.30; E4 0.56; X1 day 0 0.60, day 20 0.77; E3@10
  -0.11; basket 1.31; no t > 1.8. Measured: median 66% (amc, n 15) / 37% (bmo, n 17) of the
  close->open move is done at EDGAR acceptance (newswire first), so E3 cannot catch the gap.
  Quant v4 check: E1 helps in 2016-19 (t 1.73), flat in 2020-24. Next per user: rerun on
  post-cutoff Jan-Oct 2026 (not ingested) and live; no 2016-19 agent scoring. Deck slide 10
  now shows this arm. 287 tests pass, ruff clean.
- **Consistency + post-cutoff + more models, 2026-11-11 evening.**
  - Trade-opt consistency (minute bars for quant v4 2016-24, bootstrap CIs, per-period table):
    the 2024 "winners" are noise (E4 beats baseline 7/13 periods, X1 day 0 5/13; every agent
    CI spans 0). Robust: 64% (amc, n 183) / 58% (bmo, n 171) of the close->open move is done at
    EDGAR acceptance.
  - Claude scored 2023 (48/50) and 2026 (42/44). MISTAKE: runs used the default stability
    repeats (~200 extra runs) and drained the Anthropic credit; always pass `--stability 0`.
    **Anthropic credit is out: top up before CSCO live scoring (Thu Nov 12 evening).**
  - 2026 ingested: `date_range.end` -> 2026-11-10 (main config). `build.py` guard: lookbacks
    and return windows never read the sealed year (counted, null). Pre-2025 rows unchanged
    (backup `data/backup/events_2026-11-11_before_2026_ingest.parquet`). 44 usable 2026 events
    (all for the 13 names). **Open: `tests/test_config.py` asserts 2015-2025 per the process
    map and now fails; user to decide (update process map + test, or another approach).**
  - Claude gap IC 2023 +0.46*, 2024 +0.43*, 2026 +0.25 [-0.10, +0.54]: drops after the
    cutoff, not significant. Day-1 IC 2026 +0.32*. Agent confident book 2026 Sharpe 1.31 vs
    basket 0.97 (20 trades, CI spans 0). `reports/cross_model_ic.md`, `reports/trade_opt.md`.
  - OpenRouter (key in `VIP/.env`; run with `--env-file ../.env --env-file .env`):
    `OpenAICompatBackend` gained Bearer key, provider routing (one provider, one quantization,
    no fallbacks, in the pin) and retries. `scripts/make_model_configs.py` writes
    `config/deepseek-v3.2.yaml` (GMICloud fp8), `deepseek-v3-0324.yaml` (GMICloud fp8),
    `qwen3-235b-2507.yaml` (Parasail fp8, has logprobs for H6). `run_agentic_arm.py --tag`
    keeps outputs apart. Qwen 2024: never calls tools, 47/48 scores positive, gap IC -0.06.
- **Six models, 2026-11-11 night** (`reports/cross_model_ic.md`; configs from
  `scripts/make_model_configs.py`; always `--stability 0`). Gap IC 2023/2024/2026: Claude
  .46*/.43*/.25, Gemini 2.5 Flash .43*/.17/.05, DeepSeek V3-0324 .30*/.11/.04, Llama 4 Scout
  .26/.05/.02, GPT-4.1-mini .22/-.04/.06, Qwen3 .19/-.06/.12. 6/6 read 2023 better than 2024;
  beat/miss (no LLM) did better in 2024 (.29 vs .16), so not a harder year: fits memory that
  grows with post-event coverage (recall ladder). Deck slide 11 rewritten to this.
  - Cheapest tiers fail the JSON protocol: GPT-4.1-nano 65-80%, Gemini Flash-Lite 35-50%
    malformed (schema breaker); trails in `reports/failed_protocol/`. Partial runs of the first
    picks in `reports/partial/`.
  - DeepSeek v3.2 is host-dependent: GMICloud (retired the model mid-run) ran it with reasoning
    (4.6k output tokens/event, gap IC +.05); AtlasCloud without (330 tokens, -.31*). Excluded
    from findings. TODO: pin the reasoning mode explicitly in every OpenRouter config.
  - Refused future-date requests: v3.2 (GMICloud 3, AtlasCloud 1+), Gemini Flash 3. Claude 0.
- **Deck revamped 2026-11-12 (user's request)**: 18 slides, Claude as the subject and every arm
  framed as one of five tests (formula / digging / trading / skill-or-memory / live).
  Architecture + LLM merged; sentiment slide removed; new: how it thinks (CSCO 2024-02-15
  transcript), right-and-wrong examples, quant arm (v1-v4+), audit, investigator, trading
  windows, model metrics (hit rates, confidence, up-call share computed from run logs + event
  table). CVX example now uses the full-run score (-0.45), not the pilot's (-0.55). "Share done
  at EDGAR acceptance" now 57-62% on 392 events (current trade_opt.md). Pre-revamp copies:
  `*_2026-11-12_before_revamp.*` in `reports/agentic/`.
  Then consolidated to 14 slides (`Agentic_AI_Presentation_story_v2.pptx`, written under a new
  name because the main file was open): job merged into "how it thinks"; quant arm + audit =
  Test 1; windows + trade rules = Test 3; model metrics + six-model IC = Test 4. Slide 3 notes
  explain temperature 0 and the point-in-time check. Script ~2,100 words (~15 min).
- Q&A from earnings calls: agreed as the next data source, as an optional tool in its own
  variant. Blocked on a source (FMP transcripts 402); ask NYU about WRDS Capital IQ transcripts
  and I/B/E/S forward estimates. Needs per-event call-time check vs decision_ts.

## Earlier: 2026-11-06, second session

Tests: 232 pass, ruff clean. No commits yet.

**Superseded the bank/non-bank split below with industry-specific KPIs (user's direction:
"industry specific analysis so it can be intuitive"; user chose the signed composite).**
- `financials.industries` in config: 9 SIC-based industries (bank, software_internet,
  tech_hardware, retail, energy, pharma_biotech, aerospace_industrial, travel_leisure, and an
  explicit `general` catch-all), each with its own KPIs. `financials.kpis`: 11 KPIs, each with
  a fixed sign and a one-line reason (e.g. retail inventory growth minus sales growth, sign -).
  New tags: deferred revenue, customer deposits, backlog (RPO, tagged from 2018).
- Score = mean of sign x z(KPI), z fit per industry on calibration_window (min 8 rows), clipped
  at 3, needs >= 2 usable KPIs. One pooled OLS: ret_tradable ~ sue + rev_surprise + fund_score.
- Coverage: every one of the 13 names' events gets a score (ADBE problem gone: software has no
  inventory KPI). Missing KPIs counted per industry in `reports/quant_v2.md`.
- Result: still no edge. 2024 IC v2 0.032 vs v1 0.195; score alone ~0. The fitted fund_score
  coefficient is negative, i.e. in 2016-2019 the composite pointed the wrong way. The report's
  "does the fixed sign hold?" table shows which KPIs agree with their sign; most single-name
  industries flip between calibration and after. BA backlog is unused (RPO starts 2018: 2
  calibration rows). CCL's 2023-24 scores sit at the +3 clip (post-COVID rebound vs 2016-19).

**Built: quant arm v2, step 1 (EDGAR XBRL financials). No LLM cost.**
- `src/tc/data/xbrl.py` (parse `companyconcept`, SIC), `EdgarClient.concept_facts` / `.sic`,
  `ingest_financials` (also runs inside the full ingest). Datasets `xbrl_facts`, `company_sic`.
- `scripts/ingest_financials.py`: EDGAR only; logs to `xbrl_ingest_log` (not `ingest_log`, which
  the data checks read). Ran on all 96 config symbols: 95 CIKs, ~100k facts, cached.
- `src/tc/features/financials.py`: facts from 10-Q/10-K filed strictly before the release date
  (so always the prior quarter), latest filing wins for restatements, Q4 = FY minus 9M YTD,
  YoY pair uses the first tag with both periods. Non-banks: revenue growth, operating-margin
  change, inventory and receivables growth. Banks (SIC 6021/6022/6029/6035/6036): loan, deposit,
  NII growth, provision change / loans. Config section `financials` (tag lists verified live).
- `src/tc/backtest/quant_v2.py`: one OLS per group on calibration_window; features clipped +/-1.
  `scripts/run_quant_v2.py` writes `reports/quant_v2.md`; `run_agentic_arm.py` now adds a
  "Quant v2" row to the variant table.
- Result on the 13 names: v2 IC ~0 everywhere (2024: -0.035 on 43 events, v1 sleeve 0.195).
  Bank model fits on 45 rows with 7 terms; treat as plumbing only.
- Missing, counted not imputed: ADBE has no inventory tag (43 events, structural: software);
  bank loan tags have small gaps at CECL transitions 2020-2023 (12 events); ABBV receivables 3.

**Open for the user (new):** ADBE and other no-inventory firms lose every v2 score. Options:
drop inventory from the non-bank set, or a "reports inventory" indicator with growth 0 when the
firm never tagged it (needs an OK under rule 6), or keep as is.

## Earlier on 2026-11-06

**Built (2026-11-05/06)**
- All-tools variant `src/tc/agents/full_evidence.py` (`--full-evidence`): code calls every tool, model scores once.
- Anthropic prompt caching (`agentic_analyst.prompt_cache: true`), cache tokens priced in `CostMeter`. Confirmed live.
- `run_agentic_arm.py` flags: `--stability N`, `--no-masked` (writes `*_unmasked` files so the pilot trail is kept).
- Quant sleeve signal factored into `tc.backtest.book.baseline_signal()`; arm report now has a "Quant sleeve (no LLM)" row.
- Deck (13 slides) updated for agent role, tools, sentiment contrast, quant sleeve. Still shows the 10-event pilot.

**2024 result, unmasked, 48 events** (`reports/agentic_arm_2024_unmasked.md`), spend $3.63:
agent IC 0.434 / hit 66.0%; all-tools IC 0.364 / 62.5%; quant sleeve IC 0.195 / 41.7%.
Quant predicts down on all 48 (negative intercept, tiny surprise coefs). 2024 is pre-cutoff: LLM numbers are an upper bound.
Gotcha: `max_output_tokens` (1024 -> 2048 on Nov 5) is in the LLM cache key, so pilot runs did not replay.

**Next build (user-directed, no LLM cost): quant arm v2, a new arm; keep the 2-input sleeve as reference**
1. Company financials from EDGAR XBRL (as filed, with filing date). Use per-tag `companyconcept`, not full
   `companyfacts` (huge files filled the disk). Prior-quarter 10-Q/10-K only: current-quarter numbers are not
   filed at decision_ts. Tag fallbacks needed (bank loan tags change 2020 with CECL; revenue tags change ~2018).
   FMP statements and sec-api (`SEC_API_KEY`) as cross-checks only (FMP restates).
   Sector algos: banks = loan growth, deposit growth, NII growth, provision change; others = revenue growth,
   margin change, inventory and receivables growth.
2. Sector macro from FRED/ALFRED vintages (`FRED_API_KEY`), proposed, **awaiting user OK**:
   Financials H.8 loans, C&I, deposits + 10y-2y; Consumer retail sales (+ nonstore for AMZN);
   Tech IP computers/electronics + computer new orders; Energy WTI; Industrials aircraft orders; Healthcare none.
   All sectors: market return, VIX. Feature = change over the quarter, values published before decision_ts.
3. Only 13 names have events (7 sectors, 1 name in 4 of them): per-sector models infeasible; expanding the
   universe is recommended.

**Open questions for the user**
- Sector macro table OK?
- Decision backlog: (i) LLM decision ledger (append-only per scored event), (ii) project decision log, or both?
- Proposal conflict: quant baseline line 242 (SUE, rev, implied move) vs line 106 / process map (adds prior 20d
  return, trailing abs reaction).
- Combined quant+LLM arm: on hold (user).
- Masking leaks company names (6 of 10 pilot runs): fix before any masked run.
- Risk arm needs 2016-2019 LLM scores (~$15) and values for masking_shift, reduce/reject_quantile,
  mixed_band_multiplier.

## State at handoff

| Item | Status |
|---|---|
| Phase 0 scaffold | Done. uv project, `config/config.yaml`, ruff and pytest set up |
| Phase 1 ingest code | Built and tested on mocked HTTP. **Never run on live data** |
| Phase 2 data checks | Built and tested on mocks. `reports/data_checks.md` not generated yet |
| Phases 3 to 7 code and H9 arm | Built 2026-10-30 at the user's request and tested on synthetic data and fake models only. **Nothing has run on real data or a real model.** Phase gates still hold: `run_pipeline.py` refuses to pass CHECKED without `confirmed: true` |
| Real-data runs | Not started. Phase 3 is gated on user confirmation of Phase 2 |
| Phase 7 runner | Built 2026-11-02: `scripts/run_backtest.py --arm baseline\|analyst`, `tc/backtest/book.py`, `tc/backtest/run.py`, `shares_outstanding` ingest. Tested on synthetic data only. **No real backtest has run** |
| Tests / lint | `uv run pytest`: 187 pass. `uv run ruff check .`: clean |
| Pre-registration | Draft: https://claude.ai/artifact/AX3UCup44aTWnnCWpWxEKi . Not signed; has open items |
| Git | `git init` done, **no commits** (commit only when the user asks) |
| `data/`, `reports/` | Do not exist yet |

### Blocker

`.env` has no `EDGAR_USER_AGENT`, so every script fails at startup (CLAUDE.md rule 5; this is intended). The user must add something like `EDGAR_USER_AGENT=Name email@nyu.edu`. Do not invent one.

Run scripts with `uv run --env-file .env python scripts/...`. uv does not load `.env` on its own, and plain `uv run python scripts/run_checks.py` (as written in CLAUDE.md) will fail on secrets.

## What was built

```
config/config.yaml        every parameter; loader has no defaults (extra=forbid)
src/tc/config.py          pydantic config, require_env, startup() requires EDGAR_USER_AGENT
src/tc/data/http.py       RateLimiter (thread-safe), get_with_retry (429/5xx, backoff)
src/tc/data/cache.py      DiskCache; key = sha256(source, endpoint, version, url, params minus apikey); caches 200/402/404
src/tc/data/fetch.py      Fetcher: cache-first GET, redacts secrets from bodies, counts network vs cache hits
src/tc/data/fmp.py        FmpClient; FmpResult status ok/empty/restricted; 402 -> restricted, not an exception
src/tc/data/edgar.py      ticker map, submissions incl. filings.files[] pages, 8-K Item 2.02 filter, index parse, EX-99.1 text
src/tc/data/text.py       stdlib HTML -> text, tables as pipe text, merges "$" "%" ")" cell fragments
src/tc/data/store.py      parquet per (dataset, symbol) under data/parquet/, DuckDB views
src/tc/data/ingest.py     run_ingest: constituents, SPY prices, then per symbol: earnings, prices x2, splits, profile, transcripts, news, CIK, EDGAR
src/tc/checks/data_checks.py   five checks -> reports/data_checks.md with front matter `confirmed: false`
scripts/ingest.py, scripts/run_checks.py
tests/                    unit tests + test_ingest_e2e.py (mocked ingest -> checks -> report, second run 0 network calls)
```

Datasets written: `fmp_earnings`, `prices` (split-adjusted), `prices_unadjusted`, `splits`, `profile`, `edgar_8k` (with `exhibit_status` ok / missing_index / no_press_release / missing_document), `ingest_log` (one file per run; checks use the latest `run_ts`). Restricted or unverified FMP responses are stored as `raw_json`.

## Decisions made (dates are 2026-10-28)

- **Docs moved** into `docs/` so the CLAUDE.md paths resolve. The proposal is `docs/Project_Proposal_v4.md` (there is no PDF). The build/pilot/agent-layer prompts are in `docs/prompts/`.
- **`guidance_change` includes `withdrawn`.** The build prompt was edited to match the process map.
- **pyyaml approved** as a dependency.
- **No bs4/lxml.** HTML parsing uses the stdlib.
- **sec-api.io (`SEC_API_KEY`) not used.** The user mentioned it. It doesn't supply transcripts or news (the real gaps), and plain EDGAR already covers 8-Ks and acceptance times. It's acceptable later as an httpx spot-check of exhibit extraction, with no SDK.
- **Fixed universe instead of the full S&P 500.** The user chose 100 companies on a sector × size grid. This deviates from the proposal and must be stated in the Oct 30 pre-registration.
- **Agentic Analyst arm added (2026-10-30, user's decision)** as exploratory H9. Kept out of the main signal and positions. Built ahead of the pilot review that `claude_code_prompt_pilot.md` asks for, at the user's request. H9 must go in the pre-registration.

## FMP plan access (live probe 2026-10-28)

| Endpoint | Result |
|---|---|
| `earnings?symbol=X&includeReportTimes=true` (no `limit`) | 200, full history back to 1985 |
| `earnings` with `limit` > 5 | 402. Never send `limit` |
| `historical-price-eod/full` | 200; split-adjusted `open/high/low/close`; 2013 to 2025 in one call |
| `historical-price-eod/non-split-adjusted` | 200; raw prices but the fields are named `adjOpen/adjClose` |
| `profile` (has `cik`), `splits` | 200 |
| `historical-sp500-constituent`, `sp500-constituent` | 402 |
| `earning-call-transcript`, `earning-call-transcript-dates` | 402 |
| `news/stock` | 402 |
| `earnings-calendar` with historical `from` | 402 |

The FMP docs site blocks WebFetch. curl with a browser User-Agent worked for some pages (e.g. `/developer/docs/stable/earnings-calendar`) and then started returning 403.

## Challenges and open issues

1. **No transcripts or news on the FMP plan.** H8 needs `coverage_30d`, and news is its pre-registered source, with GDELT as the cross-check. The Analyst sees press releases only. Options: upgrade FMP, or make GDELT the primary coverage source. This is the user's call.
2. **No historical constituents.** Data check 4 will fail by design, and the universe is a fixed list (see next steps).
3. **FMP `time` (bmo/amc) is null for older rows** (all of JPM 2013 to 2025). BMO/AMC must come from EDGAR `acceptance_et`.
4. **EDGAR `acceptanceDateTime` timezone is assumed, not confirmed.** It has a `Z` suffix but is believed to be Eastern wall-clock. It is stored as naive `acceptance_et`. Data check 3 prints an hour-of-day histogram: most filings should land pre-open or post-close. If many fall in 09:30 to 16:00, it is UTC and the parsing must change.
5. **Check 4's known index changes are from memory** (`known_index_changes_verified: false` in config). Verify them before relying on the check.
6. **The current universe in config is a hand-picked placeholder:** 90 current S&P members, chosen with today's knowledge (look-ahead bias). Replace it as described in step 2 below.
7. **Transcript and news response shapes are unverified** (restricted). The ingest stores dates and news as `raw_json`; parse them only after verifying the shape.
8. **Pre-registration locks Oct 30, 2026; live scoring starts Nov 4.** The pilot (`docs/prompts/claude_code_prompt_pilot.md`) was meant to supply an effect size for the power analysis and has not been run.
9. **No pre-registration document exists in the repo,** and `calibration_window` in config is still null.
10. **No model is configured.** `analyst` and `agentic_analyst` `base_url` and `model` are null, and the OpenAI-style backend is tested on mocks only. There is no Anthropic or other paid backend yet.
11. **Null research settings block their step by name** (`auditor.*`, `risk.*`, `backtest.position_unit`, LLM prices). They were left null on purpose: set them before results.
12. **Inputs nothing produces yet:** `config/mask_meta.yaml` (per-symbol names, products, executives), `config/cutoffs.yaml`, the `event_flags` dataset (non_recurring, macro_same_day; without it every position is zero, `missing_input`), the `coverage` dataset, and `below_median_cap` for the backtest.
13. **Design choices made while building, to confirm:** counterfactuals are rule-based, while the proposal says an LLM rewrites them. A beat with maintained guidance has no playbook row, so it is `unclassified` with no trade. `withdrawn` guidance counts as a cut. An unknown recall answer does not flag the gate. Shorts are allowed in every row, per the formula, though the playbook mentions them only on the cut/miss row.
14. **Masking limits:** only dollar figures matched to a known current and prior value become growth rates; others become `[AMOUNT]`. Bare numbers under 1,000 and the consensus EPS line stay visible and could help identify a company.
15. **Not built:** live data feed for the Nov 4 window (`tc/live/log.py` is the log only), Alpaca, JEV, the token-probability probe, OLMo labels, the calendar-date fallback for releases missing from EDGAR (counted as `unmatched_earnings_rows`), and the `reports/repo_audit.md` from Stage A.
16. **The recall ladder cannot see 2025,** because sealed rows have no returns. A cutoff inside or after 2025 would not be measurable before unsealing.

## Direction change (user's decisions, 2026-11-02)

- **The truly agentic agent is the main focus of the project.** The Analyst, Auditor and Risk Manager become its tools. **The research question and H1 to H9 do not change.** This supersedes "exploratory, kept out of the main signal" below and in the proposal's architecture section, which has not been edited yet.
- **Authority: bounded agent.** It picks its tools, how to investigate, and whether to trade. Code still enforces: the Auditor runs before any trade; it may shrink or skip the Risk Manager's size but never exceed it; point-in-time and the 2025 seal stay. **Not built yet:** today the loop has data tools only and returns a score. It also needs a `run_backtest.py` arm.
- **Model: Claude Sonnet 4.6 at temperature 0** (replaces the same-day NYU open-weight choice). Only models below 4.7 on API version `2023-06-01` accept temperature, so do not move it to a newer model without an explicit exception to rule 4. There is no seed and no dated snapshot id; `model_revision` records the alias and API version. `AnthropicBackend` uses plain httpx and no fallback model. One live call passed on 2026-11-02. Prices are $3/$15 against the $100 cap.
- **Scope: 2015 pilot first** (scores, cost, throughput, no trades; 2015 is outside the 2016 to 2019 calibration window, so it cannot produce positions). `run_agentic_arm.py` has no year option yet: it needs one that skips the pre/post sample draw and the cutoffs file. Masked runs need `config/mask_meta.yaml`, which nothing produces.
- **Gemini: second model for H5** once the user confirms NYU gives API access. `OpenAICompatBackend` has no auth header yet. H6 token probabilities need an open-weight model, which Claude and Gemini are not.
- **Blocker: FMP stopped at exactly 250 calls on 2026-11-02** with 429 "Limit Reach". That matches a 250-per-day cap, and the reset time is unconfirmed. The proposal's "already paid" looks wrong for this key. Remaining need is about 760 calls for the survey and 600 for a 100-name ingest. The user must choose: upgrade, wait about 6 days, or replace FMP in the survey with EDGAR public float and SIC codes (a change from the agreed size method).
- **Bigger blocker, same day: this FMP key restricts prices by symbol.** Of 107 tickers answered, 96 returned 402 "value set for 'symbol' is not available" and 11 returned prices (AAPL, ABBV, ADBE, AMZN, BA, BAC, C, CCL, COST, CSCO, CVX), so waiting out the daily cap does not fix it and the "wait" option above is wrong. MSFT and JPM also work. EDGAR has no prices or consensus. The user asked to use EDGAR for everything it can supply, and must choose a price and consensus source; WRDS (CRSP, I/B/E/S) is recommended if NYU access is confirmed. Survey code has not been moved to EDGAR yet.
- **EDGAR survey findings (probes only):** 127 of 499 tickers are missing from `company_tickers.json`. `browse-edgar` by ticker returns wrong companies for reused tickers (ALTR, PX, XL), so do not use it. SEC Financial Statement Data Sets for 2014 (`sub.txt`, `instance` prefix) resolve 473 of 499 with historical names and SIC, but give false matches (GS, PG, ES, EMC), so matches need a check before use. `companyconcept` `dei:EntityPublicFloat` can replace shares x price for size and cost tiers.
- **Universe:** `fja05680/sp500`, commit `a2430f2`, snapshot 2014-12-24, 499 tickers. `scripts/build_members.py` stopped at the FMP limit after about 100 to 150 tickers. Re-running resumes from the cache. It writes no output until it finishes, and `tc/universe/members.py` has no unit tests yet. `config.universe.symbols` is still the 90-name placeholder.
- **EDGAR timestamps are UTC, not Eastern.** Verified live on MSFT and JPM and fixed in `edgar.py`, which resolves open issue 4 above. Only those two symbols have been ingested. Their parquet predates the fix, so re-run ingest (the cache makes it free).
- **LLM requirements added to the shared backend and the agent:** seed, max output tokens, model revision in the cache key, served-model check, truncation failure, per-step prompt hashes, run timestamp. `run_agentic_arm.py` now applies the cost cap and schema breaker and logs masked and stability runs as they happen.

## Backtest first (user's priority, 2026-11-02)

The user wants a real backtest before anything on the not-built list (item 15).

- **Baseline arm runs with no LLM:** OLS of `ret_tradable` on SUE, revenue surprise and implied move, fit on `calibration_window`, sized with `risk.*`. Design chosen 2026-11-02 to confirm; the proposal names the baseline but not how to trade it. `implied_move` has no source, so it is dropped and reported.
- **Cost tiers:** FMP `historical-market-capitalization` with a historical `from` is 402 (probed 2026-11-02). `below_median_cap` = unadjusted close x EDGAR XBRL `dei:EntityCommonStockSharesOutstanding`, by filing date, restated for later splits, against that day's universe median. The companyfacts shape is unverified live. Filers reporting by share class have no fact, so their trades are excluded and counted as `missing_cost_tier`.
- **Not applied:** same-day merger and index-change exclusions; no input produces them. The report says so.
- **Blocks the baseline arm:** `EDGAR_USER_AGENT`, Phase 2 confirmation, `calibration_window`, `risk.target_vol`, `risk.band_quantile`, `risk.scale_quantile`, `backtest.position_unit`.
- **Also blocks the Analyst arm:** a model endpoint and prices, `config/mask_meta.yaml`, `config/cutoffs.yaml`, `event_flags`, and the `auditor.*` settings.
- The current universe is the look-ahead placeholder (item 6). A run on it tests plumbing only.

## Next steps, in order

1. **User adds `EDGAR_USER_AGENT`.** Then run ingest on a small subset first: `uv run --env-file .env python scripts/ingest.py --symbols MSFT JPM`. Check the counts in `ingest_log` and `edgar_8k.exhibit_status`, then run the full universe.
2. **Universe selection script (agreed method, waiting on the user's choice of source).**
   - Membership as of 2015-01-02 from one of: Wikipedia's S&P 500 changes table, the GitHub `fja05680/sp500` dataset, or WRDS if NYU licenses it. **Ask which.**
   - Filters before any outcome data: one share class per company, drop BRK.B, require EDGAR 2.02 8-Ks.
   - Size: January 2015 market cap = EDGAR XBRL shares outstanding × FMP unadjusted price; split into terciles.
   - Grid: 11 GICS sectors × 3 size terciles. Allocate sectors in proportion to the index, terciles equally. Seeded random draw of 100 names.
   - Removed companies come in naturally at their real rate. Events count only while the company was a member.
   - Freeze the list. The only allowed replacement is the next draw in the same cell, for data failure.
   - Build it as `scripts/select_universe.py` using httpx and the existing cache, with no new dependencies, and write the result to `config.universe.symbols`.
   - Optional alternative the user hasn't chosen: about 70 names from 2015 plus about 30 added 2016 to 2022, to keep more post-cutoff events.
3. **Run Phase 2:** `uv run --env-file .env python scripts/run_checks.py`. **Stop and report** to the user. Phase 3 waits until they set `confirmed: true` in `reports/data_checks.md`.
4. **Phase 3** (event table) per `docs/process_map.md`: `release_ts` from EDGAR, `decision_ts`, returns minus SPY with the 2025 holdout sealed, baseline, `ewma_vol`, and tests for point-in-time, holdout, timing, and that coverage stays out of features.
5. **Phase 4** Analyst plus the 50-event smoke test. Needs the `anthropic` SDK or plain httpx; ask before adding any SDK.

## Gotchas

- `Fetcher.get(endpoint, url, params)`: `params` are sent as the query string. EDGAR passes `{}` because the URL is part of the cache key.
- `config.yaml` validation rejects `edgar.max_rps` above 9 and any unknown key.
- Tests import helpers via `from tests.conftest import ...` (tests is a package).
- The user's past projects are in `C:\Users\nilee\OneDrive\Desktop\NYU\Q1\` (Ada-Lovelace, v2). `docs/prior_work_report_earnings_build.md` covers what's worth porting.
- `drafts/` holds the superseded v2/v3 scope documents for the energy-futures version. Ignore them.

## Interim 2024 test (user's decision, 2026-11-03)

- Prices are blocked for most names until WRDS (CRSP, I/B/E/S) is processed. Until then the agentic agent is tested on **calendar-2024 releases** of the 13 names the FMP key prices (AAPL ABBV ADBE AMZN BA BAC C CCL COST CSCO CVX MSFT JPM), all S&P members through 2024. 2025 stays sealed, so Q4-2024 releases filed in 2025 are out. The 2015 run follows once WRDS is ready.
- These 13 are survivors picked with today's knowledge: a plumbing and cost test, not a hypothesis test. 2024 is likely pre-cutoff for Sonnet 4.6, so there is no post-cutoff comparison in this run.
- The six names not on the placeholder grid (ABBV BA C CCL COST CSCO) were added to `config.universe.symbols` with a comment.
- Ingest ran for all 13 (FMP 66 network calls). 2024 has 59 Item 2.02 8-Ks, 57 with a press release.
- Phase 2 checks ran: 1, 3, 5 PASS; 2 (transcripts) and 4 (FMP constituents) FAIL as expected. `confirmed: false` until the user signs off.
- Membership file `fja05680/sp500` (commit a2430f2, daily snapshots 1996-01-02 to 2026-08-18) is now in `data/reference/sp500_components.csv`. It can replace FMP for check 4.
- Still to build before the run: event table for 2024, a `--year` option in `run_agentic_arm.py` (skip the pre/post draw and the cutoffs file), and `config/mask_meta.yaml` for the 13 names.
- **Built 2026-11-03:** event table (542 events; 48 usable in 2024 across 12 names), `--year` in `run_agentic_arm.py` (`year_sample`, `render_year_section`, tests), `config/mask_meta.yaml` for the 13 names (all 48 releases mask without error). Citigroup has no 2024 events: it releases before the open but files the 8-K about 10:00, so every event is excluded as intraday. Open issue for the full run.
- **10-event pilot ran 2026-11-03** (`reports/agentic_arm_2024.md`): $3.02 total ($1.23 main runs, $1.79 stability), 71 LLM calls, 12 minutes. 0 leak attempts, 1.3 tool calls per event. MSFT 2024-07-31 truncated at `max_output_tokens: 1024` in 3 of 4 runs; one ADBE masked run failed the schema. Waiting on the user before the other 38 events.

## Live scoring, 2026-11-04

- The original `live_consensus_2026-11-04.csv` names (BKNG SWKS AMGN ANET XYZ AMD IFF AIZ PRU AIG JKHY SMCI MOS) all filed their 2.02 8-Ks on **Nov 3**, 16:03 to 16:33 ET. Their decision time was the Nov 4 open, and none was scored (`reports/live/` empty). Missed window.
- The user picked 13 of today's 24 after-close S&P reporters, one hand-picked set across 9 sectors (not a seeded draw): QCOM APP MSI ALL CPAY MCK EW APA CF ATO TKO EXPE HST. Source: Nasdaq calendar API (FMP calendar returns 3 rows on this plan). Raw JSON in `data/reference/live/nasdaq_earnings_2026-11-04.json`. Consensus EPS from Nasdaq; revenue left blank.
