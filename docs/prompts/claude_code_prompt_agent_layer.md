# Claude Code prompt: control plane and agent layer

Read `CLAUDE.md` and `docs/process_map.md` first. They set the rules and phase order for everything below.

## Goal

Align the repo with the process map: verify Phases 0 to 4, then build the control plane, agent contracts, tool registry, the Auditor (Phase 5) and the Risk Manager (Phase 6). Phase 7 (backtest and live scoring) is out of scope for this prompt.

## Stage A: audit the current repo (no code changes)

1. List which Phase 0 to 4 deliverables exist, which pass tests, and which are missing.
2. Check each hard rule in `CLAUDE.md` against the code: point-in-time test, holdout sealing test, cache key excludes `apikey`, `EDGAR_USER_AGENT` check, `coverage_30d` excluded from features, `guidance_change` includes `withdrawn`.
3. Write `reports/repo_audit.md` with a table: deliverable, status, file, gap.

**Stop and report.** If any Phase 0 to 4 gap exists, I decide whether to fix it first.

## Stage B: control plane, contracts, tool registry

Plain Python. No MCP, A2A or LangGraph dependencies. Keep everything typed so a later MCP/A2A wrap is mechanical.

```
src/tc/
  control/
    state.py        # RunState enum and transitions
    orchestrator.py # runs agents in order, enforces gates and circuit breakers
    gates.py        # holdout gate, phase-2 confirmation flag, cost cap, schema-failure-rate breaker
  agents/
    messages.py     # pydantic messages: AnalystOutput, AuditResult, Position
    analyst.py      # wraps existing llm/analyst.py behind the agent interface
    auditor.py
    risk_manager.py
  tools/
    registry.py     # name -> typed callable; tools grouped as data, audit, risk
```

- **State machine:** `INGESTED -> CHECKED -> EVENTS_BUILT -> SCORED -> AUDITED -> SIZED`. Each transition validates its inputs. A run resumes from its last completed state using cached outputs.
- **Gates:**
    - `CHECKED` requires a `confirmed: true` field in `reports/data_checks.md` front matter, set by me.
    - Holdout gate on every read of returns.
    - Cost cap from config.
    - Stop the run when the schema-failure rate exceeds a config threshold.
- **Pre/post-cutoff router:** tags each event `pre` or `post` using the measured cutoff for the model in use. Read it from `config/cutoffs.yaml`. If an entry is missing, raise an error. Do not default to the documented cutoff.
- **Tool registry:** every tool has a name, a typed input model, a typed output model and a docstring. Agents call tools only through the registry. Log every call: tool, input hash, latency, cache hit.

Tests: allowed and forbidden state transitions, each gate blocking, router failing on a missing cutoff, registry rejecting a call with invalid input.

## Stage C: Auditor (Phase 5)

Implement these in `agents/auditor.py` with helpers in `src/tc/audit/`:

1. **Residualize.** Regress the Analyst score on the Phase 3 baseline (SUE, revenue surprise, trailing average absolute reaction, implied move where present, prior 20-day return). Store the residual. Fit only on `calibration_window`.
2. **`mask(text, meta) -> str`.** Strip company name, ticker, product names, executive names, dates and fiscal periods. Convert dollar figures to growth rates using prior-quarter values. Unit tests must cover each identifier type and assert that no identifier survives.
3. **`counterfactual(text, meta, flip) -> str`.** Flip the beat/miss and the guidance direction. Keep the real company and date. Rewrite the numbers consistently, and test that the flipped figures are internally coherent.
4. **Recall probe.** Ask, with no document, how the named company's stock moved after that quarter's report. Parse the answer to up, down or unknown.
5. **Coverage dose-response.** Compute the contamination premium by `coverage_30d` tercile, pre vs. post cutoff. This is analysis only: `coverage_30d` must never reach a prompt or a feature.
6. **Token probability.** Only for open-weight backends that return logprobs. Skip and record this for other backends.
7. **Contamination score and `m_contam`.** Fit thresholds for 1.0, 0.5 and 0.0 on `calibration_window` only, and save them to `reports/auditor_thresholds.json`.
8. **Validation harness** (`scripts/validate_auditor.py`):
    - Positive control: inject the actual next-day move into the context. The Auditor must flag it. Report the detection rate.
    - Negative control: post-cutoff events. Report the false-positive rate.
    - OLMo seen/unseen AUC: implement as an interface only. If corpus labels are not available yet, raise `NotImplementedError` with a clear message.

Run this stage on the existing 50-event smoke set only. Write `reports/auditor_smoke.md`.

**Stop and report**, including the projected call count and cost for the full universe.

## Stage D: Risk Manager (Phase 6)

- The scenario classifier maps the Analyst output to the five playbook rows in `docs/process_map.md`. The classification is rule-based, from `guidance_change`, the EPS and revenue surprise signs, and a non-recurring flag. A config switch enables an LLM classifier, off by default.
- Sizing follows the formula in the process map exactly. `target_vol`, `band` and the gross cap come from config. The band is fit on `calibration_window`.
- Output a `Position` message per event with every multiplier stored, so each position can be decomposed in a report.

Tests:
- Each playbook row maps to the right multiplier.
- `m_contam = 0` gives a zero position.
- `|s| < band` gives no trade.
- `vol_adj` uses only data dated before `decision_ts`.

## Stage E: agentic Analyst arm (H9, exploratory)

The loop, tools, backend and tests exist: `agents/agentic_analyst.py`, `tools/data_tools.py`, `tools/registry.py`, `llm/backend.py`. Stage B extends this registry instead of creating a new one. Still to build:

1. Seeded 300-event sample, half pre and half post cutoff, stratified by year, no 2025. Needs the Phase 3 event table and the measured cutoff.
2. Runner script that requires a set `base_url` and `model` and writes every `AgentRun` to disk.
3. Masked mode, after `mask()` exists: tools locked to the event's symbol, relative dates, masked results.
4. Uncached re-run of 50 events for stability, compared with the fixed Analyst on the same events.
5. `reports/agentic_arm.md`: premium vs. fixed Analyst, leak-attempt rate, stability, failures by reason, tokens.

**Stop and report** cost and throughput on the first 20 events before running the rest.

## Done when

- `uv run pytest` and `uv run ruff check .` pass.
- `reports/repo_audit.md`, `reports/auditor_smoke.md` and `reports/auditor_thresholds.json` exist.
- An end-to-end run on the 50-event smoke set goes from `EVENTS_BUILT` to `SIZED` with zero new LLM calls on the second run.

## Not in scope

Backtest engine, live scoring, Alpaca, the JEV integration, an MCP server, A2A transport, full-universe LLM runs, and anything that unseals 2025.
