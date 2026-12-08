# Version C per sleeve: the LLM plan (draft for Nile, 2026-12-08)

Following agents_v2 section 6's version C and section 9's node pattern: one narrow question per
call, fixed schema with quoted evidence, answers become Evidence items for Bull/Bear
(pre_cases), the Auditor active on them, scored against a non-LLM control before any book use.
A recommended default stands next to every open choice; none is decided.

| Sleeve | Text source (point in time) | Still to pull | Question / output | Outcome | Non-LLM control | Pass rule |
|---|---|---|---|---|---|---|
| Equity | 10-K/10-Q change (text_features, built) | nothing | the six text_features fields | 60-day excess vs SPY | TF-IDF change (built) | evaluation.text_features_pass_rule, then C beats B on the 95 names |
| Rates (intl bonds) | FOMC, ECB, BoJ, Banxico statements and minutes | ECB/BoJ/Banxico archives with release times; central-bank dates (WIRP) | hawkish / neutral / dovish vs the previous statement (recommended: 3-way enum) | next-month 10Y excess return per country | statement-to-statement TF-IDF change (recommended) | signed IC > 0, t > 2 post-cutoff, and C beats B |
| US rates | FOMC statements, minutes, Treasury refunding | release times; WIRP | hawkish / neutral / dovish (recommended: the rates answer, no new call) | next-month tenor excess returns | statement TF-IDF change | as above |
| FX | the same statements, both sides of each pair | as above | policy-gap direction (recommended: from the two banks' answers, no new call) | next-month pair excess return | rate-differential change | as above |
| HY | issuer filings (8-K, 10-Q) of HY issuers; FOMC text | issuer CIK map for the 07b universe | distress signal per issuer (recommended: event_classifier's enum) aggregated to the index | next-week HY excess over Treasuries | LF98OAS change | section 6: C beats B on Sharpe and drawdown post-cutoff |
| Commodities | EIA weekly, OPEC monthly, WASDE | EIA/OPEC/WASDE archives with release times | supply surprise up / none / down vs the previous report (recommended) | next-month second-nearby excess return | the report's own number vs survey median | as above |

Common: post-cutoff years only (models.training_cutoff); 2025 sealed; the same served models and
token rule as text_features; every choice above goes to the register as pending before any run.
