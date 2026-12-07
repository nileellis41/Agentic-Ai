# Validation: leakage and data errors

Run 2026-11-11 20:03. `uv run python scripts/validate_runs.py`.

| Result | Check | Detail |
|---|---|---|
| PASS | Every release is accepted before its decision time | 0 of 586 events violate it |
| PASS | After-close releases decide on a later day | 0 of 274 |
| PASS | 2025 holdout rows carry no returns or price features | 0 of 48 holdout rows have a value |
| PASS | Holdout flag matches the decision year | 0 mismatches |
| PASS | Post-2025 events whose 60-day vol would reach 2025 have no vol | 12 of 12 Jan-Mar events left null; 12 of 44 post events null overall |
| PASS | No duplicate events | 0 duplicated accessions |
| PASS | Every scored row maps to an event with the same decision time and year | 1038 rows in 22 trails; 0 problems |
| PASS | No trail scores a 2025 holdout event | 0 rows |
| PASS | No event scored twice within a trail | 0 repeats |
| PASS | Point-in-time guard: refused requests returned nothing | 11 refused, 792 answered; refusals are logged, never served |
| PASS | No trade marks a return before its decision day | 0 of 14134 |
| PASS | No trade leg falls in 2025 | 0 of 14134 |
| PASS | Close-entry rule (E1) earns nothing on day 0 | 0 rows |
| WARN | No daily move above 30% (split or bad bar) | 3: CCL 2020-03-12 -31%, CCL 2020-04-01 -33%, CCL 2020-11-09 +39% |
| PASS | Every bar has low <= open <= high | 0 bad bars |
| PASS | Prices run to November 2026 for every symbol | stale: [] |
| PASS | Post-cutoff events have a consensus EPS | 0 of 44 without one |
