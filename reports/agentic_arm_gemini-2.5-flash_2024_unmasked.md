# Agentic Analyst arm (H9, exploratory)

Exploratory: no confirmatory claim. Scores stay out of H1 to H8 and the positions.

| Measure | Value |
|---|---|
| Events | 48 |
| Skipped, no press release text | 0 |
| Scored | 46 |
| Failures by reason | {'schema': 2} |
| Events with a leak attempt | 1 |
| Leak-attempt rate | 0.0208 |
| Mean tool calls per event | 1.15 |
| Input / output tokens | 519372 / 10825 |
| Premium, fixed Analyst | not run |
| Premium, agentic Analyst | not run |
| Agentic minus fixed | not run |
| Stability | not run |

## Variants side by side

Paired events (every variant scored): 46 of 48.

| Variant | Scored | IC, own events | Hit rate, own | IC, paired | Hit rate, paired |
|---|---|---|---|---|---|
| Agent, unmasked | 46 | 0.1746 | 0.5217 | 0.1746 | 0.5217 |
| Quant sleeve (no LLM) | 48 | 0.1952 | 0.4167 | 0.2149 | 0.4348 |
| Quant v2, financials (no LLM) | 48 | 0.0321 | 0.4167 | 0.0348 | 0.4130 |

Cost this run: $0.00 (fresh calls only; disk-cache hits are free).
