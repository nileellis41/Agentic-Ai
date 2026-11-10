# LLM capability audit (2024, 47 events)

What the LLM agent's scores are worth, recomputed from saved runs. IC = Spearman rank correlation of score with the stock's return minus SPY; brackets are 95% bootstrap intervals; * = the interval excludes 0. 2024 is likely before the model's training cutoff, so every LLM number here is an upper bound: skill and memory of the outcome look the same until post-cutoff events are scored.

## Findings

1. **Reads the news well.** IC against the overnight gap: +0.43, against +0.29 for a simple beat/miss score.
2. **Ranks beats against each other.** Within the 37 double beats, where a beat/miss rule scores every event the same, the agent's IC is +0.49 [+0.20, +0.72] *. This is its clearest value over a formula.
3. **No tradable edge from the open.** IC against day 0: +0.07; against day 1: +0.06. By the decision-time open the market has priced what the agent reads. The small day-1 follow-through that does exist is predicted by the plain beat/miss score and quant v4 (section 1), not by the LLM, and only from the day-0 close. See reports/day1_arm.md and reports/portfolio.md.
4. **Extracts beat/miss mostly right:** EPS 43 of 46, revenue 40 of 46. EPS errors are GAAP vs adjusted mix-ups.
5. **More tool use did not help.** The variants mostly give the same ranking; the tools retrieve past earnings and returns, which carry little signal.

## 1. IC by return window

Same 47 events for every signal. The gap and 3-day window measure understanding of the news; day 0 and day 1 are what a trade at the open can earn.

| Signal | Events | Gap (not tradable) | Gap + day 0 | 3-day (gap + day 0 + day 1) | Day 0 (tradable) | Day 1 (tradable) |
|---|---|---|---|---|---|---|
| LLM agent | 47 | +0.43 [+0.17, +0.66] * | +0.41 [+0.15, +0.65] * | +0.36 [+0.06, +0.62] * | +0.07 [-0.22, +0.33] | +0.06 [-0.26, +0.35] |
| Investigator | 46 | +0.36 [+0.09, +0.59] * | +0.34 [+0.08, +0.56] * | +0.29 [+0.01, +0.52] * | +0.04 [-0.22, +0.29] | +0.03 [-0.27, +0.30] |
| All-tools | 47 | +0.37 [+0.09, +0.61] * | +0.35 [+0.09, +0.59] * | +0.27 [-0.02, +0.53] | +0.03 [-0.25, +0.29] | -0.01 [-0.31, +0.30] |
| Beat/miss score (no LLM) | 47 | +0.29 [+0.08, +0.50] * | +0.18 [-0.03, +0.40] | +0.42 [+0.22, +0.61] * | +0.01 [-0.25, +0.27] | +0.36 [+0.13, +0.56] * |
| Quant v4 (no LLM) | 47 | +0.08 [-0.17, +0.33] | +0.07 [-0.20, +0.35] | +0.29 [+0.03, +0.55] * | -0.02 [-0.31, +0.29] | +0.33 [+0.07, +0.58] * |

All test years, no LLM (2015 and 2020 onward):

| Signal | Events | Gap (not tradable) | Gap + day 0 | 3-day (gap + day 0 + day 1) | Day 0 (tradable) | Day 1 (tradable) |
|---|---|---|---|---|---|---|
| Beat/miss score | 287 | +0.25 [+0.15, +0.36] * | +0.21 [+0.10, +0.32] * | +0.25 [+0.14, +0.35] * | +0.08 [-0.05, +0.19] | +0.21 [+0.09, +0.32] * |
| Quant v4 | 287 | +0.26 [+0.16, +0.37] * | +0.22 [+0.11, +0.33] * | +0.26 [+0.16, +0.37] * | +0.03 [-0.09, +0.16] | +0.22 [+0.11, +0.33] * |

## 2. Beyond beat/miss

Mix in 2024: double miss: 2, mixed: 8, double beat: 37. When nearly every company beats, beat/miss cannot tell events apart; the question is how good each beat is.

| Events | Agent IC vs the gap |
|---|---|
| All 47 | +0.43 [+0.17, +0.66] * |
| Double beats only (37) | +0.49 [+0.20, +0.72] * |

## 3. Extraction accuracy

The agent's own EPS and revenue, compared with consensus, give the same beat/miss call as FMP's consensus-basis actuals for EPS on 43 of 46 events and revenue on 40 of 46. EPS disagreements:

| Event | Agent's EPS | Consensus-basis actual | Consensus |
|---|---|---|---|
| JPM 2024-01-12 | 3.04 | 3.97 | 3.73 |
| BAC 2024-01-12 | 0.35 | 0.70 | 0.68 |
| BAC 2024-04-16 | 0.76 | 0.83 | 0.76 |

Planned fix: extract GAAP and adjusted EPS separately and compare like with like.

## 4. Tool use

| Variant | Scored | Tool calls per event | Rank agreement with plain agent | Same direction as plain agent |
|---|---|---|---|---|
| Plain agent (model chooses tools) | 47 | 1.1 | +1.00 | 47 of 47 |
| All-tools (code calls every tool) | 48 | 4.0 | +0.89 | 44 of 47 |
| Investigator (must digest, then investigate) | 47 | 2.6 | +0.87 | 41 of 46 |

## 5. Tradability: the finding

The return every IC above calls 'the gap' runs from the close before the release to the decision-day open. It happens before the decision time and cannot be traded. Measured from the open, the agent's IC is about zero on day 0 and day 1, and the confident-only portfolio does not beat an equal-weight basket of the same companies on its pre-set holding period (reports/portfolio.md). The agent's skill is interpreting earnings news; the market interprets it as fast. The one tradable pattern found, a small day-1 continuation from the day-0 close, comes from beat/miss and the gap itself, which need no LLM (reports/day1_arm.md).

## Caveats

- One year, 47 events, 13 large companies chosen with today's knowledge.
- Pre-cutoff: the post-cutoff live window and the 2025 holdout are the real test.
- Several windows and holding periods were examined; a single significant cell can be chance.
