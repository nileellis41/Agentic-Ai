# Session handoff (last session: 2026-11-06)

Read `CLAUDE.md`, then this file, then `docs/process_map.md` as needed. The user wants building to move fast: fix small doc conflicts inline and stop only at hard gates (CLAUDE.md stop points, new dependencies, research-design decisions).

## Latest: 2026-11-09 (read this first)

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
