# Agentic AI for Risk Management: given the right environment, can an LLM evaluate risk?

**Final state (Fall 2026):** start with [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md). Final report:
`reports/agentic/Agentic_AI_Final_Report.docx`; final presentation:
`reports/agentic/Agentic_AI_Final_Presentation.pptx`. The sections below describe the original
(midterm) earnings pipeline, which the final system builds on.

## Original scope: temporal contamination in LLM earnings signals

Does an LLM agent's backtest edge on S&P 500 earnings releases survive past its training cutoff?
Design: [docs/Project_Proposal_v4.md](docs/Project_Proposal_v4.md). Phases and gates:
[docs/process_map.md](docs/process_map.md). Rules: [CLAUDE.md](CLAUDE.md).

## Setup

1. Install [uv](https://docs.astral.sh/uv/), then `uv sync`.
2. `.env` (gitignored) needs:
   - `FMP_API_KEY`
   - `EDGAR_USER_AGENT`, e.g. `Jane Doe jane@example.com` (SEC requires a name and an email)
3. Edit `universe.symbols` in `config/config.yaml`.

## Run

```
uv run --env-file .env python scripts/ingest.py          # Phase 1 -> data/parquet/
uv run --env-file .env python scripts/run_checks.py      # Phase 2 -> reports/data_checks.md
uv run --env-file .env python scripts/run_pipeline.py    # Phases 3-6, smoke set; gated
uv run --env-file .env python scripts/measure_cutoff.py --since 2022-01-01
uv run --env-file .env python scripts/validate_auditor.py
uv run --env-file .env python scripts/run_agentic_arm.py --first 20
uv run --env-file .env python scripts/run_backtest.py --arm baseline   # Phase 7, no LLM
uv run pytest
uv run ruff check .
```

`--symbols AAPL MSFT` limits ingest to a subset; `--refresh` refetches instead of using the cache.
Every FMP and EDGAR response is cached under `data/cache/`, so re-runs make no network calls.

## Layout

```
config/config.yaml     all parameters; no code defaults
src/tc/config.py       config schema, env secrets, startup checks
src/tc/data/           http (rate limit, retry), cache, fetch, fmp, edgar, text, store, ingest
src/tc/checks/         Phase 2 data checks
src/tc/llm/            LLM backend and on-disk completion cache
src/tc/tools/          tool registry; point-in-time data tools
src/tc/events/         Phase 3 event table
src/tc/agents/         Analyst, Auditor, Risk Manager, agentic Analyst loop and arm (H9, exploratory)
src/tc/audit/          residuals, masking, counterfactuals, score, sample-level tests, validation
src/tc/control/        run states, gates, cutoff router, orchestrator, pipeline steps
src/tc/backtest/       Phase 7 P&L, costs, metrics
src/tc/live/           live score log
src/tc/universe/       seeded sector x size universe draw
scripts/               CLI entry points
tests/                 unit tests + mocked end-to-end ingest -> checks
docs/                  proposal, process map, prior-work report, build prompts
```

## FMP plan access (probed 2026-10-28)

| Endpoint | Status |
|---|---|
| `earnings` (full history, omit `limit`), `historical-price-eod/full`, `historical-price-eod/non-split-adjusted`, `profile`, `splits` | 200 |
| `historical-sp500-constituent`, `earning-call-transcript`, `earning-call-transcript-dates`, `news/stock`, `earnings-calendar` with historical `from`, `historical-market-capitalization` with historical `from` | 402 restricted |

Restricted endpoints are cached and recorded as `restricted` in the ingest log; Phase 2 reports them.
