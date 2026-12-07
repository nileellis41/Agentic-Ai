# News book v4 (pre-earnings run-up): calibration 2016-2019

In-sample, chosen from 16 rules: **long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 3.0σ, take 6.0σ, momentum 5d, earnings before**.
Long only, entry at the 16:00 close, own SPY hedge, at most 50% invested, 5% per name.

## Result

| book | end_equity | total_return | ann_return | ann_vol | sharpe | t_stat | max_drawdown | hit_rate | names_per_day | gross | costs_usd_approx | days_braked | avg_cash_usd |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v4 calibration | 99,393.8725 | -0.0061 | -0.0015 | 0.0043 | -0.3488 | -0.6969 | -0.0135 | 0.2923 | 1.1615 | 0.0573 | 491.9079 | 0 | 99,396.8608 |

Entry funnel: {'supportive_news': 1422, 'with_expected_date': 1422, 'in_window': 100, 'with_vol': 92, 'entries': 92}. Expected dates dropped (in the sealed-year gap): 896. Counts: {'capped_entries': 0, 'skipped_no_room': 0, 'already_held': 9, 'held_without_bar': 0, 'exits': {'earnings': 46, 'momentum': 37}}.

Before costs: Sharpe -0.07. Trades: 83; days held median 1, mean 1.8, max 4. Average invested: 1% of equity.

## Trades by exit reason (USD)

| exit_reason | trades | avg_days | hit_rate | pnl_gross | cost | pnl_net |
|---|---|---|---|---|---|---|
| earnings | 46 | 2.1522 | 0.6957 | 1,769.7276 | 271.4018 | 1,498.3258 |
| momentum | 37 | 1.4054 | 0.1622 | -1,883.8777 | 220.5756 | -2,104.4533 |

## Longs vs shorts (USD)

| side | trades | avg_notional | hit_rate | pnl_gross | cost | pnl_net |
|---|---|---|---|---|---|---|
| long | 83 | 4,939.5315 | 0.4578 | -114.1501 | 491.9773 | -606.1275 |

## Names: 10 worst, 10 best (net USD)

| symbol | trades | pnl_net |
|---|---|---|
| NFLX | 6 | -267.4568 |
| MSFT | 5 | -221.1889 |
| AMGN | 2 | -201.8846 |
| DE | 2 | -180.2310 |
| NUE | 1 | -147.2659 |
| BA | 7 | -144.8294 |
| DVN | 1 | -124.7113 |
| ABT | 1 | -105.2349 |
| SPG | 1 | -88.0153 |
| LLY | 3 | -68.2964 |

| symbol | trades | pnl_net |
|---|---|---|
| META | 5 | 335.5109 |
| NVDA | 3 | 328.9954 |
| TSLA | 4 | 118.7884 |
| COST | 1 | 100.6601 |
| EXC | 1 | 95.0534 |
| AMZN | 2 | 91.2904 |
| CCL | 1 | 71.5839 |
| ABBV | 3 | 71.1110 |
| MCD | 1 | 51.6249 |
| HD | 1 | 39.1092 |

## 10 worst and 10 best trades

| entry_date | exit_date | symbol | side | signal | days_held | exit_reason | notional_usd | stock_ret | spy_ret | pnl_usd_net |
|---|---|---|---|---|---|---|---|---|---|---|
| 2019-01-23 | 2019-01-24 | LLY | long | 0.8000 | 1 | momentum | 5,017.7817 | -0.0320 | 0.0009 | -171.2997 |
| 2019-12-27 | 2019-12-30 | TSLA | long | 0.7200 | 1 | momentum | 4,977.6883 | -0.0362 | -0.0053 | -159.8934 |
| 2019-07-09 | 2019-07-12 | NFLX | long | 0.7200 | 3 | momentum | 4,998.7102 | -0.0174 | 0.0115 | -150.3574 |
| 2018-10-12 | 2018-10-15 | NUE | long | 0.8000 | 1 | momentum | 5,036.4419 | -0.0335 | -0.0055 | -147.2659 |
| 2019-01-25 | 2019-01-28 | AMGN | long | 0.7200 | 1 | momentum | 5,009.2167 | -0.0343 | -0.0075 | -140.1879 |
| 2017-02-13 | 2017-02-15 | DE | long | 0.7200 | 2 | momentum | 5,001.9254 | -0.0147 | 0.0095 | -127.1217 |
| 2016-04-28 | 2016-04-29 | DVN | long | 0.7200 | 1 | momentum | 3,521.1114 | -0.0396 | -0.0054 | -124.7113 |
| 2016-12-28 | 2016-12-29 | TSLA | long | 0.7200 | 1 | momentum | 4,998.3724 | -0.0232 | -0.0004 | -119.7741 |
| 2019-10-23 | 2019-10-25 | KO | long | 0.8000 | 2 | momentum | 4,985.2012 | -0.0163 | 0.0059 | -116.4465 |
| 2017-02-14 | 2017-02-15 | NTAP | long | 0.8000 | 1 | earnings | 5,001.7753 | -0.0149 | 0.0051 | -105.9348 |

| entry_date | exit_date | symbol | side | signal | days_held | exit_reason | notional_usd | stock_ret | spy_ret | pnl_usd_net |
|---|---|---|---|---|---|---|---|---|---|---|
| 2017-03-28 | 2017-04-03 | TSLA | long | 0.7200 | 4 | earnings | 4,992.2280 | 0.0757 | 0.0005 | 369.4654 |
| 2018-05-03 | 2018-05-08 | NVDA | long | 0.7200 | 3 | earnings | 5,023.2260 | 0.0747 | 0.0164 | 286.8401 |
| 2018-07-24 | 2018-07-30 | MOS | long | 0.7200 | 4 | earnings | 5,024.7467 | 0.0231 | -0.0059 | 139.4264 |
| 2017-01-20 | 2017-01-26 | AMZN | long | 0.7200 | 4 | earnings | 4,993.0035 | 0.0381 | 0.0114 | 127.2076 |
| 2018-01-25 | 2018-01-29 | LLY | long | 0.7200 | 2 | earnings | 5,008.1660 | 0.0305 | 0.0047 | 122.8855 |
| 2017-01-20 | 2017-01-25 | META | long | 0.7200 | 3 | earnings | 4,993.0035 | 0.0349 | 0.0124 | 106.6334 |
| 2017-11-30 | 2017-12-06 | COST | long | 0.7200 | 4 | earnings | 5,003.1330 | 0.0151 | -0.0062 | 100.6601 |
| 2018-02-02 | 2018-02-05 | EXC | long | 0.7200 | 1 | momentum | 5,011.0143 | -0.0212 | -0.0414 | 95.0534 |
| 2018-07-24 | 2018-07-26 | ABBV | long | 0.7200 | 2 | earnings | 5,024.7467 | 0.0262 | 0.0062 | 94.4776 |
| 2018-02-13 | 2018-02-14 | NTAP | long | 0.8000 | 1 | earnings | 5,017.0072 | 0.0323 | 0.0136 | 87.9956 |

## Monthly

| m | ret | end_equity | positions |
|---|---|---|---|
| 2016-01 | 0.0000 | 100,000.0000 | 0.0000 |
| 2016-02 | 0.0003 | 100,032.9367 | 0.1000 |
| 2016-03 | 0.0001 | 100,043.5335 | 0.0455 |
| 2016-04 | -0.0004 | 100,008.2039 | 0.4286 |
| 2016-05 | 0.0000 | 100,008.2039 | 0.0000 |
| 2016-06 | 0.0000 | 100,008.2039 | 0.0000 |
| 2016-07 | -0.0003 | 99,976.0211 | 0.6000 |
| 2016-08 | -0.0003 | 99,943.7943 | 0.0435 |
| 2016-09 | 0.0000 | 99,943.7943 | 0.0000 |
| 2016-10 | 0.0002 | 99,967.4478 | 0.2381 |
| 2016-11 | 0.0000 | 99,967.4478 | 0.0000 |
| 2016-12 | -0.0012 | 99,847.6737 | 0.0476 |
| 2017-01 | 0.0019 | 100,038.5078 | 0.6500 |
| 2017-02 | -0.0019 | 99,844.5606 | 0.2105 |
| 2017-03 | 0.0000 | 99,846.1454 | 0.1739 |
| 2017-04 | 0.0041 | 100,256.2808 | 0.4737 |
| 2017-05 | 0.0002 | 100,279.9604 | 0.0909 |
| 2017-06 | 0.0000 | 100,279.9604 | 0.0000 |
| 2017-07 | -0.0004 | 100,240.1341 | 0.4500 |
| 2017-08 | 0.0000 | 100,241.5244 | 0.0870 |
| 2017-09 | 0.0000 | 100,241.5244 | 0.0000 |
| 2017-10 | -0.0007 | 100,175.8630 | 0.2727 |
| 2017-11 | -0.0012 | 100,059.6587 | 0.2381 |
| 2017-12 | 0.0010 | 100,163.3207 | 0.1500 |
| 2018-01 | 0.0013 | 100,298.4983 | 0.1905 |
| 2018-02 | 0.0013 | 100,428.1388 | 0.2105 |
| 2018-03 | 0.0007 | 100,499.7227 | 0.0476 |
| 2018-04 | -0.0004 | 100,464.5193 | 0.2381 |
| 2018-05 | 0.0029 | 100,751.3594 | 0.1364 |
| 2018-06 | 0.0000 | 100,751.3594 | 0.0000 |
| 2018-07 | -0.0002 | 100,728.8382 | 0.6667 |
| 2018-08 | 0.0000 | 100,728.8382 | 0.0000 |
| 2018-09 | 0.0000 | 100,728.8382 | 0.0000 |
| 2018-10 | -0.0031 | 100,420.5011 | 0.2174 |
| 2018-11 | 0.0000 | 100,420.5011 | 0.0000 |
| 2018-12 | 0.0000 | 100,420.5011 | 0.0000 |
| 2019-01 | -0.0037 | 100,044.1457 | 0.2857 |
| 2019-02 | 0.0000 | 100,044.1457 | 0.0000 |
| 2019-03 | 0.0000 | 100,044.1457 | 0.0000 |
| 2019-04 | -0.0007 | 99,974.2035 | 0.1429 |
| 2019-05 | 0.0000 | 99,974.2035 | 0.0000 |
| 2019-06 | 0.0000 | 99,974.2035 | 0.0000 |
| 2019-07 | -0.0019 | 99,788.2747 | 0.4545 |
| 2019-08 | -0.0008 | 99,707.0147 | 0.0455 |
| 2019-09 | 0.0000 | 99,707.0147 | 0.0000 |
| 2019-10 | -0.0010 | 99,602.6427 | 0.1304 |
| 2019-11 | 0.0002 | 99,619.9935 | 0.0500 |
| 2019-12 | -0.0023 | 99,393.8725 | 0.1429 |

## Rule grid (calibration)

| rule | trades | sharpe | total_return | max_drawdown |
|---|---|---|---|---|
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 3.0σ, take 6.0σ, momentum 5d, earnings before | 83 | -0.3488 | -0.0061 | -0.0135 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 4.0σ, take 6.0σ, momentum 5d, earnings before | 83 | -0.3488 | -0.0061 | -0.0135 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 3.0σ, take 4.0σ, momentum 5d, earnings before | 83 | -0.3496 | -0.0061 | -0.0135 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 4.0σ, take 4.0σ, momentum 5d, earnings before | 83 | -0.3496 | -0.0061 | -0.0135 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 3.0σ, take 4.0σ, momentum 5d, earnings through | 83 | -0.3843 | -0.0103 | -0.0153 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 4.0σ, take 4.0σ, momentum 5d, earnings through | 83 | -0.3977 | -0.0109 | -0.0170 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 3.0σ, take 6.0σ, momentum 5d, earnings through | 83 | -0.5359 | -0.0152 | -0.0180 |
| long when sent_x_mat > 0.65 and expected earnings 2-5 days ahead; stop 4.0σ, take 6.0σ, momentum 5d, earnings through | 83 | -0.5573 | -0.0161 | -0.0200 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 3.0σ, take 4.0σ, momentum 5d, earnings through | 175 | -0.9572 | -0.0334 | -0.0352 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 4.0σ, take 4.0σ, momentum 5d, earnings through | 175 | -0.9615 | -0.0336 | -0.0354 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 4.0σ, take 4.0σ, momentum 5d, earnings before | 175 | -1.0246 | -0.0291 | -0.0302 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 3.0σ, take 4.0σ, momentum 5d, earnings before | 175 | -1.0301 | -0.0295 | -0.0306 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 3.0σ, take 6.0σ, momentum 5d, earnings through | 175 | -1.0639 | -0.0399 | -0.0420 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 4.0σ, take 6.0σ, momentum 5d, earnings through | 175 | -1.0759 | -0.0405 | -0.0425 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 4.0σ, take 6.0σ, momentum 5d, earnings before | 175 | -1.1084 | -0.0328 | -0.0338 |
| long when sent_x_mat > 0.65 and expected earnings 2-10 days ahead; stop 3.0σ, take 6.0σ, momentum 5d, earnings before | 175 | -1.1132 | -0.0332 | -0.0342 |