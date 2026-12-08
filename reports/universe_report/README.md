# Universe sleeves report (B6, 2026-12-08)

**No results yet: every sleeve is blocked.** The Bloomberg files the sleeves need are not on
this machine (`reports/universe/audit.md`). The graphs, the sleeves' agents, the combined book,
the experiment runner, the rule study, the placebo and the equity LLM harness are built and
tested on synthetic data; the tables below fill in when `data/parquet/universe/<sleeve>/` exists
and `scripts/run_experiment.py experiments/rule_study.yaml` is run. Derived results only:
no raw Bloomberg data appears in this folder.

## Graphs (all LangGraph StateGraphs, same node functions)

```mermaid
flowchart LR
    S([pass: event / week / date x instrument]) --> G{gate<br/>equity events only}
    G --> B[Bull] & R[Bear]
    S -.->|sleeves, HY: gate off| B & R
    TF[text_features<br/>version C only, pre_cases] -.-> B & R
    B --> PM[PM]
    R --> PM
    PM --> RM[Risk Manager<br/>only shrinks]
    RM --> AU[Auditor<br/>active only with LLM evidence]
    AU --> BK[book node:<br/>position, turnover]
    BK --> CB[[sleeve book: inverse-vol / tilt<br/>combined book: risk parity, 10% vol, gross 2.0]]
```

| Section | Status |
|---|---|
| A vs B per sleeve (equity, HY, intl bonds, US rates, FX, commodities) | blocked (no data) |
| Combined book vs SPXT and 60/40 | blocked |
| Window tables, drawdowns, contributions, correlations | blocked |
| Rule study, placebo, cost stress | built; blocked on data |
| Equity B vs C (LLM) | harness built and run on stub answers; real answers need a Torch run |

## Limitations

- Returns for bonds, FX and commodities are built from yields, forwards and curves (no traded
  total-return series), with no cross-currency basis.
- Missing series (reports/universe/audit.md "known not pulled").
- No LLM version C results yet.
- 2025 sealed: nothing dated 2025 is read; 2026 is reported separately.
