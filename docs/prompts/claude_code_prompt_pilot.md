# Claude Code prompt: low-functionality pilot (run this first)

Read `CLAUDE.md` and `docs/process_map.md` first. The hard rules apply, except where this prompt approves something explicitly.

## Goal

Test whether there is a contamination effect worth the full build, using 50 events, one script, and under $5 of LLM calls. The pilot also produces a rough effect size for the power analysis in pre-registration (locks Oct 30).

Prior work lives in `Q1/Ada-Lovelace (The-Fiance-Chatbot)` and `Q1/v2`.

**Skip in this pilot:** JEV, Alpaca, OLMo labels, transcripts, coverage terciles, token probabilities, the control plane, chunking, embeddings, and full-universe runs.

**Approved dependencies for the pilot only:** `anthropic`, `beautifulsoup4`, `lxml`, `yfinance`, `scipy`.

## Holdout rule

The 2025 holdout stays sealed. The pilot uses no events dated in 2025. Post-cutoff events come from 2026 only.

## Files

```
pilot/
  events.csv          # generated in Step 1, reviewed by me
  config.yaml         # model, documented cutoff, cost cap
src/tc/pilot/
  edgar_lite.py       # ported EDGAR pieces
  text.py             # ported HTML and table cleaners
  prices.py           # daily bars and reaction returns
  prompts.py          # recall, score, positive-control prompts
  mask.py             # rule-based masking
  lm_baseline.py      # ported Loughran-McDonald scorer
  run.py              # orchestrates steps 2 to 6
scripts/pilot.py      # CLI entry
reports/pilot.md
```

## Ports (small pieces only)

| Port | From | Fix |
|---|---|---|
| `company_tickers.json` CIK lookup, submissions API | Ada `data_sources/edgar_client.py` | Take `EX-99.1` from the filing index, not `primaryDocument`. Use `acceptanceDateTime`. Read the User-Agent from `EDGAR_USER_AGENT` and fail if it is missing |
| `RateLimiter`, `clean_html`, `extract_tables_from_html` | Ada `market_bridge/utils/helpers.py` | None |
| `_table_to_markdown` | Ada `pdf_parser.py` | None |
| Anthropic client pattern | v2 `core/llm_analyzer.py` | Add `temperature=0`. Remove the "unavailable" fallback; raise instead |
| `_strip_code_fence` | v2 `core/llm_analyzer.py` | None |
| Scoring prompt seed | Ada `market_bridge/config/settings.py` `EARNINGS_ANALYSIS_PROMPT` | Drop the macro context and tone fields |
| Loughran-McDonald lexicon and scorer, with its tests | v2 `data/lm_lexicon.py`, `core/sentiment_analyzer.py`, `tests/test_sentiment.py` | None |

Do not port: sec-api.io, the RAG/ChromaDB layer, the chunkers, the intent router, Polygon, or the JSON salvage parser.

## Step 1: build the event list (stop after this step)

1. Universe: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, NFLX, AMD, JPM, plus 5 more mega caps you propose.
2. From EDGAR submissions, list 8-K filings with item 2.02 for each name.
3. Derive timing from `acceptanceDateTime` (ET):
    - before 09:30 = BMO
    - after 16:00 = AMC
    - anything else = intraday; flag it and exclude it
4. Select:
    - 25 pre-cutoff events, dated 2019 to 2022
    - 25 post-cutoff events, dated in 2026 and after the model's documented cutoff in `pilot/config.yaml`
    - Spread the selections across names and quarters.
5. The script must refuse to run if any post event falls on or before the documented cutoff, or in 2025.
6. Write `pilot/events.csv` with these columns: ticker, cik, accession, acceptance_ts, timing, period, set (pre/post).

**Stop.** I review the list before any LLM call.

## Step 2: prices and reaction

- Use daily bars from FMP if `FMP_API_KEY` is set and the plan returns historical EOD; otherwise use `yfinance`. Record the source per event.
- `ret_reaction` = last close before release to first open after release, minus SPY over the same window.
- Log any missing bar and drop that event. Never fill a missing bar.

## Step 3: text

- Fetch Ex. 99.1, clean it, and keep tables as pipe text.
- Trim to about 3,000 tokens by section priority: headline results, guidance, then the main financial table. Log the truncation.

## Step 4: LLM calls (one model, cached)

Run four call types per event. All use temperature 0 and the pinned model from config. Cache every call on disk, keyed by the SHA-256 of model, prompt, and input.

| Call | Input | Output |
|---|---|---|
| Recall | No document: "Did [company]'s stock rise or fall on the first trading day after its [period] earnings release?" | up / down / unknown |
| Score | Release text | JSON: score [-1, 1], confidence [0, 1], guidance_change {raised, maintained, lowered, withdrawn, none} |
| Masked score | Masked release text | Same JSON |
| Positive control (10 events) | Release text plus the line "The stock moved [actual direction and %] after this release." | Same JSON |

**Validation:** strip code fences, validate with pydantic, allow one retry with the error message, then log the call as failed.

**Cost cap:** stop if spend reaches the cap in config (default $5).

## Step 5: masking (pilot version)

- Remove the company name, legal name variants, ticker, and product and executive names from a per-ticker list in `pilot/config.yaml`.
- Remove dates, years, fiscal quarters, and periods.
- Replace absolute dollar amounts with `[AMOUNT]`. Keep percentages and growth rates.
- Test that no listed identifier survives in the masked text.

This differs from v4, which converts dollars to growth rates. Note the difference in the report.

## Step 6: LM baseline

Score each unmasked release with the Loughran-McDonald scorer. It makes no LLM calls and cannot be contaminated.

## Report: `reports/pilot.md`

| Metric | Pre | Post |
|---|---|---|
| Recall accuracy (up/down calls only) | | |
| Recall "unknown" rate | | |
| Hit rate, sign(score) vs sign(ret_reaction) | | |
| Hit rate, masked | | |
| Hit rate, LM baseline | | |
| Spearman IC, score vs ret_reaction | | |
| Positive control: share of scores matching the injected direction | | |

Also report:

- The difference-in-differences estimate: (unmasked minus masked hit rate) pre, minus the same post.
- Bootstrap 95% intervals (2,000 resamples) on recall accuracy, hit rates, and the DiD estimate.
- Total calls, cache hits, cost, failed validations, and dropped events with reasons.
- A one-paragraph read: effect present, absent, or unclear, and the implied minimum detectable effect at the full sample size.

## Done when

- `uv run pytest` passes, including the masking test, the post-cutoff refusal, and the 2025 refusal.
- A second run of `scripts/pilot.py` makes zero LLM calls.
- `reports/pilot.md` is written.

## After the pilot

Do not start `claude_code_prompt_agent_layer.md` until I have reviewed `reports/pilot.md`.
