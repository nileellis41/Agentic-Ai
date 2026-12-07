# Agentic Analyst arm (H9, exploratory)

Exploratory: no confirmatory claim. Scores stay out of H1 to H8 and the positions.

| Measure | Value |
|---|---|
| Events | 44 |
| Skipped, no press release text | 0 |
| Scored | 44 |
| Failures by reason | none |
| Events with a leak attempt | 3 |
| Leak-attempt rate | 0.0682 |
| Mean tool calls per event | 3.20 |
| Input / output tokens | 806926 / 14039 |
| Premium, fixed Analyst | not run |
| Premium, agentic Analyst | not run |
| Agentic minus fixed | not run |
| Stability | not run |

## Variants side by side

Paired events (every variant scored): 44 of 44.

| Variant | Scored | IC, own events | Hit rate, own | IC, paired | Hit rate, paired |
|---|---|---|---|---|---|
| Agent, unmasked | 44 | -0.0328 | 0.4318 | -0.0328 | 0.4318 |
| Quant sleeve (no LLM) | 44 | -0.0259 | 0.6591 | -0.0259 | 0.6591 |
| Quant v2, financials (no LLM) | 44 | -0.1318 | 0.6591 | -0.1318 | 0.6591 |

Cost this run: $0.22 (fresh calls only; disk-cache hits are free).
