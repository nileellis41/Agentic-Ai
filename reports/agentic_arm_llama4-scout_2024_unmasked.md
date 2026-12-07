# Agentic Analyst arm (H9, exploratory)

Exploratory: no confirmatory claim. Scores stay out of H1 to H8 and the positions.

| Measure | Value |
|---|---|
| Events | 48 |
| Skipped, no press release text | 0 |
| Scored | 47 |
| Failures by reason | {'schema': 1} |
| Events with a leak attempt | 0 |
| Leak-attempt rate | 0.0000 |
| Mean tool calls per event | 0.00 |
| Input / output tokens | 225172 / 8625 |
| Premium, fixed Analyst | not run |
| Premium, agentic Analyst | not run |
| Agentic minus fixed | not run |
| Stability | not run |

## Variants side by side

Paired events (every variant scored): 47 of 48.

| Variant | Scored | IC, own events | Hit rate, own | IC, paired | Hit rate, paired |
|---|---|---|---|---|---|
| Agent, unmasked | 47 | 0.0488 | 0.5532 | 0.0488 | 0.5532 |
| Quant sleeve (no LLM) | 48 | 0.1952 | 0.4167 | 0.1945 | 0.4043 |
| Quant v2, financials (no LLM) | 48 | 0.0321 | 0.4167 | 0.0220 | 0.4043 |

Cost this run: $0.02 (fresh calls only; disk-cache hits are free).
