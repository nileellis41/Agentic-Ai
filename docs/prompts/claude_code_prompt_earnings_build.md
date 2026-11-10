# Claude Code prompt: Temporal Contamination study, earnings build (Phase 0 to 4)

## Context

We are building the research pipeline for "Temporal Contamination in LLM Earnings Signals" (proposal v4). Research question: does an LLM agent's backtest edge on S&P 500 earnings releases survive past the model's training cutoff, and can an Auditor agent measure the memorized part and remove it before capital is deployed?

Test bed: S&P 500 earnings events 2015 to 2025, point-in-time constituents. Text per event: earnings press release (8-K Item 2.02, Exhibit 99.1, from SEC EDGAR) and call transcript (FMP). Baseline: SUE (standardized EPS surprise), revenue surprise, implied move where available. Daily bars only.

This prompt covers the start of the build only: scaffold, data layer, data checks, event table, and the Analyst interface with a 50-event smoke test. Do not build the Auditor, Risk Manager, backtest engine or full LLM runs yet.

## Hard constraints

1. **Point-in-time everywhere.** Every row carries the timestamp at which it became public. No feature may use data timestamped after the event's decision time. Write a test that fails if any feature timestamp exceeds decision time.
2. **2025 holdout is sealed.** Events with decision time in 2025 get `holdout = True`. No code path computes or reads 2025 returns unless `--unseal-holdout` is passed. Default off. Test this.
3. **Cache every external call.** FMP, EDGAR and LLM responses are cached on disk keyed by a hash of (endpoint or model, version, params or prompt, input). Re-runs hit the cache. Never refetch what is cached unless `--refresh` is passed.
4. **LLM determinism.** Temperature 0, pinned model name and version, log API version, timestamp, prompt hash and raw output for every call.
5. **Secrets from env only.** `FMP_API_KEY`, `ANTHROPIC_API_KEY` (or other vendor). EDGAR requires a `User-Agent` header with name and email: read from `EDGAR_USER_AGENT`. Respect EDGAR's 10 requests/second limit.
6. **No fallback models or silent defaults.** If data is missing, record it as missing and count it in the data-check report. Do not impute.
7. **Check FMP docs for exact endpoints.** Do not guess endpoint paths; verify each against the current FMP API documentation before writing the client, and record the endpoint used in the cache metadata.

## Stack

Python 3.11+, `uv`, `pydantic` v2, `polars` (or pandas), `duckdb`, `parquet` storage, `httpx` with retry and rate limiting, `pytest`, `ruff`. Config in `config/config.yaml`.

## Repo layout

```
contamination-earnings/
  config/config.yaml
  src/tc/
    data/
      fmp.py            # FMP client: constituents, calendar, surprises, transcripts, prices, news
      edgar.py          # EDGAR: 8-K Item 2.02 index, Ex. 99.1 text, acceptance timestamps
      cache.py          # disk cache keyed by request hash
      store.py          # parquet + duckdb views
    events/
      build.py          # event table builder
      returns.py        # reaction, tradable, drift windows; market-adjusted
      baseline.py       # SUE, revenue surprise, trailing abs earnings move
      coverage.py       # 30-day post-event news counts
    llm/
      client.py         # vendor-agnostic client; open-weight via vLLM or OpenAI-compatible server; paid via API
      schema.py         # pydantic output schema
      analyst.py        # prompt assembly, retrieval of prior-quarter release, scoring
    checks/
      data_checks.py    # the five checks below, writes reports/data_checks.md
  scripts/
    ingest.py
    run_checks.py
    build_events.py
    smoke_analyst.py
  tests/
  reports/
  data/                 # gitignored
```

## Phase 0: scaffold

- Create the layout, `pyproject.toml`, ruff and pytest config, `.gitignore` (data/, cache/, .env), `README.md` with setup steps.
- `config.yaml`: date range 2015-01-01 to 2025-12-31, holdout year 2025, cost assumptions (5 bp large cap, 10 bp below median cap), EWMA lambda 0.94 and 60-day window, coverage window 30 days.

Acceptance: `uv run pytest` passes on an empty test suite; `ruff check` clean.

## Phase 1: data ingestion

Build clients and ingest to parquet:

| Dataset | Source | Key fields |
|---|---|---|
| Historical S&P 500 constituents | FMP | symbol, date added, date removed |
| Earnings calendar | FMP | symbol, date, time (bmo/amc), fiscal period |
| EPS and revenue actuals and estimates | FMP | actual, estimate, number of analysts if available |
| Transcripts | FMP | symbol, fiscal period, date, call time if stored, text |
| Daily OHLCV, adjusted and unadjusted | FMP | open, close, volume; SPY included |
| News articles per symbol | FMP | published timestamp, title, source |
| 8-K filings with Item 2.02 | EDGAR | CIK, accession, acceptance datetime, Ex. 99.1 text |

- Map ticker to CIK with EDGAR's company tickers file; handle ticker changes via FMP symbol history where available and log unmapped names.
- Strip HTML from Ex. 99.1 to plain text; keep tables as pipe text.
- Ingestion is resumable and idempotent.

Acceptance: ingestion runs for a 20-name sample end to end; row counts logged per dataset.

## Phase 2: data checks (stop and report after this phase)

`scripts/run_checks.py` writes `reports/data_checks.md` with pass/fail and numbers:

1. Consensus EPS present for at least 90% of S&P 500 events from 2015 on (report by year).
2. Transcript coverage by year, and whether call times exist or only dates.
3. EDGAR 8-K Item 2.02 dates match FMP earnings dates within one trading day on a random 200-event sample.
4. Constituent history reproduces known additions and removals for a 20-name sample (list them in the report).
5. Daily bars: open and close present for every event day; count gaps.

After writing the report, **stop and summarize the results to me**. Do not proceed to Phase 3 until I confirm.

## Phase 3: event table

One row per (symbol, fiscal period) for point-in-time S&P 500 members:

- `release_ts`: EDGAR acceptance time; fall back to calendar date plus bmo/amc only if EDGAR is missing, flagged.
- `decision_ts`: AMC → next session open; BMO → same-day open.
- `transcript_usable`: true only if the call ends before `decision_ts` (if call times are unavailable: true for AMC, false for BMO).
- Returns, all minus SPY over the same window: `ret_reaction` (last close before release to first open after), `ret_tradable` (open to close of decision day), `ret_drift` (decision-day close to close of day +5).
- Baseline: SUE (surprise scaled by the stock's trailing 8-quarter surprise std, min 4 quarters), revenue surprise, trailing 8-quarter average absolute reaction, prior 20-day return.
- `coverage_30d`: news count in [release, release + 30 days]. This is an outcome-side variable for H8 only; never a model input. Add a test that it is excluded from all feature sets.
- `ewma_vol` from returns before `decision_ts`.
- Exclusion flags: same-day merger announcement, index change, split.
- `holdout = decision_ts.year == 2025`; holdout returns stay null unless unsealed.

Acceptance: event table builds for the full universe; tests cover point-in-time, holdout sealing, BMO/AMC timing, and that coverage never enters features.

## Phase 4: Analyst interface and smoke test

- `schema.py`: `score` in [-1, 1], `confidence` in [0, 1], extracted `eps_actual`, `revenue_actual`, `guidance_change` (raised, maintained, lowered, withdrawn, none), `rationale` (string, max 80 words). Validate with pydantic; invalid output is retried once, then logged as failed.
- `analyst.py`: input capped near 3,000 tokens: press release headline table and guidance section, prior-quarter release summary, consensus figures, and transcript prepared remarks only when `transcript_usable`. Prompt asks for credit-agnostic equity reaction scoring.
- `client.py`: one interface, two backends: OpenAI-compatible endpoint (for vLLM-served OLMo, Llama 3.1 8B or Qwen 2.5 7B on NYU HPC) and a paid vendor API. Model, version and backend come from config.
- Masking and counterfactual variants: define the function signatures and docstrings only (`mask(text, meta) -> str`, `counterfactual(text, meta, flip) -> str`). Do not implement yet.
- `scripts/smoke_analyst.py`: score 50 events from 2018 to 2019 (pre-holdout) with one configured model, write outputs to cache and `reports/smoke_analyst.md` with schema pass rate, score distribution and 5 sample rationales.

Acceptance: 50-event smoke run completes; schema pass rate reported; a second run makes zero LLM calls (cache hit).

## Out of scope for this prompt

Auditor tests, OLMo corpus labeling, recall ladder, Risk Manager, backtest engine, JEV integration, live scoring, Alpaca. These come after pre-registration locks on Oct 30.

## Working style

- Work phase by phase. After each phase, run tests and give a short summary: what was built, what failed, open questions.
- Ask before adding any dependency not listed above.
- Keep functions small and typed. No notebooks for pipeline code.
