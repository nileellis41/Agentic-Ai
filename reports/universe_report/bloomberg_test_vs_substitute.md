# bloomberg_test vs substitute run

Files: `C:\Users\naeni\Downloads\Bloomberg Data`. Data: `C:\dev\NYU\VIP\Agentic Ai\data\parquet\universe_bloomberg_test`. Choices (sleeves.bloomberg_swap_rules):

```json
{
 "equity_returns_01_share": 0.33989501312335957,
 "estimates_v2_share": 0.48507462686567165,
 "estimates_first_pull": false,
 "cur_mkt_cap_present": false,
 "index_weights": "equal (no CUR_MKT_CAP loader until the field exists)",
 "intl_bonds_file": false,
 "intl_bonds_source": "FRED substitute (file missing)",
 "short_rate": "DTB3 kept",
 "benchmarks": "SPY/AGG/BNDX (Alpaca) kept"
}
```

Sharpe and annual return per sleeve, version and window (substitute vs bloomberg_test columns, `_bbg`):

| sleeve | version | window | cost | sharpe | sharpe_bbg | ann_return | ann_return_bbg |
|---|---|---|---|---|---|---|---|
| equity | B | fit | base | 0.835 | 0.835 | 0.094 | 0.094 |
| equity | A | fit | gross | 0.735 | 0.735 | 0.092 | 0.092 |
| equity | B | test | base | 0.559 | 0.559 | 0.092 | 0.092 |
| equity | A | test | gross | 0.502 | 0.502 | 0.086 | 0.086 |
| equity | B | final | base | 0.750 | 0.750 | 0.092 | 0.092 |
| equity | A | final | gross | 0.798 | 0.798 | 0.102 | 0.102 |
| hy | B | fit | base | 0.970 | 0.970 | 0.032 | 0.032 |
| hy | A | fit | gross | 1.054 | 1.054 | 0.050 | 0.050 |
| hy | A 60/40 | fit | gross | 1.169 | 1.169 | 0.034 | 0.034 |
| hy | B | test | base | -0.019 | -0.019 | -0.002 | -0.002 |
| hy | A | test | gross | 0.220 | 0.220 | 0.016 | 0.016 |
| hy | A 60/40 | test | gross | 0.032 | 0.032 | 0.000 | 0.000 |
| hy | B | final | base | -1.273 | -1.273 | -0.041 | -0.041 |
| hy | A | final | gross | -1.102 | -1.102 | -0.035 | -0.035 |
| hy | A 60/40 | final | gross | -1.364 | -1.364 | -0.039 | -0.039 |
| us_rates | B | fit | base | 0.119 | 0.119 | 0.001 | 0.001 |
| us_rates | A | fit | gross | 0.538 | 0.538 | 0.014 | 0.014 |
| us_rates | B | test | base | 0.398 | 0.398 | 0.015 | 0.015 |
| us_rates | A | test | gross | -0.629 | -0.629 | -0.027 | -0.027 |
| us_rates | B | final | base | -0.196 | -0.196 | -0.001 | -0.001 |
| us_rates | A | final | gross | -1.011 | -1.011 | -0.038 | -0.038 |
| intl_bonds | B | fit | base | 0.116 | 0.116 | 0.002 | 0.002 |
| intl_bonds | A | fit | gross | 1.425 | 1.425 | 0.036 | 0.036 |
| intl_bonds | B | test | base | 0.411 | 0.411 | 0.013 | 0.013 |
| intl_bonds | A | test | gross | -0.486 | -0.486 | -0.027 | -0.027 |
| intl_bonds | B | final | base | -0.622 | -0.622 | -0.006 | -0.006 |
| intl_bonds | A | final | gross | -0.872 | -0.872 | -0.036 | -0.036 |
| fx | B | fit | base | -0.426 | -0.426 | -0.013 | -0.013 |
| fx | A | fit | gross | -0.435 | -0.435 | -0.026 | -0.026 |
| fx | B | test | base | -0.276 | -0.276 | -0.014 | -0.014 |
| fx | A | test | gross | -0.380 | -0.380 | -0.034 | -0.034 |
| fx | B | final | base | 0.015 | 0.015 | 0.000 | 0.000 |
| fx | A | final | gross | -1.140 | -1.140 | -0.091 | -0.091 |
| commodities | B | fit | base | -0.742 | -0.742 | -0.055 | -0.055 |
| commodities | A | fit | gross | -0.196 | -0.196 | -0.025 | -0.025 |
| commodities | B | test | base | 0.529 | 0.529 | 0.050 | 0.050 |
| commodities | A | test | gross | 0.549 | 0.549 | 0.095 | 0.095 |
| commodities | B | final | base | 0.353 | 0.353 | 0.039 | 0.039 |
| commodities | A | final | gross | 0.649 | 0.649 | 0.159 | 0.159 |
