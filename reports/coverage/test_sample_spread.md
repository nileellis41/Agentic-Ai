# Test-job sample spread (hpc.test_sample)

Test jobs 26068506-26068511 (all six models) ran the same sample: `test_sample.json` is
byte-identical in every run folder. The sample is 50 evenly spaced events from the run set plus
the 5 longest prompts, chosen on the cluster's token counts (`prompt_tokens.csv`, SHA-256
c6338b87...).

| | |
|---|---|
| events | 55 (text_features 53, event_classifier 2) |
| companies | 47 |
| forms | 10-K 9, 10-Q 44, 8-K 2 |
| highest prompt tokens over the models | min 760, median 14,151, max 31,455 (limit 31,488) |

Events by year:

| 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| 9 | 6 | 5 | 5 | 5 | 4 | 6 | 5 | 5 | 5 |

2025 is sealed and has no events. Source: `reports/v2_nodes/runs/<job>_<id>/test_sample.json`.
