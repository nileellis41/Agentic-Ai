# Experiments: rules as configuration

An experiment runs a base and a list of variants through the LangGraph graphs and writes one
comparison table. Code: `tc.experiments.runner`; command:

    uv run python scripts/run_experiment.py experiments/<name>.yaml

## Writing one

```yaml
name: my_study            # folder name under reports/experiments/
family: my_study          # trial-count family: every variant ever run in it counts for the
                          # deflated Sharpe, per book and window
books: [fx, combined]     # tc.experiments.books: equity, hy, intl_bonds, fx, commodities,
                          # combined (synthetic_hy for tests)
variants:                 # the base run (register values) always runs first, as "base"
  - name: no_limits
    rules: {pm_limits: false}                         # decision rules only
  - name: wider_cuts
    overrides: {risk.cut_fractions: [0.0, 0.25, 0.5]} # register keys, this run only
```

- `rules`: the switches of `tc.control.event_graph.Rules` (highvol_gate, size_only_shrinks,
  pm_limits, playbook_no_trade, contam_multiplier). Any other name is refused, so an integrity
  rule (point-in-time, 2025 seal, caching, schema) cannot be switched off.
- `overrides`: any register key except the integrity keys (`decisions.INTEGRITY_KEYS`); applied
  in memory for that run only, never written to `config/decisions.yaml`.
- Output: `reports/experiments/<name>/<run id>/<book>/<variant>/` (manifest.json with run ID,
  register hash, variant, rules; returns.parquet) and `comparison.csv` (return, vol, Sharpe,
  deflated Sharpe, max drawdown, turnover, trades, at evaluation.costs_bp and
  costs_bp_stress, per window). A run never overwrites another.

## Shipped

- `experiments/rule_study.yaml`: spec section 4: all rules on (base), all decision rules off,
  each off alone, on every version B sleeve and the combined book.
- `experiments/equity_llm.yaml`: equity version B vs C on the LLM's 95 names (B-95, C-95);
  needs `sleeves.equity.llm_answers` (a Torch run's folders) for real answers.

No parameter search: a variant tests a rule or a pre-stated value; parameters are fixed or fit
on the fit window only, never changed after seeing test-window or 2026 results.
