# Bond sleeve v2: rules a bond PM would use (DRAFT for Nile, 2026-12-10)

Not approved, not run. Written after seeing 2020-2024, so every rule below must be fixed (this
file hashed) before any backtest, fitted on 2017-2019 only, judged on 2026 (and 2024 as a second
look, flagged), and counted as new trials in the deflated Sharpe. 2025 stays sealed.

## Why the current rule only lost less (diagnosis, 2026-12-10)

- **Carry pulled the wrong way at the turn.** 2020-21 had a steep curve, so carry said "long
  duration" just before the biggest rate rise in decades.
- **12-month momentum is slow.** It turned short only after prices had already fallen; it then
  stayed short into rallies.
- **The two signals fought.** After the curve inverted (2022-24) carry said short and momentum
  flipped back and forth; net positions were often flat, so the sleeve earned little either way.
- **One signal set for all tenors.** The 2-year and 30-year behave very differently; the rule
  treats them alike.
- **No policy information.** Bond PMs anchor on the Fed cycle; the rule never looks at it.

## Rules a bond PM would use (candidates)

| # | Rule | Signal | Position | Data |
|---|---|---|---|---|
| R1 | **Faster yield trend** | 10-year yield change over 3 months (and 6) | yields up > +25 bp: short duration; down < -25 bp: long; else neutral | yields (have) |
| R2 | **Fed cycle** | 2-year yield minus fed funds; change in fed funds over 6 months | hiking: short duration and curve flattener; cutting: long duration and steepener; on hold: neutral | FRED DGS2, DFF |
| R3 | **Real-yield value** | 10-year TIPS real yield vs its 5-year range | top third: add duration; bottom third: cut | FRED DFII10 |
| R4 | **Carry only with trend** | carry (10y-2y or yield minus short rate) | carry counts only when R1 agrees; otherwise zero | have |
| R5 | **Inflation surprise** | 3-month change in 10-year breakeven | rising > +20 bp: cut duration | FRED T10YIE |
| R6 | **Risk control** | sleeve vol and drawdown | vol target 5%; halve the position after a -5% drawdown from peak | returns (have) |

Suggested combination (the choice is Nile's):

- **Option A, trend-led (managed-futures style):** R1 + R4 + R6.
- **Option B, macro PM:** R2 sets the direction, R1 confirms (no trade if they disagree), R3 sizes,
  R6 risk.
- **Option C, blend:** equal-weight score of R1, R2, R3, R5 through the existing Bull/Bear/PM
  graph; R6 as the Risk Manager rule.

The LLM (version C) then reads the FOMC statement as one more piece of evidence on top of the
chosen rules, as today.

## Open choices for Nile (each becomes a register key)

1. Which option (A, B or C).
2. Thresholds: +/-25 bp (R1), the R2 hiking/cutting definition, R3 thirds, R5 +20 bp, R6 5% / -5%.
3. Tenors: whole curve, or 2y/10y/30y separately (curve trades need separate legs).
4. Which years judge it: 2026 only (clean), plus 2024 flagged as a second look.
5. Data: add FRED DGS2, DFF, DFII10, T10YIE to the US rates panel (point in time, release
   dates). International bonds would need each country's policy rate.
