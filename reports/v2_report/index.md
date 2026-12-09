# LLM role v2: text_features results (DRY RUN)

**Dry run.** Every answer below comes from a stub backend that returns random valid answers with a fixed seed (and invalid and cut-off replies at set rates). It checks the pipeline and the layout; the numbers carry no information. Keys still at `confirm` were read for this dry run: .

## 1. Event funnel

![funnel](funnel.png)

No input: {'section_missing': 137, 'missing_prior_year_filing': 6, 'no_filing': 135}. Outcome status of valid answers: {'ok': 2645, 'window_in_sealed_year': 73, 'window_past_data_end': 72, 'missing_price': 2} (window_in_sealed_year: the 60-day window reaches 2025, which stays sealed; window_past_data_end: 2026 filings without 60 trading days of prices yet).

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

### stub: post-cutoff years [2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2026]

| year | feature | groups | groups_below_min | mean_ic | t_stat | hit_rate |
|---|---|---|---|---|---|---|
| 2016 | customer_concentration_change | 8 | 4 | -0.019 | -0.181 | 0.625 |
| 2016 | going_concern | 8 | 4 | -0.061 | -1.303 | 0.250 |
| 2016 | guidance_change | 8 | 4 | 0.068 | 1.077 | 0.750 |
| 2016 | impairment_or_restructuring | 8 | 4 | -0.086 | -1.268 | 0.250 |
| 2016 | new_risk_factor | 8 | 4 | 0.043 | 0.681 | 0.625 |
| 2016 | sim_change_mdna | 8 | 4 | 0.018 | 0.240 | 0.375 |
| 2016 | sim_change_risk_factors | 1 | 10 | -0.063 | - | 0.000 |
| 2016 | tone_change | 8 | 4 | -0.054 | -0.991 | 0.375 |
| 2017 | customer_concentration_change | 8 | 4 | 0.026 | 0.315 | 0.375 |
| 2017 | going_concern | 8 | 4 | -0.129 | -2.531 | 0.250 |
| 2017 | guidance_change | 8 | 4 | -0.091 | -1.585 | 0.375 |
| 2017 | impairment_or_restructuring | 8 | 4 | 0.099 | 1.610 | 0.750 |
| 2017 | new_risk_factor | 8 | 4 | 0.165 | 2.176 | 0.750 |
| 2017 | sim_change_mdna | 8 | 4 | -0.046 | -0.679 | 0.250 |
| 2017 | sim_change_risk_factors | 1 | 11 | 0.122 | - | 1.000 |
| 2017 | tone_change | 8 | 4 | 0.034 | 0.496 | 0.625 |
| 2018 | customer_concentration_change | 8 | 4 | -0.104 | -2.453 | 0.250 |
| 2018 | going_concern | 8 | 4 | 0.097 | 1.249 | 0.625 |
| 2018 | guidance_change | 8 | 4 | 0.018 | 0.342 | 0.625 |
| 2018 | impairment_or_restructuring | 8 | 4 | 0.103 | 1.140 | 0.500 |
| 2018 | new_risk_factor | 8 | 4 | -0.016 | -0.151 | 0.375 |
| 2018 | sim_change_mdna | 8 | 4 | 0.100 | 1.114 | 0.750 |
| 2018 | sim_change_risk_factors | 1 | 10 | 0.082 | - | 1.000 |
| 2018 | tone_change | 8 | 4 | 0.041 | 0.379 | 0.375 |
| 2019 | customer_concentration_change | 8 | 4 | -0.165 | -2.597 | 0.125 |
| 2019 | going_concern | 8 | 4 | 0.019 | 0.336 | 0.500 |
| 2019 | guidance_change | 8 | 4 | -0.037 | -0.493 | 0.500 |
| 2019 | impairment_or_restructuring | 8 | 4 | 0.020 | 0.222 | 0.500 |
| 2019 | new_risk_factor | 8 | 4 | -0.089 | -2.545 | 0.125 |
| 2019 | sim_change_mdna | 8 | 4 | 0.006 | 0.177 | 0.750 |
| 2019 | sim_change_risk_factors | 1 | 9 | 0.059 | - | 1.000 |
| 2019 | tone_change | 8 | 4 | -0.007 | -0.167 | 0.625 |
| 2020 | customer_concentration_change | 8 | 4 | -0.072 | -0.863 | 0.250 |
| 2020 | going_concern | 8 | 4 | -0.116 | -1.446 | 0.250 |
| 2020 | guidance_change | 8 | 4 | 0.028 | 0.300 | 0.750 |
| 2020 | impairment_or_restructuring | 8 | 4 | -0.039 | -0.446 | 0.375 |
| 2020 | new_risk_factor | 8 | 4 | -0.006 | -0.059 | 0.250 |
| 2020 | sim_change_mdna | 8 | 4 | -0.004 | -0.041 | 0.500 |
| 2020 | sim_change_risk_factors | 1 | 9 | 0.264 | - | 1.000 |
| 2020 | tone_change | 8 | 4 | 0.028 | 0.433 | 0.750 |
| 2021 | customer_concentration_change | 8 | 4 | -0.040 | -0.500 | 0.250 |
| 2021 | going_concern | 8 | 4 | -0.104 | -2.623 | 0.125 |
| 2021 | guidance_change | 8 | 4 | -0.022 | -0.292 | 0.500 |
| 2021 | impairment_or_restructuring | 8 | 4 | -0.119 | -1.429 | 0.125 |
| 2021 | new_risk_factor | 8 | 4 | -0.034 | -0.370 | 0.750 |
| 2021 | sim_change_mdna | 8 | 4 | 0.025 | 0.263 | 0.375 |
| 2021 | sim_change_risk_factors | 1 | 8 | -0.215 | - | 0.000 |
| 2021 | tone_change | 8 | 4 | -0.032 | -0.596 | 0.375 |
| 2022 | customer_concentration_change | 8 | 4 | 0.043 | 0.557 | 0.625 |
| 2022 | going_concern | 8 | 4 | -0.003 | -0.060 | 0.375 |
| 2022 | guidance_change | 8 | 4 | -0.033 | -0.593 | 0.250 |
| 2022 | impairment_or_restructuring | 8 | 4 | 0.010 | 0.175 | 0.750 |
| 2022 | new_risk_factor | 8 | 4 | -0.067 | -0.907 | 0.500 |
| 2022 | sim_change_mdna | 8 | 4 | 0.012 | 0.125 | 0.625 |
| 2022 | sim_change_risk_factors | 1 | 9 | -0.099 | - | 0.000 |
| 2022 | tone_change | 8 | 4 | 0.060 | 0.974 | 0.625 |
| 2023 | customer_concentration_change | 8 | 4 | -0.032 | -0.822 | 0.375 |
| 2023 | going_concern | 8 | 4 | 0.001 | 0.019 | 0.375 |
| 2023 | guidance_change | 8 | 4 | 0.023 | 0.515 | 0.375 |
| 2023 | impairment_or_restructuring | 8 | 4 | -0.076 | -0.795 | 0.375 |
| 2023 | new_risk_factor | 8 | 4 | 0.138 | 2.143 | 0.750 |
| 2023 | sim_change_mdna | 8 | 4 | -0.085 | -1.003 | 0.500 |
| 2023 | sim_change_risk_factors | 1 | 9 | -0.067 | - | 0.000 |
| 2023 | tone_change | 8 | 4 | 0.017 | 0.443 | 0.500 |
| 2024 | customer_concentration_change | 5 | 5 | -0.023 | -0.781 | 0.600 |
| 2024 | going_concern | 5 | 5 | -0.077 | -0.633 | 0.200 |
| 2024 | guidance_change | 5 | 5 | 0.052 | 0.585 | 0.600 |
| 2024 | impairment_or_restructuring | 5 | 5 | -0.003 | -0.036 | 0.600 |
| 2024 | new_risk_factor | 5 | 5 | 0.003 | 0.055 | 0.400 |
| 2024 | sim_change_mdna | 5 | 5 | 0.076 | 2.132 | 0.800 |
| 2024 | sim_change_risk_factors | 1 | 6 | 0.100 | - | 1.000 |
| 2024 | tone_change | 5 | 5 | 0.058 | 1.930 | 0.800 |
| 2026 | customer_concentration_change | 6 | 2 | 0.046 | 0.666 | 0.833 |
| 2026 | going_concern | 6 | 2 | 0.051 | 0.736 | 0.667 |
| 2026 | guidance_change | 6 | 2 | -0.016 | -0.173 | 0.333 |
| 2026 | impairment_or_restructuring | 6 | 2 | 0.084 | 0.830 | 0.667 |
| 2026 | new_risk_factor | 6 | 2 | -0.041 | -0.429 | 0.333 |
| 2026 | sim_change_mdna | 6 | 2 | -0.192 | -3.921 | 0.000 |
| 2026 | sim_change_risk_factors | 1 | 4 | 0.482 | - | 1.000 |
| 2026 | tone_change | 6 | 2 | -0.072 | -0.710 | 0.500 |

Incremental IC over the controls (10-K: sim_change_mdna, sim_change_risk_factors, v1_composite_z; 10-Q: sim_change_mdna, v1_composite_z; pooled post-cutoff years):

| feature | groups | mean_ic | t_stat | hit_rate |
|---|---|---|---|---|
| guidance_change | 75 | 0.015 | 0.723 | 0.547 |
| new_risk_factor | 75 | 0.040 | 1.428 | 0.533 |
| impairment_or_restructuring | 75 | 0.006 | 0.223 | 0.453 |
| going_concern | 75 | -0.056 | -2.184 | 0.467 |
| customer_concentration_change | 75 | -0.013 | -0.593 | 0.387 |
| tone_change | 75 | -0.000 | -0.002 | 0.507 |

## 4. Pass / fail per model

Rule (evaluation.text_features_pass_rule): mean IC > 0 with t > 2 in each post-cutoff year scored, and positive incremental IC over the similarity control and the V1 factors. The verdict comes from models.primary; the other models are robustness checks (evaluation.pass_rule_unit). V1's composite score stands in for the three V1 factors the rule names. Expected by chance: evaluation.chance_pass_method (tests treated as independent).

| set | models | tests | passed | expected by chance | passing |
|---|---|---|---|---|---|
| primary | - | 0 | 0 | 0.000 | - |
| robustness | stub | 6 | 0 | 0.000 | - |

**stub**

| feature | years | years_pass | incremental_ic | incremental_pass | status | p_chance |
|---|---|---|---|---|---|---|
| customer_concentration_change | 10 | False | -0.0132 | False | fail | 0.0000 |
| going_concern | 10 | False | -0.0563 | False | fail | 0.0000 |
| guidance_change | 10 | False | 0.0151 | True | fail | 0.0000 |
| impairment_or_restructuring | 10 | False | 0.0061 | True | fail | 0.0000 |
| new_risk_factor | 10 | False | 0.0402 | True | fail | 0.0000 |
| tone_change | 10 | False | -0.0000 | False | fail | 0.0000 |

## 5. Invalid and cut-off rates

![rates](rates.png)

| model | node | ran | invalid | invalid_rate | valid_strict | valid_strict_rate | cut_off | cut_off_rate |
|---|---|---|---|---|---|---|---|---|
| stub | event_classifier | 135 | 38 | 0.281 | 95 | 0.704 | 5 | 0.037 |
| stub | text_features | 3051 | 259 | 0.085 | 2792 | 0.915 | 94 | 0.031 |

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
| stub | stub/random|seed=20261208|invalid=0.05|cutoff=0.03 | 7448747cfff8bc8248f2fec727f0d05bc2386c79-dirty | e9bea408488b | 3920 | c63dabc3984c | {"text_features": 31488, "event_classifier": 31488} | - | - | "stub" |

## 8. Limitations

- Universe: the current 95 names, chosen today: survivorship bias (base_book.universe; until WRDS).
- Skipped tail: filings whose prompt is over the token limit on any model are not scored by any model; section 6 shows whether the control behaves differently on them.
- 2025 is sealed: no 2025 filing, price or outcome is read; filings whose 60-day window reaches 2025 have no outcome.
- 2026: filings without 60 trading days of prices yet have no outcome now; they are scored in a later pass after a price refresh.
- Training cutoffs (models.training_cutoff) are still to be verified on each model card.
- Register items not yet approved (pending or confirm): llm_roles.text_features.cleanup_details (confirm); llm_roles.alert_explainer.enabled (pending); llm_roles.alert_explainer.answer_enum (pending); llm_roles.alert_explainer.documents (pending); llm_roles.alert_explainer.lookback_days (pending); llm_roles.alert_explainer.max_input_chars (pending); llm_roles.alert_explainer.action_map (pending); llm_roles.event_classifier.going_concern_label_unit (confirm); evaluation.pass_rule (confirm); graph.gate.signal (pending); graph.gate.thresholds (pending); book_builder.E.windows (confirm); book_builder.E.vix_gate_window (confirm); book_builder.E.ratio_gate (confirm); book_builder.E.band_on_gated (confirm); book_builder.E.gross_cap (confirm); book_builder.E.final_gate (confirm); book_builder.E.pass_test (confirm); book_builder.E.variants (confirm); book_builder.O.windows (confirm); book_builder.O.vix_gate_window (confirm); book_builder.O.ratio_gate (confirm); book_builder.O.band_on_gated (confirm); book_builder.O.gross_cap (confirm); book_builder.O.final_gate (confirm); book_builder.O.pass_test (confirm); book_builder.O.variants (confirm); book_builder.H.windows (confirm); book_builder.H.vix_gate_window (confirm); book_builder.H.ratio_gate (confirm); book_builder.H.band_on_gated (confirm); book_builder.H.gross_cap (confirm); book_builder.H.final_gate (confirm); book_builder.H.variants (confirm); book_builder.vix_gate_min_days (confirm); hpc.token_count_host (confirm); sleeves.hy_cash (confirm); sleeves.intl.short_fill (confirm); sleeves.intl.mx_unhedged (confirm); sleeves.macro.fx_pairs (confirm); sleeves.equity.overlap_tolerance (confirm); sleeves.equity.fmp_adjustment (confirm); sleeves.equity.surprise_filter_limit (confirm); sleeves.equity.surprise_filter (confirm); sleeves.equity.auditor_multiplier (confirm); sleeves.equity.llm_answers (pending).
