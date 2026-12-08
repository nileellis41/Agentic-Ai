# Token-limit coverage

Prompts: `data\v2_nodes\prompts`. Every prompt is the whole rendered prompt (system message, user message, chat template, generation prompt), text_features after the cleaned diff (llm_roles.text_features.change_method = cleaned_sentence_diff). An event runs on every model when its highest count over the six served models is within the limit; otherwise it is skipped as over_limit on every model.

Approved limit: llm_roles.text_features.max_input_tokens = llm_roles.event_classifier.max_input_tokens = 31,488 (Qwen2.5-72B native 32,768 - 1,024 output - 256 margin). Reference limits (not approved, for comparison only): 24,000, 48,000. Qwen2.5-72B's native context is 32,768; a limit above about 31,700 would need YaRN, which is not used.

Tokenizers counted: gpt-oss-120b, llama-3.1-70b, llama-3.1-8b, llama-3.3-70b, llama-4-scout, qwen2.5-72b.

## Totals

| node | limit_kind | limit | run | skipped_over_limit | share_run |
|---|---|---|---|---|---|
| event_classifier | reference 24,000 | 24,000 | 135 | 0 | 1.0 |
| event_classifier | approved | 31,488 | 135 | 0 | 1.0 |
| event_classifier | reference 48,000 | 48,000 | 135 | 0 | 1.0 |
| text_features | reference 24,000 | 24,000 | 2,533 | 1,109 | 0.695 |
| text_features | approved | 31,488 | 3,051 | 591 | 0.838 |
| text_features | reference 48,000 | 48,000 | 3,463 | 179 | 0.951 |

Events with no input at all (not counted above): text_features missing_prior_year_filing 6, text_features section_missing 137.

## text_features: run / skipped by year and form

| year | form | approved | reference 24,000 | reference 48,000 |
|---|---|---|---|---|
| 2016 | 10-K | 57 / 33 | 43 / 47 | 79 / 11 |
| 2016 | 10-Q | 242 / 28 | 219 / 51 | 260 / 10 |
| 2017 | 10-K | 64 / 27 | 37 / 54 | 80 / 11 |
| 2017 | 10-Q | 246 / 27 | 225 / 48 | 262 / 11 |
| 2018 | 10-K | 62 / 30 | 41 / 51 | 84 / 8 |
| 2018 | 10-Q | 252 / 22 | 222 / 52 | 266 / 8 |
| 2019 | 10-K | 62 / 30 | 38 / 54 | 80 / 12 |
| 2019 | 10-Q | 253 / 20 | 221 / 52 | 263 / 10 |
| 2020 | 10-K | 56 / 36 | 40 / 52 | 82 / 10 |
| 2020 | 10-Q | 246 / 28 | 196 / 78 | 264 / 10 |
| 2021 | 10-K | 57 / 35 | 35 / 57 | 81 / 11 |
| 2021 | 10-Q | 242 / 34 | 202 / 74 | 266 / 10 |
| 2022 | 10-K | 52 / 39 | 35 / 56 | 82 / 9 |
| 2022 | 10-Q | 248 / 28 | 206 / 70 | 270 / 6 |
| 2023 | 10-K | 60 / 31 | 38 / 53 | 84 / 7 |
| 2023 | 10-Q | 252 / 24 | 229 / 47 | 269 / 7 |
| 2024 | 10-K | 63 / 28 | 37 / 54 | 85 / 6 |
| 2024 | 10-Q | 252 / 24 | 233 / 43 | 272 / 4 |
| 2026 | 10-K | 42 / 45 | 23 / 64 | 78 / 9 |
| 2026 | 10-Q | 243 / 22 | 213 / 52 | 256 / 9 |

## event_classifier: run / skipped by year and form

| year | form | approved | reference 24,000 | reference 48,000 |
|---|---|---|---|---|
| 2016 | 10-K | 4 / 0 | 4 / 0 | 4 / 0 |
| 2016 | 10-Q | 17 / 0 | 17 / 0 | 17 / 0 |
| 2016 | 8-K | 16 / 0 | 16 / 0 | 16 / 0 |
| 2017 | 10-K | 8 / 0 | 8 / 0 | 8 / 0 |
| 2017 | 10-Q | 7 / 0 | 7 / 0 | 7 / 0 |
| 2017 | 8-K | 6 / 0 | 6 / 0 | 6 / 0 |
| 2018 | 8-K | 13 / 0 | 13 / 0 | 13 / 0 |
| 2019 | 8-K | 9 / 0 | 9 / 0 | 9 / 0 |
| 2020 | 10-Q | 1 / 0 | 1 / 0 | 1 / 0 |
| 2020 | 8-K | 12 / 0 | 12 / 0 | 12 / 0 |
| 2021 | 8-K | 10 / 0 | 10 / 0 | 10 / 0 |
| 2022 | 8-K | 7 / 0 | 7 / 0 | 7 / 0 |
| 2023 | 8-K | 10 / 0 | 10 / 0 | 10 / 0 |
| 2024 | 8-K | 5 / 0 | 5 / 0 | 5 / 0 |
| 2026 | 8-K | 10 / 0 | 10 / 0 | 10 / 0 |

## Token percentiles (after the cleanup)

Highest count over the models per event, then each model's own count.

| node | model | events | p50 | p75 | p90 | p95 | p99 |
|---|---|---|---|---|---|---|---|
| text_features | highest over models | 3,642 | 17,907 | 26,186 | 38,551 | 47,868 | 71,893 |
| text_features | gpt-oss-120b | 3,642 | 16,671 | 24,245 | 35,829 | 45,012 | 66,474 |
| text_features | llama-3.1-70b | 3,642 | 16,728 | 24,355 | 35,944 | 45,249 | 66,985 |
| text_features | llama-3.1-8b | 3,642 | 16,728 | 24,355 | 35,944 | 45,249 | 66,985 |
| text_features | llama-3.3-70b | 3,642 | 16,728 | 24,355 | 35,944 | 45,249 | 66,985 |
| text_features | llama-4-scout | 3,642 | 16,562 | 24,065 | 35,558 | 44,664 | 66,240 |
| text_features | qwen2.5-72b | 3,642 | 17,907 | 26,186 | 38,551 | 47,868 | 71,893 |
| event_classifier | highest over models | 135 | 1,696 | 2,295 | 3,009 | 3,077 | 3,851 |
| event_classifier | gpt-oss-120b | 135 | 1,604 | 2,109 | 2,861 | 2,922 | 3,554 |
| event_classifier | llama-3.1-70b | 135 | 1,570 | 2,077 | 2,839 | 2,891 | 3,553 |
| event_classifier | llama-3.1-8b | 135 | 1,570 | 2,077 | 2,839 | 2,891 | 3,553 |
| event_classifier | llama-3.3-70b | 135 | 1,570 | 2,077 | 2,839 | 2,891 | 3,553 |
| event_classifier | llama-4-scout | 135 | 1,551 | 2,050 | 2,783 | 2,846 | 3,497 |
| event_classifier | qwen2.5-72b | 135 | 1,696 | 2,295 | 3,009 | 3,077 | 3,851 |

## Model with the highest count

| node | max_model | len |
|---|---|---|
| event_classifier | qwen2.5-72b | 99 |
| event_classifier | gpt-oss-120b | 36 |
| text_features | qwen2.5-72b | 3,583 |
| text_features | gpt-oss-120b | 59 |

