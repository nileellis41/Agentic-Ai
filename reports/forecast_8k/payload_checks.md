# 8-K forecast payload checks

Years [2016, 2017, 2018, 2019]; lead 5 sessions (placeholder, not confirmed); cutoff at 16:00:00 ET. No returns, no LLM.

- Item 2.02 events: 1612, names: 94
- Payloads built: 1610; skipped: 2
- Payload size (chars): median 3223, max 16742
- Point-in-time guard passed on every built payload (it raises otherwise).

## Skipped events

| item | events | share |
|---|---|---|
| too_few_sessions | 2 | 0% |

## Missing components (events with at least one)

| item | events | share |
|---|---|---|
| prior_release_text | 1395 | 87% |
| fundamentals_gross_profit | 784 | 49% |
| headlines | 228 | 14% |
| price_context | 102 | 6% |
| fundamentals_revenue | 88 | 5% |
| fundamentals_operating_income | 21 | 1% |
