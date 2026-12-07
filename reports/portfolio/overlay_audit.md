# Audit: what the LLM risk manager actually did (v1 overlay, 2024 and 2026)

Every decision of the frozen v1 overlay runs (Llama 3.1 70B via OpenRouter, a preview; Qwen2.5
72B, official), checked against its own input and against what the market did next.
Script: `scripts/audit_overlay.py`. Numbers: `reports/portfolio/overlay/audit/audit.json`.
This audit changes no result. 2025 prices are never read, so decisions in late 2024 have shorter
follow-up windows.

## Summary

1. **The model is honest but not skilled.** Its quotes come from its inputs (88% word for word
   for Llama). It doesn't make up evidence. But its cuts did no better than chance at picking the
   stocks that went on to lag.
2. **It mostly sells after a drop.** It cut about half the stocks that had fallen more than 10% in
   the past month, and 6-10% of those that had risen more than 10%. Its "risk management" is
   largely a reaction to the recent price.
3. **Its whole-book cuts came after fear spikes, near lows.** In weeks it cut, VIX averaged 22-26
   (normal weeks: 15-18), and SPY then rose 4.5-5.4% over the next month, against 0.4-1.6% after
   normal weeks.
4. **The two models agree on holds, not on cuts.** They gave the same answer on 90% of earnings
   decisions, but only about half of the cuts were made by both.
5. **Cash was the costly part.** Each cut moved money to cash in a rising market. Even where the
   cut stock lagged SPY, it usually still rose, so cash did worse.

## 1. What it did

| | Llama 2024 | Llama 2026 | Qwen 2024 | Qwen 2026 |
|---|---|---|---|---|
| Post-earnings decisions cut | 22% (85 of 391) | 15% (56 of 370) | 21% (81 of 391) | 15% (56 of 370) |
| Pre-earnings decisions cut | 9% (37 of 391) | 12% (46 of 369) | 18% (69 of 391) | 20% (72 of 369) |
| Filing decisions cut | 2 of 5 | 3 of 10 | 5 of 5 | 6 of 10 |
| Weeks cut to 85% | 2 of 53 | 4 of 46 | 2 of 53 | 4 of 46 |
| Answers it couldn't parse | 0 | 2 | 0 | 0 |

- All but 2 cuts were **trims** to half weight; there were only 2 full vetoes in four runs. It
  never cut the whole book below 85%.
- The prompts call holding "the right answer most of the time". The model still cut 1 in 5
  post-earnings decisions and up to 1 in 5 pre-earnings decisions.

## 2. Is its evidence real?

Every answer had to quote the evidence it used. Each quote was checked against the prompt.

| Evidence quotes | Llama | Qwen |
|---|---|---|
| Word for word in the input | 88% | 53% |
| Close paraphrase | 11% | 37% |
| Flagged: number or wording not found | 1% | 10% |

- On cut decisions, 39 of about 1,300 quotes were flagged.
- I checked four by hand:
  - **Three were real but reformatted.** Deere's "$15.235 billion" is "$15,235" in the release's
    table. Tesla's operating-income figures came from a table row.
  - **One was an interpretation:** "concerns about Elon Musk's behavior potentially impacting
    sales" (Qwen, Tesla, 2024-01-02). The input only had a gossip headline about Musk's religious
    views. Qwen turned that into evidence for a trim.
- **Verdict:** the model reads its inputs and quotes them faithfully. Qwen paraphrases more and
  sometimes stretches thin news into a reason. Made-up evidence is not the problem.

## 3. Why it cut (its own stated reasons)

| Theme in the reason (a reason can have several) | Llama | Qwen |
|---|---|---|
| Guidance or outlook | 42% | 33% |
| Falling results | 37% | 47% |
| Hedged wording ("may weigh", "could", "potential") | 58% | 74% |
| Negative news or downgrades | 14% | 21% |
| Stock price or volatility | 11% | 20% |
| Impairment or restructuring | 11% | 15% |
| Says "uncertainty" outright | 4% | 7% |

- The prompts say **"do not cut on general uncertainty"**. Few reasons say "uncertainty" outright,
  but most use hedged wording: "may weigh on the stock in the near term". That's the same thing in
  other words.
- Reasons are often generic and would fit most releases: "a decline in revenue", "guidance below
  analyst estimates".
- **Most-cut names:** Boeing, Nike, Tesla, Mosaic, Campbell's, UnitedHealth, AbbVie. These are names
  with a run of bad news, cut again and again. Tesla was cut 20 times by Qwen.

## 4. What drives a cut: the recent price

| Stock's last-20-day return | Llama cut rate | Qwen cut rate |
|---|---|---|
| fell more than 10% | **48%** | **57%** |
| fell 5-10% | 21% | 27% |
| fell 0-5% | 16% | 19% |
| rose 0-5% | 11% | 15% |
| rose 5-10% | 11% | 14% |
| rose more than 10% | **6%** | **10%** |

By volatility, the most volatile quarter of stocks was cut 3-4 times as often as the calmest.

The prompt shows the 20-day return and volatility. The model leans on them heavily: a fall in
price makes a cut 5-8 times more likely. That's a simple "sell after a drop" rule, which needs
no LLM, and selling after a drop tends to sell low.

## 5. What happened next

**Single-name cuts.** This table compares the cut stock's next-20-day return against the stocks
the model held at the same kind of decision. Both are measured relative to SPY. A positive number
means the cut was right.

| | Llama 2024 | Llama 2026 | Qwen 2024 | Qwen 2026 |
|---|---|---|---|---|
| Post-earnings cuts | **+1.1 pts** | 0.0 | +0.5 | **-1.4** |
| Pre-earnings cuts | **-0.9** | -0.1 | -0.3 | +0.7 |
| Share of cut stocks that lagged SPY | 58% | 52% | 59% | 49% |

- **No consistent edge.** The sign flips between years, models and decision types.
- The one possible pattern: post-earnings cuts in 2024. But Qwen got the same decision type wrong
  in 2026.
- **Best calls:**
  - Oracle, 2026-06-11: it flagged a $40 billion financing and negative free cash flow, and the
    stock lagged SPY by 32 points.
  - Abbott, 2026-04-16: lowered guidance, and the stock lagged by 17 points.
  - Mosaic, 2026-04-08: an impairment filing, and the stock lagged by 17 points.
- **Worst calls:**
  - Tesla, 2024-10-23: cut before earnings, and it beat SPY by 28 points.
  - EOG, 2026-02-25: cut on its impairments; it beat SPY by 28 points.
  - Akamai, 2026-02-20: cut on its guidance; it beat SPY by 20 points.
  - Nike, 2026-10-02: cut on its guidance; it beat SPY by 18 points.

**Whole-book (weekly) cuts.** There were 12 cut-weeks across the four runs, all to 85%:

| | VIX at the decision | SPY over the next 20 days |
|---|---|---|
| Weeks it cut | 22-26 on average | **+4.5% to +5.4%** |
| Weeks it stayed in | 15-18 | +0.4% to +1.6% |

- **It cut after the fear had already spiked:** August 2024, and March-April 2026. Those were close
  to the lows.
- **Qwen's reasons are mostly about the VIX and the drawdown,** which it saw in the prompt. That's
  the same trigger as the simple VIX rule, only noisier.
- **Llama's reasons cite the Fed.** On 2024-09-06 it cut while quoting Governor Waller on *easing*,
  the opposite of a risk signal.

## 6. Do the two models agree?

| Decision type | Same answer | Cut by either | Cut by both |
|---|---|---|---|
| Post-earnings | 90% | 176 | 104 (59%) |
| Pre-earnings | 90% | 150 | 74 (49%) |
| Weekly | 92% | 10 | 2 |
| Filings | 47% | 12 | 4 |

The high agreement comes from the many holds. When either model cuts, the other agrees only about
half the time. So the cuts are less a clear reading of the text than a borderline call.

## 7. Process issues found

- **Earnings = any item 2.02 8-K.** This includes Tesla's quarterly delivery figures, so some
  "earnings" decisions are about delivery releases (stated in the pre-registration).
- **The same stock can be cut twice on one day** when a filing and a release arrive together
  (Nike, 2026-10-02). The deeper cut applies, so there's no double count in returns.
- **The prompts show price momentum.** The 20-day return and volatility are in every prompt, and
  the audit shows the model leans on them more than on the text.

## What this means for the next version

1. **Take price out of the single-name prompts,** or test them with and without it. Otherwise the
   LLM acts as an expensive momentum rule.
2. **Don't send freed weight to cash** in a rising market. Even a good stock call loses money that
   way. That's the reason for the reallocation change (overlay v2).
3. **Don't let the LLM time the whole book.** It reacts to VIX spikes late. Market exits should come
   from a signal that triggers them, and the LLM should only check that signal against the text.
4. **Keep the evidence requirement.** It works: the quotes are real and make every decision
   auditable, as this report shows.

These come from looking at 2024 and 2026, so any version built on them must be tested on later
data.
