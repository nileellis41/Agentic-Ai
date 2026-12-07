# Testing map: how every test fits together (2026-12-06)

One question drives everything: **can an LLM, used only as a risk manager, raise the Sharpe of a
portfolio that is already profitable on its own, and is any gain real reasoning rather than
memory of its training data?**

**Bar before any LLM (user 2026-12-06):** the quant portfolio must beat SPY on return, on
Sharpe, and on both together. Then the LLM is tested on whether it truly reduces risk.
How the portfolios are built and the options for stock selection: `reports/portfolio/quant_techniques.md`.

Every portfolio is tested in three versions, always in this order:

| Version | What it is | Question it answers |
|---|---|---|
| **Static** (A) | the simplest holding of the same assets, rebalanced when it drifts | the baseline |
| **Quant rules** (B) | A + quantitative rules (signals, risk targeting) | do the rules make it better? |
| **Quant rules + LLM risk manager** (C) | the LLM reads text (earnings releases, filings, news, Fed text) about what B holds and may **cut or veto** a position, **trim** total exposure, or **call a rebalance** early. It can never add, enlarge or flip a position. | does the LLM raise B's Sharpe? |

C is tested only on a B that passed its profit gate, and only on periods after the model's
training cutoff (Llama 3.1 70B: cutoff Dec 2023, so 2024 and 2026; Qwen as a second model).
2025 is sealed: never read, never scored.

## The books

| Portfolio (file letter) | Assets | Quant rules | Role | Status |
|---|---|---|---|---|
| **Stock-picking portfolio** (F) | 95 S&P names (11 sectors) | momentum + low volatility, top 30, inverse-vol weights, 10% vol target | **core candidate** | run 2026-12-06 |
| **Balanced multi-asset portfolio** (M) | US stocks, Treasuries 7-10y, TIPS, IG, HY, gold | inverse-vol weights, trend filter, 8% vol target | **core candidate** | run 2026-12-06 |
| **High-yield credit portfolio** (H) | HY vs Treasuries 3-7y | spread, trend and VIX/MOVE rules | credit sleeve | waits for Bloomberg (12-07) |
| Earnings follow-through trades (E) | 95 names around earnings | follow the gap | event study, reported | needs its data table |
| Earnings options trades (O) | earnings straddles / iron flies | forecast vs implied move | event study, reported | needs its data table |

F and M are compared head to head; the better one (or both, risk-weighted) is the core that C
works on. E and O are not the portfolio. They test whether earnings events carry a tradable
edge, and the same earnings text is one of the LLM's inputs in C.

**Rebalancing** is not on a calendar. A and B rebalance when the portfolio drifts more than a
set distance from its targets (checked daily, traded at the next close). In C the LLM may also
call a rebalance when its reading of the text says risk changed.

## Earlier work (closed, still reported)

The single-event LLM arms (agentic analyst, investigator, news sentiment, 8-K forecasts,
straddles) measured whether models read earnings news well and whether that reading drops after
their training cutoff. They found the models read the news but the market prices it first, and
that accuracy falls after the cutoff (a sign of memory). That is why C uses known-cutoff
open-weight models and judges only post-cutoff periods.

## Where to look

- Dashboard (`start_dashboard.bat`, http://localhost:8601): Portfolio = each book's curve vs
  its baselines; Process = every decision; Data & freeze = what is frozen.
- Rules: `docs/portfolio_prereg.md`. Code: `tc.portfolio` (books), `tc.agents` (Bull, Bear, PM).
