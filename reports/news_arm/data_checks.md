# News arm: data checks

Panel 2016-01-04 to 2026-11-10, 94 symbols, 233,051 symbol-days. Holdout year 2025: 0 rows (asserted).

## Bars (Alpaca 1Day, split-adjusted)

SPY has 2480 days; 1 names have fewer:

| symbol | n | first |
|---|---|---|
| EA | 2411 | 2016-01-04 |

Alpaca vs FMP on overlapping names (does the Alpaca daily open equal the official open?):

| year | n | med_open_diff | share_open_gt_50bp | med_close_diff | share_close_gt_50bp |
|---|---|---|---|---|---|
| 2016 | 3528 | 0.0000 | 0.0017 | 0.0000 | 0.0000 |
| 2017 | 3514 | 0.0000 | 0.0014 | 0.0000 | 0.0000 |
| 2018 | 3514 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 2019 | 3528 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 2020 | 3542 | 0.0000 | 0.0000 | 0.0000 | 0.0045 |
| 2021 | 3528 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 2022 | 3514 | 0.0000 | 0.0003 | 0.0000 | 0.0000 |
| 2023 | 3500 | 0.0000 | 0.0003 | 0.0000 | 0.0000 |
| 2024 | 3528 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 2026 | 3024 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

Open-to-close moves over 25%: 1.

## Earnings dates (EDGAR 8-K item 2.02)

4408 filings, 96 names; no filings for: none. Per-name count min 2, median 45.0, max 92 (about 4 a year expected).
Names with fewer than 30 filings (under ~3 a year: their earnings days may be missed by the exclusion):

| symbol | n |
|---|---|
| XOM | 2 |
| APA | 28 |

Symbol-days flagged earnings window: 11,865 (5.1%).

## Stories (Alpaca news)

312,772 unique stories. Primary panel sources ['benzinga', '']; dropped symbols ['XOM', 'APA']. Funnel ('other_source' counts stories; the rest count (story, tagged symbol) pairs):

| step | pairs |
|---|---|
| other_source | 18342 |
| tagged_pairs | 1186749 |
| off_universe | 809439 |
| roundup | 159839 |
| edited_after_decision | 1355 |
| outside_calendar | 1346 |
| holdout_year | 26826 |
| assigned | 187944 |

Edited at or after the decision time: 0.7% of otherwise usable pairs (dropped, rule 1).

| source | n |
|---|---|
| benzinga | 174789 |
|  | 119641 |
| fiscal.ai | 18342 |

Coverage by year (with_news_ex_earn = LLM calls in a full run):

| year | symbol_days | with_news | with_news_ex_earn | mean_stories | p90_stories |
|---|---|---|---|---|---|
| 2016 | 23688 | 0.2567 | 5334 | 0.6073 | 2.0000 |
| 2017 | 23594 | 0.2181 | 4474 | 0.4471 | 1.0000 |
| 2018 | 23594 | 0.2212 | 4479 | 0.4800 | 1.0000 |
| 2019 | 23688 | 0.2338 | 4797 | 0.5343 | 2.0000 |
| 2020 | 23782 | 0.2719 | 5633 | 0.6478 | 2.0000 |
| 2021 | 23688 | 0.3148 | 6620 | 0.8978 | 2.0000 |
| 2022 | 23594 | 0.3775 | 8007 | 1.0644 | 3.0000 |
| 2023 | 23500 | 0.3980 | 8431 | 1.1647 | 3.0000 |
| 2024 | 23688 | 0.3964 | 8492 | 1.1195 | 3.0000 |
| 2026 | 20235 | 0.3698 | 6595 | 1.1540 | 3.0000 |

Least- and most-covered names (share of days with any story):

| symbol | days_with_news |
|---|---|
| CINF | 0.0565 |
| MTD | 0.0694 |
| SNA | 0.0722 |
| GPC | 0.0810 |
| NI | 0.0859 |
| GOOGL | 0.8952 |
| META | 0.9085 |
| AMZN | 0.9690 |
| TSLA | 0.9698 |
| AAPL | 0.9786 |

Sensitivity panel (adds fiscal.ai): 205,589 assigned pairs; 2026 symbol-days with news 10,275 vs 6,595 in the primary panel.

## LLM size estimate (no calls made)

Calls in a full run: 62,862. Mean prompt about 329 tokens (sample of 400), reply about 60. At qwen/qwen3-235b-a22b-2507 prices ($0.14/$0.8 per M): about $5.91 for everything. To be confirmed by a pilot before any full run.
