# Agentic Analyst arm (H9, exploratory)

Exploratory: no confirmatory claim. Scores stay out of H1 to H8 and the positions.

| Measure | Value |
|---|---|
| Events | 50 |
| Skipped, no press release text | 0 |
| Scored | 50 |
| Failures by reason | none |
| Events with a leak attempt | 2 |
| Leak-attempt rate | 0.0400 |
| Mean tool calls per event | 3.28 |
| Input / output tokens | 921272 / 16328 |
| Premium, fixed Analyst | not run |
| Premium, agentic Analyst | not run |
| Agentic minus fixed | not run |
| Stability | not run |

## Variants side by side

Paired events (every variant scored): 50 of 50.

| Variant | Scored | IC, own events | Hit rate, own | IC, paired | Hit rate, paired |
|---|---|---|---|---|---|
| Agent, unmasked | 50 | -0.0081 | 0.5306 | -0.0081 | 0.5306 |
| Quant sleeve (no LLM) | 50 | 0.0087 | 0.4600 | 0.0087 | 0.4600 |
| Quant v2, financials (no LLM) | 50 | -0.2669 | 0.4000 | -0.2669 | 0.4000 |

Cost this run: $0.25 (fresh calls only; disk-cache hits are free).
