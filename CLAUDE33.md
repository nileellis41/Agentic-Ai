# CLAUDE.md

Research pipeline: does an LLM agent's backtest edge on S&P 500 earnings releases survive past its training cutoff, and can an Auditor agent measure and remove the memorized part?

Read before any work:
- `docs/process_map.md`: architecture, phase order, gates
- `docs/Project_Proposal_v4.md`: hypotheses H1 to H9 and design (wins on conflict)
- `docs/session_handoff.md`: current state, decisions, blockers, next steps
- `docs/agents_v2.md`: approved scope extension (2026-12-06, the user is the project's sole lead): Bull/Bear/PM agents, LangGraph, the high-yield test bed. Not a conflict with the proposal; H1 to H9 unchanged
- `docs/agents_v2.md` section 10, Universe sleeves: approved scope extension (Nile 2026-12-08): equity, HY, international bonds, FX, commodities as quant agent books on the LangGraph graph, a combined book, and the equity LLM harness. H1 to H9 unchanged

## Hard rules

1. Point-in-time: no feature may use data timestamped after the event's `decision_ts`. Test it.
2. 2025 holdout is sealed. No code reads 2025 returns without `--unseal-holdout`. Never pass that flag yourself.
3. Cache every external call (FMP, EDGAR, LLM) on disk; cache keys exclude `apikey`.
4. LLM calls: temperature 0, pinned model and version, log prompt hash, raw output, tokens.
5. Secrets from env only. Fail at startup if `EDGAR_USER_AGENT` is missing. EDGAR at 9 req/s max.
6. No silent defaults, fallback models, imputation or partial-JSON salvage. Record missing data and count it.
7. Verify FMP endpoints against current docs before use; record the endpoint in cache metadata.
8. `coverage_30d` is outcome-side. It never enters a feature set or a prompt.
9. Thresholds, bands and the contamination gate are fit on `calibration_window` only.
10. Ask before adding any dependency outside: uv, pydantic v2, polars, duckdb, pyarrow, httpx, pytest, ruff.

## Stop points

- After Phase 2 data checks: report and wait.
- Before any full-universe LLM run: report pilot cost and throughput and wait.
- Any conflict between the process map, the proposal and the code: stop and ask.

## Commands

```
uv run pytest
uv run ruff check .
uv run python scripts/run_checks.py
```

## Style

Small typed functions. No notebooks for pipeline code. After each phase: tests, then a short summary of what was built, what failed, and open questions.
