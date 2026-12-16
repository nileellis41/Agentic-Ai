# Agentic AI: quant agent books on LangGraph, and the LLM harness

Data: **substitute** run (C:\dev\NYU\VIP\Agentic Ai\reports\universe_report\substitute). Derived results only.

## Architecture (every graph is a LangGraph StateGraph)

```mermaid
flowchart LR
    S([one pass: equity month x name / HY week / macro month x instrument / LLM event]) --> G{gate<br/>equity events only}
    G --> B[Bull] & R[Bear]
    S -.->|sleeves, HY, score-only: no gate| B & R
    TF[text_features LLM node<br/>pre_cases: version C, score-only] -.-> B & R
    EC[event_classifier LLM node<br/>log_only branch] -.-> L[(log)]
    B --> PM[Portfolio Manager]
    R --> PM
    PM --> RM[Risk Manager<br/>only shrinks; freed weight to GC/CL trend]
    RM --> AU[Auditor<br/>memorization multiplier, LLM evidence only]
    AU --> BK[book node: position, turnover]
    BK --> SB[[sleeve book: inverse vol / tilt]]
    SB --> CB[[combined book: risk parity x (1 + net/4), 10% vol, gross 2.0]]
```

## A vs B per sleeve

![a vs b](a_vs_b.png)

| sleeve | version | window | ann_return | ann_vol | sharpe | max_drawdown | turnover_per_year |
|---|---|---|---|---|---|---|---|
| equity | B | fit | 0.094 | 0.117 | 0.835 | -0.153 | 3.408 |
| equity | A: equal-weight (market cap pending) | fit | 0.092 | 0.131 | 0.735 | -0.146 | 0.000 |
| equity | B | test | 0.092 | 0.190 | 0.559 | -0.224 | 3.546 |
| equity | A: equal-weight (market cap pending) | test | 0.086 | 0.209 | 0.502 | -0.265 | 0.000 |
| equity | B | final | 0.092 | 0.128 | 0.750 | -0.056 | 3.857 |
| equity | A: equal-weight (market cap pending) | final | 0.102 | 0.133 | 0.798 | -0.061 | 0.000 |
| hy | B | fit | 0.032 | 0.034 | 0.970 | -0.074 | 8.368 |
| hy | A | fit | 0.050 | 0.048 | 1.054 | -0.125 | 0.000 |
| hy | A 60/40 | fit | 0.034 | 0.029 | 1.169 | -0.069 | 0.000 |
| hy | B | test | -0.002 | 0.052 | -0.019 | -0.170 | 9.962 |
| hy | A | test | 0.016 | 0.092 | 0.220 | -0.191 | 0.000 |
| hy | A 60/40 | test | 0.000 | 0.061 | 0.032 | -0.145 | 0.000 |
| hy | B | final | -0.041 | 0.032 | -1.273 | -0.051 | 7.583 |
| hy | A | final | -0.035 | 0.032 | -1.102 | -0.040 | 0.000 |
| hy | A 60/40 | final | -0.039 | 0.029 | -1.364 | -0.042 | 0.000 |
| us_rates | B | fit | 0.001 | 0.011 | 0.119 | -0.021 | 2.961 |
| us_rates | A | fit | 0.014 | 0.026 | 0.538 | -0.041 | 0.000 |
| us_rates | B | test | 0.015 | 0.038 | 0.398 | -0.046 | 2.463 |
| us_rates | A | test | -0.027 | 0.043 | -0.629 | -0.176 | 0.000 |
| us_rates | B | final | -0.001 | 0.007 | -0.196 | -0.005 | 1.648 |
| us_rates | A | final | -0.038 | 0.037 | -1.011 | -0.054 | 0.000 |
| intl_bonds | B | fit | 0.002 | 0.016 | 0.116 | -0.027 | 3.030 |
| intl_bonds | A | fit | 0.036 | 0.025 | 1.425 | -0.022 | 0.000 |
| intl_bonds | B | test | 0.013 | 0.033 | 0.411 | -0.056 | 1.642 |
| intl_bonds | A | test | -0.027 | 0.054 | -0.486 | -0.182 | 0.000 |
| intl_bonds | B | final | -0.006 | 0.009 | -0.622 | -0.006 | 2.921 |
| intl_bonds | A | final | -0.036 | 0.041 | -0.872 | -0.052 | 0.000 |
| fx | B | fit | -0.013 | 0.030 | -0.426 | -0.051 | 2.724 |
| fx | A | fit | -0.026 | 0.057 | -0.435 | -0.143 | 0.000 |
| fx | B | test | -0.014 | 0.046 | -0.276 | -0.095 | 2.385 |
| fx | A | test | -0.034 | 0.083 | -0.380 | -0.228 | 0.000 |
| fx | B | final | 0.000 | 0.028 | 0.015 | -0.012 | 1.743 |
| fx | A | final | -0.091 | 0.081 | -1.140 | -0.076 | 0.000 |
| commodities | B | fit | -0.055 | 0.072 | -0.742 | -0.196 | 3.294 |
| commodities | A | fit | -0.025 | 0.104 | -0.196 | -0.156 | 0.000 |
| commodities | B | test | 0.050 | 0.101 | 0.529 | -0.123 | 2.989 |
| commodities | A | test | 0.095 | 0.203 | 0.549 | -0.284 | 0.000 |
| commodities | B | final | 0.039 | 0.128 | 0.353 | -0.064 | 2.885 |
| commodities | A | final | 0.159 | 0.285 | 0.649 | -0.127 | 0.000 |

## Combined book vs SPY and 60/40

![combined](combined.png)

| book | window | ann_return | ann_vol | sharpe | max_drawdown |
|---|---|---|---|---|---|
| combined | fit | 0.017 | 0.023 | 0.773 | -0.035 |
| spy | fit | 0.124 | 0.120 | 1.036 | -0.139 |
| sixty_forty | fit | 0.087 | 0.070 | 1.229 | -0.080 |
| combined | test | 0.010 | 0.036 | 0.301 | -0.033 |
| spy | test | 0.119 | 0.184 | 0.707 | -0.246 |
| sixty_forty | test | 0.060 | 0.127 | 0.519 | -0.207 |
| combined | final | 0.009 | 0.040 | 0.241 | -0.015 |
| spy | final | 0.071 | 0.148 | 0.532 | -0.063 |
| sixty_forty | final | 0.025 | 0.095 | 0.297 | -0.041 |

HY B vs A1 (100% HY), block bootstrap of the Sharpe difference (book_builder.H.pass_test):

| window | sharpe_diff | p | pass |
|---|---|---|---|
| fit | 0.169 | 0.304 | False |
| test | -0.046 | 0.683 | False |
| final | 0.060 | 0.747 | False |

## Pass/fail: every sleeve and the combined book vs SPY and 60/40

Rule base_book.must_beat_spy_return_and_sharpe (beat the benchmark on annualized return AND Sharpe), applied to SPY and to 60/40 SPY/AGG. Version B at 10 bp (beats_*) and 20 bp (beats_*_20bp); benchmarks gross; monthly, on the months the book and the benchmark both have (HY's weekly returns compounded to months).

| book | window | months | B_ann_return | B_sharpe | spy_ann_return | spy_sharpe | beats_spy | 6040_ann_return | 6040_sharpe | beats_6040 | beats_spy_20bp | beats_6040_20bp | months_without_benchmark |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| equity | test | 59 | 0.092 | 0.559 | 0.119 | 0.707 | False | 0.060 | 0.519 | True | False | True |  |
| equity | final | 10 | 0.092 | 0.750 | 0.071 | 0.532 | True | 0.025 | 0.297 | True | True | True |  |
| hy | test | 59 | -0.004 | -0.038 | 0.119 | 0.707 | False | 0.060 | 0.519 | False | False | False |  |
| hy | final | 10 | -0.045 | -1.095 | 0.071 | 0.532 | False | 0.025 | 0.297 | False | False | False |  |
| us_rates | test | 59 | 0.015 | 0.398 | 0.119 | 0.707 | False | 0.060 | 0.519 | False | False | False |  |
| us_rates | final | 10 | -0.001 | -0.196 | 0.071 | 0.532 | False | 0.025 | 0.297 | False | False | False |  |
| intl_bonds | test | 58 | 0.013 | 0.411 | 0.128 | 0.748 | False | 0.066 | 0.567 | False | False | False |  |
| intl_bonds | final | 8 | -0.006 | -0.622 | 0.129 | 0.817 | False | 0.043 | 0.446 | False | False | False |  |
| fx | test | 59 | -0.014 | -0.276 | 0.119 | 0.707 | False | 0.060 | 0.519 | False | False | False |  |
| fx | final | 10 | 0.000 | 0.015 | 0.071 | 0.532 | False | 0.025 | 0.297 | False | False | False |  |
| commodities | test | 59 | 0.050 | 0.529 | 0.119 | 0.707 | False | 0.060 | 0.519 | False | False | False |  |
| commodities | final | 10 | 0.039 | 0.353 | 0.071 | 0.532 | False | 0.025 | 0.297 | True | False | True |  |
| combined | test | 59 | 0.010 | 0.301 | 0.119 | 0.707 | False | 0.060 | 0.519 | False | False | False |  |
| combined | final | 10 | 0.009 | 0.241 | 0.071 | 0.532 | False | 0.025 | 0.297 | False | False | False |  |

## Rule study (test window, 10 bp)

| book | variant | sharpe | deflated_sharpe | max_drawdown | trades |
|---|---|---|---|---|---|
| equity | base | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| equity | all_off | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| equity | highvol_gate_off | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| equity | size_only_shrinks_off | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| equity | pm_limits_off | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| equity | playbook_no_trade_off | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| equity | contam_multiplier_off | 0.559 | 0.8835856736844835 | -0.22367600978964508 | 59 |
| hy | base | -0.019 | 0.4546198343259832 | -0.17031819019544647 | 100 |
| hy | all_off | -0.066 | 0.41268844888529166 | -0.1772092949070514 | 95 |
| hy | highvol_gate_off | -0.019 | 0.4546198343259832 | -0.17031819019544647 | 100 |
| hy | size_only_shrinks_off | -0.019 | 0.4546198343259832 | -0.17031819019544647 | 100 |
| hy | pm_limits_off | -0.066 | 0.41268844888529166 | -0.1772092949070514 | 95 |
| hy | playbook_no_trade_off | -0.019 | 0.4546198343259832 | -0.17031819019544647 | 100 |
| hy | contam_multiplier_off | -0.019 | 0.4546198343259832 | -0.17031819019544647 | 100 |
| intl_bonds | base | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| intl_bonds | all_off | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| intl_bonds | highvol_gate_off | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| intl_bonds | size_only_shrinks_off | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| intl_bonds | pm_limits_off | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| intl_bonds | playbook_no_trade_off | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| intl_bonds | contam_multiplier_off | 0.411 | 0.8020156771386734 | -0.05597951925656941 | 58 |
| us_rates | base | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| us_rates | all_off | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| us_rates | highvol_gate_off | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| us_rates | size_only_shrinks_off | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| us_rates | pm_limits_off | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| us_rates | playbook_no_trade_off | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| us_rates | contam_multiplier_off | 0.398 | 0.8091322360316149 | -0.04623739738170085 | 59 |
| fx | base | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| fx | all_off | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| fx | highvol_gate_off | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| fx | size_only_shrinks_off | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| fx | pm_limits_off | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| fx | playbook_no_trade_off | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| fx | contam_multiplier_off | -0.276 | 0.2659030281469061 | -0.09458759427961227 | 59 |
| commodities | base | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| commodities | all_off | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| commodities | highvol_gate_off | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| commodities | size_only_shrinks_off | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| commodities | pm_limits_off | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| commodities | playbook_no_trade_off | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| commodities | contam_multiplier_off | 0.529 | 0.8817905398162253 | -0.12303790012256166 | 59 |
| combined | base | 0.301 | 0.738530804340936 | -0.032692302977164966 | 59 |
| combined | all_off | 0.312 | 0.7463235556789006 | -0.03282377280582993 | 59 |
| combined | highvol_gate_off | 0.301 | 0.738530804340936 | -0.032692302977164966 | 59 |
| combined | size_only_shrinks_off | 0.301 | 0.738530804340936 | -0.032692302977164966 | 59 |
| combined | pm_limits_off | 0.312 | 0.7463235556789006 | -0.03282377280582993 | 59 |
| combined | playbook_no_trade_off | 0.301 | 0.738530804340936 | -0.032692302977164966 | 59 |
| combined | contam_multiplier_off | 0.301 | 0.738530804340936 | -0.032692302977164966 | 59 |

## Macro sizing experiment: all-or-nothing (base) vs graded (10 bp)

Base: the approved rule (sleeves.macro.sizing = all_or_nothing: request 1 once |net| > band). Graded (experiment variant, Nile 2026-12-08; it does not replace the base): 0 if |net| <= band, else sign(net) x min(1, |net| / (2 x band)). Deflated Sharpe counts both variants as trials (family macro_sizing).

| book | window | variant | ann_return | ann_vol | sharpe | deflated_sharpe | turnover_per_year | trials |
|---|---|---|---|---|---|---|---|---|
| us_rates | test | base | 0.015 | 0.038 | 0.398 | 0.801 | 2.463 | 2 |
| us_rates | final | base | -0.001 | 0.007 | -0.196 | 0.400 | 1.648 | 2 |
| us_rates | test | graded | 0.013 | 0.038 | 0.361 | 0.778 | 2.366 | 2 |
| us_rates | final | graded | -0.003 | 0.006 | -0.450 | 0.307 | 1.405 | 2 |
| intl_bonds | test | base | 0.013 | 0.033 | 0.411 | 0.800 | 1.642 | 2 |
| intl_bonds | final | base | -0.006 | 0.009 | -0.622 | 0.298 | 2.921 | 2 |
| intl_bonds | test | graded | 0.013 | 0.031 | 0.421 | 0.805 | 1.530 | 2 |
| intl_bonds | final | graded | -0.006 | 0.008 | -0.720 | 0.264 | 2.623 | 2 |
| fx | test | base | -0.014 | 0.046 | -0.276 | 0.261 | 2.385 | 2 |
| fx | final | base | 0.000 | 0.028 | 0.015 | 0.481 | 1.743 | 2 |
| fx | test | graded | -0.013 | 0.041 | -0.295 | 0.246 | 2.193 | 2 |
| fx | final | graded | -0.005 | 0.028 | -0.175 | 0.416 | 1.539 | 2 |
| commodities | test | base | 0.050 | 0.101 | 0.529 | 0.874 | 2.989 | 2 |
| commodities | final | base | 0.039 | 0.128 | 0.353 | 0.601 | 2.885 | 2 |
| commodities | test | graded | 0.052 | 0.096 | 0.575 | 0.893 | 2.616 | 2 |
| commodities | final | graded | 0.017 | 0.116 | 0.195 | 0.547 | 2.326 | 2 |
| combined | test | base | 0.010 | 0.036 | 0.301 | 0.726 | 2.545 | 2 |
| combined | final | base | 0.009 | 0.040 | 0.241 | 0.553 | 2.015 | 2 |
| combined | test | graded | 0.007 | 0.034 | 0.233 | 0.674 | 2.735 | 2 |
| combined | final | graded | -0.001 | 0.041 | 0.004 | 0.471 | 2.176 | 2 |

## Placebo (evidence shuffled across dates)

| sleeve | window | actual_sharpe | draws | percentile | placebo_median |
|---|---|---|---|---|---|
| commodities | test | 0.558 | 1000 | 0.865 | 0.051 |
| commodities | final | 0.377 | 1000 | 0.444 | 0.527 |
| equity | test | 0.578 | 1000 | 0.491 | 0.580 |
| equity | final | 0.781 | 1000 | 0.281 | 0.958 |
| fx | test | -0.225 | 1000 | 0.268 | 0.060 |
| fx | final | 0.078 | 1000 | 0.566 | -0.128 |
| hy | test | 0.174 | 1000 | 0.728 | 0.027 |
| hy | final | -1.042 | 1000 | 0.676 | -1.222 |
| intl_bonds | test | 0.460 | 1000 | 0.826 | -0.017 |
| intl_bonds | final | -0.322 | 1000 | 0.537 | -0.458 |
| us_rates | test | 0.463 | 1000 | 0.836 | 0.012 |
| us_rates | final | 0.029 | 1000 | 0.494 | 0.049 |

## Equity: version A, equal-weight (market cap pending), vs version B

Version B: the quant agents' long-only tilt of each name's index weight (sleeves.equity.tilt), name cap pm.equity.name_cap, monthly. Version A: equal-weight (market cap pending): equal weight over the same investable names each month until CUR_MKT_CAP arrives from Bloomberg (Nile 2026-12-08). Index weights are equal for the same reason, so A is B with every tilt at 1. B at 10 bp (base) and 20 bp (stress); A gross.

| version | window | cost | ann_return | ann_vol | sharpe | max_drawdown | turnover_per_year |
|---|---|---|---|---|---|---|---|
| B | fit | base | 0.094 | 0.117 | 0.835 | -0.153 | 3.408 |
| B | fit | stress | 0.091 | 0.117 | 0.805 | -0.154 | 3.408 |
| A: equal-weight (market cap pending) | fit | gross | 0.092 | 0.131 | 0.735 | -0.146 | 0.000 |
| B | test | base | 0.092 | 0.190 | 0.559 | -0.224 | 3.546 |
| B | test | stress | 0.088 | 0.191 | 0.540 | -0.224 | 3.546 |
| A: equal-weight (market cap pending) | test | gross | 0.086 | 0.209 | 0.502 | -0.265 | 0.000 |
| B | final | base | 0.092 | 0.128 | 0.750 | -0.056 | 3.857 |
| B | final | stress | 0.088 | 0.128 | 0.719 | -0.057 | 3.857 |
| A: equal-weight (market cap pending) | final | gross | 0.102 | 0.133 | 0.798 | -0.061 | 0.000 |

## Equity coverage (point-in-time S&P 500)

Investable share of members per month: min 0.000, median 0.984, max 1.000 over 130 months. Names without a return that month drop out (survivorship limitation: mostly delisted names under Bloomberg codes that no other source carries). Months before the fit window (2017) have little coverage: momentum 12-1 needs a year of returns. The last month in the file has no next-month return yet (investable 0); 2024 has 11 months because December 2024's next-month return falls in the sealed year.

| year | months | members_mean | investable_mean | share_min | share_median |
|---|---|---|---|---|---|
| 2015 | 12 | 503.000 | 14.000 | 0.000 | 0.026 |
| 2016 | 12 | 504.800 | 468.600 | 0.911 | 0.930 |
| 2017 | 12 | 505.000 | 480.800 | 0.941 | 0.951 |
| 2018 | 12 | 505.000 | 487.800 | 0.960 | 0.966 |
| 2019 | 12 | 505.000 | 494.800 | 0.974 | 0.979 |
| 2020 | 12 | 505.100 | 497.000 | 0.982 | 0.984 |
| 2021 | 12 | 505.000 | 498.400 | 0.986 | 0.986 |
| 2022 | 12 | 503.700 | 497.800 | 0.986 | 0.988 |
| 2023 | 12 | 503.000 | 498.000 | 0.990 | 0.990 |
| 2024 | 11 | 503.100 | 499.200 | 0.990 | 0.992 |
| 2026 | 11 | 503.000 | 457.200 | 0.000 | 1.000 |

## Limitations

- Substitute data where Bloomberg was incomplete: equity returns from Alpaca/FMP for names 01_Returns_Regime_v2 lacked; FRED OECD monthly yields for international bonds; DTB3 short rate; ETF benchmarks (SPY, AGG, BNDX). scripts/swap_bloomberg.py replaces each when the Bloomberg file passes the audit.
- Equity index weights are equal (no market cap pulled).
- HY in monthly series (combined book, pass/fail): HY's weekly weights applied to daily LF98TRUU returns, compounded by calendar month (sleeves.combined.hy_month, fixed 2026-12-08; before, weekly returns were bucketed by decision date, one month early).
- 2025 is sealed: no 2025 data is read; 2026 is reported separately.
- LLM results pending: no Torch run yet; the equity B vs C harness is tested on stub answers only.
- International bonds and FX use 9 G10 pairs; Mexico unhedged with 26 months.

