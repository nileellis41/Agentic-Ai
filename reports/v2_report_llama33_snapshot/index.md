# LLM role v2: text_features results (PRELIMINARY SNAPSHOT: PARTIAL RUNS)

**Preliminary snapshot (evaluation.preliminary_snapshot).** These runs were still going when scored: llama-3.3-70b 2,723 of 3,920 events. Events run in order (text_features by ticker, then filing date), so a partial run covers the first tickers alphabetically, not a random sample. No verdict; the full runs replace these numbers.

## 1. Event funnel

![funnel](funnel.png)

No input: {'section_missing': 137, 'missing_prior_year_filing': 6}. Outcome status of valid answers: {'ok': 1496, 'window_past_data_end': 44, 'window_in_sealed_year': 43, 'missing_price': 2} (window_in_sealed_year: the 60-day window reaches 2025, which stays sealed; window_past_data_end: 2026 filings without 60 trading days of prices yet).

## 2. Coverage by year and form

![coverage](coverage.png)

Full tables: `C:\dev\NYU\VIP\Agentic Ai\reports\coverage\coverage.md`.

| node | form | run | skipped_over_limit |
|---|---|---|---|
| event_classifier | 10-K | 12 | 0 |
| event_classifier | 10-Q | 25 | 0 |
| event_classifier | 8-K | 98 | 0 |
| text_features | 10-K | 575 | 334 |
| text_features | 10-Q | 2476 | 257 |

## 3. IC by model and year vs the TF-IDF control

Signed Spearman IC per calendar month (months with fewer than 10 events skipped and counted), mean over months; t = mean / (sd / sqrt(months)). Signs declared before scoring (evaluation.text_features_ic_sign; control -1). Only years after each model's training cutoff count.

![ic](ic_by_model.png)

### llama-3.3-70b: post-cutoff years [2024, 2026]

| year | feature | groups | groups_below_min | mean_ic | t_stat | hit_rate |
|---|---|---|---|---|---|---|
| 2024 | customer_concentration_change | 2 | 5 | 0.204 | 8.142 | 1.000 |
| 2024 | going_concern | 0 | 5 | - | - | - |
| 2024 | guidance_change | 5 | 5 | 0.034 | 0.288 | 0.800 |
| 2024 | impairment_or_restructuring | 5 | 5 | 0.114 | 0.775 | 0.400 |
| 2024 | new_risk_factor | 5 | 5 | 0.183 | 1.526 | 0.800 |
| 2024 | sim_change_mdna | 5 | 5 | -0.005 | -0.062 | 0.800 |
| 2024 | sim_change_risk_factors | 1 | 3 | 0.391 | - | 1.000 |
| 2024 | tone_change | 5 | 5 | 0.107 | 0.837 | 0.600 |
| 2026 | customer_concentration_change | 2 | 3 | 0.026 | 0.215 | 0.500 |
| 2026 | going_concern | 0 | 3 | - | - | - |
| 2026 | guidance_change | 5 | 3 | 0.089 | 1.137 | 0.800 |
| 2026 | impairment_or_restructuring | 5 | 3 | 0.117 | 0.734 | 0.600 |
| 2026 | new_risk_factor | 5 | 3 | -0.035 | -0.241 | 0.400 |
| 2026 | sim_change_mdna | 5 | 3 | -0.162 | -2.067 | 0.200 |
| 2026 | sim_change_risk_factors | 1 | 3 | 0.088 | - | 1.000 |
| 2026 | tone_change | 5 | 3 | -0.037 | -0.275 | 0.400 |

Incremental IC over the controls (10-K: sim_change_mdna, sim_change_risk_factors, v1_composite_z; 10-Q: sim_change_mdna, v1_composite_z; pooled post-cutoff years):

| feature | groups | mean_ic | t_stat | hit_rate |
|---|---|---|---|---|
| guidance_change | 10 | 0.026 | 0.449 | 0.700 |
| new_risk_factor | 10 | 0.180 | 2.561 | 0.800 |
| impairment_or_restructuring | 10 | 0.188 | 1.401 | 0.600 |
| going_concern | 10 | 0.033 | 0.575 | 0.500 |
| customer_concentration_change | 10 | -0.026 | -0.461 | 0.400 |
| tone_change | 10 | 0.067 | 0.992 | 0.700 |

## 4. Pass / fail per model

Rule (evaluation.text_features_pass_rule): mean IC > 0 with t > 2 in each post-cutoff year scored, and positive incremental IC over the similarity control and the V1 factors. The verdict comes from models.primary; the other models are robustness checks (evaluation.pass_rule_unit). V1's composite score stands in for the three V1 factors the rule names. Expected by chance: evaluation.chance_pass_method (tests treated as independent).

**no verdict, preliminary snapshot of partial runs (llama-3.3-70b: 2723 of 3920 events); no verdict, primaries pending (missing: llama-3.1-70b, qwen2.5-72b)** (evaluation.partial_model_reporting)

| set | models | tests | passed | expected by chance | passing |
|---|---|---|---|---|---|
| primary | - | 0 | 0 | 0.000 | - |
| robustness | llama-3.3-70b | 5 | 0 | 0.018 | - |

**llama-3.3-70b**

| feature | years | years_pass | incremental_ic | incremental_pass | status | p_chance |
|---|---|---|---|---|---|---|
| customer_concentration_change | 2 | False | -0.0262 | False | fail | 0.0109 |
| going_concern | 0 | - | - | - | not evaluable | - |
| guidance_change | 2 | False | 0.0256 | True | fail | 0.0017 |
| impairment_or_restructuring | 2 | False | 0.1882 | True | fail | 0.0017 |
| new_risk_factor | 2 | False | 0.1798 | True | fail | 0.0017 |
| tone_change | 2 | False | 0.0673 | True | fail | 0.0017 |

## 5. Invalid and cut-off rates

![rates](rates.png)

| model | node | ran | invalid | invalid_rate | valid_strict | valid_strict_rate | cut_off | cut_off_rate |
|---|---|---|---|---|---|---|---|---|
| llama-3.3-70b | text_features | 2088 | 503 | 0.241 | 1063 | 0.509 | 13 | 0.006 |

## 6. The TF-IDF control alone on real outcomes

Non-LLM, sign declared before scoring (-1: more change, lower excess return). Every scorable in-scope filing.

| year | feature | groups | groups_below_min | mean_ic | t_stat | hit_rate |
|---|---|---|---|---|---|---|
| 2016 | sim_change_mdna | 10 | 2 | 0.120 | 1.418 | 0.600 |
| 2017 | sim_change_mdna | 9 | 3 | 0.009 | 0.113 | 0.333 |
| 2018 | sim_change_mdna | 9 | 3 | 0.011 | 0.107 | 0.556 |
| 2019 | sim_change_mdna | 9 | 3 | -0.069 | -0.788 | 0.444 |
| 2020 | sim_change_mdna | 9 | 3 | -0.035 | -0.505 | 0.444 |
| 2021 | sim_change_mdna | 9 | 3 | 0.109 | 0.925 | 0.667 |
| 2022 | sim_change_mdna | 8 | 4 | 0.018 | 0.202 | 0.500 |
| 2023 | sim_change_mdna | 10 | 2 | -0.033 | -0.583 | 0.500 |
| 2024 | sim_change_mdna | 7 | 3 | 0.154 | 4.041 | 1.000 |
| 2026 | sim_change_mdna | 7 | 1 | -0.133 | -3.829 | 0.000 |
| all | sim_change_mdna | 87 | 27 | 0.016 | 0.604 | 0.506 |
| 2016 | sim_change_risk_factors | 1 | 10 | -0.057 | - | 0.000 |
| 2017 | sim_change_risk_factors | 2 | 10 | 0.191 | 10.312 | 1.000 |
| 2018 | sim_change_risk_factors | 1 | 11 | 0.054 | - | 1.000 |
| 2019 | sim_change_risk_factors | 2 | 9 | -0.058 | -0.614 | 0.500 |
| 2020 | sim_change_risk_factors | 1 | 10 | 0.168 | - | 1.000 |
| 2021 | sim_change_risk_factors | 1 | 10 | -0.057 | - | 0.000 |
| 2022 | sim_change_risk_factors | 1 | 10 | -0.095 | - | 0.000 |
| 2023 | sim_change_risk_factors | 1 | 10 | 0.059 | - | 1.000 |
| 2024 | sim_change_risk_factors | 1 | 7 | 0.063 | - | 1.000 |
| 2026 | sim_change_risk_factors | 1 | 5 | 0.258 | - | 1.000 |
| all | sim_change_risk_factors | 12 | 92 | 0.055 | 1.483 | 0.667 |

Filings that run vs skipped over the token limit:

| subset | filings | feature | groups | groups_below_min | mean_ic | t_stat | hit_rate |
|---|---|---|---|---|---|---|---|
| runs | 2888 | sim_change_risk_factors | 10 | 89 | 0.045 | 0.732 | 0.700 |
| runs | 2888 | sim_change_mdna | 79 | 35 | -0.002 | -0.079 | 0.519 |
| skipped_over_limit | 572 | sim_change_risk_factors | 10 | 43 | 0.123 | 1.916 | 0.700 |
| skipped_over_limit | 572 | sim_change_mdna | 11 | 82 | 0.020 | 0.210 | 0.455 |

## 7. Run settings

| model | label | commit | register | events | event_set | max_input_tokens | max_output_tokens | max_model_len | serving |
|---|---|---|---|---|---|---|---|---|---|
| llama-3.3-70b | hf-6f6073b423013f6a7d4d9f39144961bfbfbc386b-bf16 | 8bdfcb3e2bdfdbd42578753939af797d43bb4002 | e9bea408488b | 3920 | c63dabc3984c | {"text_features": 31488, "event_classifier": 31488} | 2048 | 33,536 | {"gres": "gpu:h200:2", "dtype": "bfloat16", "weights": "bf16"} |

## 8. Limitations

- Universe: the current 95 names, chosen today: survivorship bias (base_book.universe; until WRDS).
- Skipped tail: filings whose prompt is over the token limit on any model are not scored by any model; section 6 shows whether the control behaves differently on them.
- 2025 is sealed: no 2025 filing, price or outcome is read; filings whose 60-day window reaches 2025 have no outcome.
- 2026: filings without 60 trading days of prices yet have no outcome now; they are scored in a later pass after a price refresh.
- Training cutoffs (models.training_cutoff) are still to be verified on each model card.
- Register items not yet approved (pending or confirm): llm_roles.text_features.cleanup_details (confirm); llm_roles.alert_explainer.enabled (pending); llm_roles.alert_explainer.answer_enum (pending); llm_roles.alert_explainer.documents (pending); llm_roles.alert_explainer.lookback_days (pending); llm_roles.alert_explainer.max_input_chars (pending); llm_roles.alert_explainer.action_map (pending); llm_roles.event_classifier.going_concern_label_unit (confirm); llm_roles.macro_override.design (confirm); evaluation.pass_rule (confirm); graph.gate.signal (pending); graph.gate.thresholds (pending); book_builder.E.windows (confirm); book_builder.E.vix_gate_window (confirm); book_builder.E.ratio_gate (confirm); book_builder.E.band_on_gated (confirm); book_builder.E.gross_cap (confirm); book_builder.E.final_gate (confirm); book_builder.E.pass_test (confirm); book_builder.E.variants (confirm); book_builder.O.windows (confirm); book_builder.O.vix_gate_window (confirm); book_builder.O.ratio_gate (confirm); book_builder.O.band_on_gated (confirm); book_builder.O.gross_cap (confirm); book_builder.O.final_gate (confirm); book_builder.O.pass_test (confirm); book_builder.O.variants (confirm); book_builder.H.windows (confirm); book_builder.H.vix_gate_window (confirm); book_builder.H.ratio_gate (confirm); book_builder.H.band_on_gated (confirm); book_builder.H.gross_cap (confirm); book_builder.H.final_gate (confirm); book_builder.H.variants (confirm); book_builder.vix_gate_min_days (confirm); hpc.token_count_host (confirm); sleeves.hy_cash (confirm); sleeves.intl.short_fill (confirm); sleeves.intl.mx_unhedged (confirm); sleeves.macro.fx_pairs (confirm); sleeves.equity.overlap_tolerance (confirm); sleeves.equity.fmp_adjustment (confirm); sleeves.equity.surprise_filter_limit (confirm); sleeves.equity.surprise_filter (confirm); sleeves.equity.auditor_multiplier (confirm); sleeves.equity.llm_answers (pending).
