# Prior Work Report: What Ada-Lovelace and v2 Give the Earnings Build

**For:** `docs/prompts/claude_code_prompt_earnings_build.md` (Temporal Contamination, earnings build, Phases 0 to 4)
**Sources reviewed:** `Q1/Ada-Lovelace (The-Fiance-Chatbot)` and `Q1/v2` (Ada Research v2). Nothing else.
**Date:** 2026-10-22

---

## 1. Bottom line

Neither project is a pipeline you can copy. Both are interactive apps (Gradio/PyQt chatbot, Dash workbench) built for "latest filing, answer now". They fetch live data and do not keep point-in-time history. They have no disk cache, no holdout logic, no event table and no returns math. They also break several hard constraints of the new build (silent fallbacks, no temperature pinning, placeholder User-Agent).

What carries over is **know-how and small pieces of code**:

| Worth reusing | From | Goes to |
|---|---|---|
| EDGAR ticker→CIK via `company_tickers.json`, submissions API, Archives URL pattern | Ada `data_sources/edgar_client.py` | `src/tc/data/edgar.py` |
| EDGAR rate limiter (9 req/s, under SEC's 10/s) | Ada `market_bridge/utils/helpers.py` `RateLimiter` | `edgar.py` / shared HTTP layer |
| HTML → text cleaner and HTML table extractor | Ada `market_bridge/utils/helpers.py` `clean_html`, `extract_tables_from_html` | Ex. 99.1 text extraction |
| Table → pipe text renderer | Ada `pdf_parser.py` `_table_to_markdown` | Ex. 99.1 "keep tables as pipe text" |
| FMP `/stable/` base URL, premium-error detection | v2 `core/fmp_client.py` | `src/tc/data/fmp.py` |
| Earnings JSON schema prompt (guidance raised/maintained/lowered, surprise fields) | Ada `market_bridge/config/settings.py` `EARNINGS_ANALYSIS_PROMPT` | starting point for `llm/schema.py` + `analyst.py` |
| Code-fence stripping and JSON salvage parser | v2 `llm_analyzer._strip_code_fence`, Ada `synthesis/engine._parse_json_response` | pre-validation step before pydantic |
| 8-K item list for earnings (2.02, 7.01, 9.01) and filter logic | Ada `market_bridge/config/settings.py`, `sec_api_client.get_latest_earnings_8k` | 8-K Item 2.02 index |
| Loughran-McDonald lexicon and scorer, with tests | v2 `data/lm_lexicon.py`, `core/sentiment_analyzer.py`, `tests/test_sentiment.py` | optional non-LLM text baseline (not in the prompt's scope) |

---

## 2. Project summaries

### 2.1 Ada-Lovelace (Finance Chatbot)

A RAG chatbot. Claude (Sonnet) is the reasoning layer. Keyword intent detection routes each question to FRED, EDGAR, Polygon, or ChromaDB. A sub-package called **Market Bridge** runs deeper filing analysis through the paid sec-api.io SDK.

| Module | What it does | Relevance |
|---|---|---|
| `data_sources/edgar_client.py` | Resolves ticker→CIK from `www.sec.gov/files/company_tickers.json`. Lists filings from `data.sec.gov/submissions/CIK##########.json`. Downloads and strips HTML with BeautifulSoup. | **High.** This is the only direct EDGAR code in either project. |
| `market_bridge/data_sources/sec_api_client.py` | Uses the sec-api.io SDK (`QueryApi`, `ExtractorApi`, `XbrlApi`, `RenderApi`). `get_latest_earnings_8k` filters for items 2.02/7.01. `pull_earnings_transcript` extracts Item 2.02 text and falls back to the raw 8-K. | **Medium.** The logic is reusable, but sec-api.io is a paid third party that the stack does not list. Use plain EDGAR instead. |
| `market_bridge/utils/helpers.py` | `RateLimiter` (min-interval limiter set to 9/s), `build_session`, `clean_html`, `normalize_text`, `extract_tables_from_html` | **High.** Small, self-contained, easy to port. |
| `market_bridge/config/settings.py` | 10-K/10-Q/8-K section maps, `ITEMS_8K_EARNINGS`, `EARNINGS_ANALYSIS_PROMPT` (JSON schema with `guidance.direction`, `eps_surprise`, `revenue_surprise`, `signal`, `conviction`) | **Medium.** The schema idea maps closely onto Phase 4. |
| `market_bridge/synthesis/engine.py` | Claude call wrapper that logs input and output tokens, plus a 3-stage JSON parse fallback | **Medium.** Has no temperature, no cache and no prompt hash. |
| `market_bridge/chunking/semantic_chunker.py`, `template_chunker.py` | Sentence-embedding semantic chunking (MiniLM), plus paragraph sub-chunking with overlap | **Low.** Phase 4 caps input near 3,000 tokens of selected sections, so chunking isn't needed. |
| `pdf_parser.py` | pdfplumber text and tables, a Claude-vision fallback for scanned PDFs, `_table_to_markdown` | **Low-Medium.** The table renderer is useful. |
| `rag.py`, `core.py`, `ui/` | ChromaDB store, intent router, PyQt/Gradio UI | **None.** Out of scope. |

### 2.2 v2 (Ada Research workbench)

A Dash/PyQt research workbench with six tabs: PDF sentiment, FRED macro, and four FMP tabs (market, sectors, analysts, screener). It is packaged with `pyproject.toml` under `src/ada_research/`.

| Module | What it does | Relevance |
|---|---|---|
| `core/fmp_client.py` | One `FmpClient` on `https://financialmodelingprep.com/stable`. The README notes that legacy `/api/v3/` was retired in Aug 2025. `_get` raises `FMPPremiumError` on subscription errors. Endpoints used: `/quote`, `/profile`, `/historical-price-eod/full`, `/analyst-estimates`, `/ratings-*`, `/price-target-*`, `/grades*`, sector/industry snapshots and P/E, screener | **High** for the HTTP pattern and base URL. **Low** for endpoints: none of the needed earnings endpoints (constituents history, earnings calendar, surprises, transcripts, news) are implemented. |
| `core/llm_analyzer.py` | Anthropic client. Pinned dated model id (`claude-haiku-4-5-20251001`). JSON-only system prompt. Uses `cache_control: ephemeral` prompt caching. Strips code fences. Maps score to signal. Degrades gracefully if no key. | **Medium.** The structure is fine, but the graceful-degradation and no-temperature behavior must be reversed. |
| `core/sentiment_analyzer.py` + `data/lm_lexicon.py` | Loughran-McDonald scorer with 3-token negation, intensity multipliers, and compound score normalized by √N. Fully tested. | **Optional.** A cheap, contamination-free text baseline to compare the Analyst against later (fits the "Analyst must beat a non-LLM baseline" theme). Not required by Phases 0-4. |
| `core/chunker.py` | Word-based chunks plus hand-rolled TF-IDF retrieval | **Low.** Could serve "retrieval of prior-quarter release" but is overkill. |
| `utils/config.py`, `utils/logger.py` | dotenv config with `has_*_key()` checks, standard logger | **Low.** Replace with `config.yaml` + env per the prompt. |
| `tests/test_sentiment.py` | pytest class-based tests | Shows test style only. |

---

## 3. Gaps against the build's hard constraints

Each item below is behavior in the old code that **must not** be carried over.

| Constraint | What the old code does | Required change |
|---|---|---|
| 1. Point-in-time | EDGAR client uses `filingDate` (date only). Neither project stores timestamps of when data became public. | Use `acceptanceDateTime` from the submissions JSON for `release_ts`. Stamp every row. |
| 2. Sealed 2025 holdout | No concept of a holdout | New: `holdout` flag and a `--unseal-holdout` gate, with tests |
| 3. Cache every call | No disk cache anywhere (only `lru`-style in-memory use and Anthropic prompt caching, which is not a response cache) | New `cache.py`: hash of (endpoint/model, version, params/prompt, input) → disk, plus `--refresh` |
| 4. LLM determinism | No `temperature` set (API default is 1.0). Ada falls back to a model name from env. No prompt hash or raw-output log. | `temperature=0`, model + version from config, log API version, timestamp, prompt hash and raw output |
| 5. Secrets / EDGAR UA | Ada defaults `EDGAR_USER_AGENT` to `"FinanceChatbot research@example.com"`. Polite `sleep(0.2)` only. | Read UA from env and fail if it's missing. Use the shared 10 req/s limiter. |
| 6. No silent defaults | v2 `FmpClient.safe()` returns `None` on any error. LLM analyzer returns an "unavailable" result. Ada's JSON parser returns `{"raw_response":…, "parse_error": True}`. | Record missing data explicitly and count it in `data_checks.md`. Invalid LLM output gets one retry, then is logged as failed. |
| 7. Verify FMP endpoints | v2 endpoints were current as of its build. The earnings endpoints were never used. | Verify each against current FMP docs and record the endpoint in the cache metadata. |
| Stack | Both use `requests`, pandas, and pip/setuptools. Ada adds chromadb, langchain and sec-api. | `httpx` with retry, polars/duckdb/parquet, `uv`, pydantic v2, ruff |

---

## 4. EDGAR: specific notes for `edgar.py`

These issues in the Ada EDGAR client matter for the earnings build:

1. **`primaryDocument` is the 8-K cover, not Ex. 99.1.** The press release lives in a separate exhibit file. You need the filing index (`/Archives/edgar/data/{cik}/{accession_no_dashes}/` index JSON or `-index.htm`) to find the document whose type is `EX-99.1`.
2. **The submissions JSON `filings.recent` holds only the most recent ~1,000 filings.** For 2015 coverage on active filers, also page through the `filings.files[]` JSONs.
3. **The `items` field in the submissions JSON** lists 8-K items (e.g. `"2.02,9.01"`). Filter on it directly. You don't need sec-api.io for this.
4. **Use `acceptanceDateTime`, not `filingDate`.** Filings accepted after 17:30 ET carry the next business day's filing date. Acceptance time is the correct `release_ts`.
5. Ada's `_resolve_cik` builds an unused `browse-edgar` params dict (dead code). Port only the `company_tickers.json` lookup. Note that this file maps **current** tickers only, so delisted or renamed S&P names will be unmapped and need logging (as the prompt requires).

---

## 5. FMP: specific notes for `fmp.py`

- Keep v2's base URL (`/stable`) and its premium-error detection. Change it from "return None" to "raise or record missing".
- v2 sends the key as an `apikey` query param. A hashed cache key must **exclude** `apikey` so that cache hits survive a key rotation and the key never lands in cache metadata.
- Endpoints the build needs that **neither project implements**: historical S&P 500 constituents, earnings calendar (with bmo/amc time), EPS/revenue actual vs estimate, earnings-call transcripts, per-symbol news, and unadjusted daily bars. Per constraint 7, look these up in current FMP docs. Don't infer them from v2.
- Both `.env` files already hold an `FMP_API_KEY`. Plan tier is unknown. v2's premium-error handling suggests some endpoints were gated, so confirm that transcripts and historical constituents are covered by the plan before Phase 1.

---

## 6. LLM layer: notes for `client.py`, `schema.py`, `analyst.py`

- **Schema seed.** Ada's `EARNINGS_ANALYSIS_PROMPT` already asks for `guidance.direction ∈ {raised, maintained, lowered, withdrawn}`, `eps_surprise`, `revenue_surprise` and a signal. The new schema replaces these with numeric `eps_actual`, `revenue_actual`, `score ∈ [-1,1]`, `confidence ∈ [0,1]`, `guidance_change ∈ {raised, maintained, lowered, none}` and a `rationale` of at most 80 words. Drop `withdrawn` or map it explicitly, and drop the `management_tone`/`macro_context` inputs. Macro context adds cutoff-sensitive information the study does not want.
- **JSON hygiene.** Reuse `_strip_code_fence` before pydantic validation. Do **not** reuse Ada's "find any `{...}`" salvage. That is the kind of silent recovery constraint 6 rules out. Use one retry, then log the call as failed.
- **Backends.** Both projects call only the Anthropic SDK. The OpenAI-compatible backend for vLLM (OLMo / Llama 3.1 8B / Qwen 2.5 7B on NYU HPC) is entirely new work.
- **Prompt caching.** v2's `cache_control: ephemeral` pattern is worth keeping for the shared system prompt on the paid backend. It cuts cost but is not a substitute for the disk response cache.

---

## 7. Environment and keys

Both projects carry the same `.env` key **names** (values not read into this report): `FMP_API_KEY`, `ANTHROPIC_API_KEY`, `SEC_API_KEY`, `FRED_API_KEY`, `POLYGON_API_KEY`, `EIA_API_KEY`, `ALPACA_*`, `NASDAQ_API_KEY`, `VINTAGE_ALPHA_KEY`. Both `.gitignore` files exclude `.env`.

For the new repo:
- Needed: `FMP_API_KEY`, `ANTHROPIC_API_KEY` (or another vendor), and **`EDGAR_USER_AGENT`, which neither `.env` defines**. Add it with your real name and email.
- Not needed in Phases 0-4: SEC_API, FRED, Polygon, EIA, Alpaca, Nasdaq, Vintage Alpha.

---

## 8. Open items surfaced by this review

1. **Proposal version mismatch.** The build prompt cites "proposal v4" (S&P 500 earnings). The newest scope in `VIP/Agentic Ai/drafts/` is `project_scope.pdf` = **v3**, which still targets EIA/energy futures with minute bars. Put v4 in the folder so the build has a reference copy, or confirm the prompt is the source of truth.
2. **FMP plan coverage** for transcripts (2015+), historical constituents and consensus estimates is unconfirmed. This drives data checks 1 and 2.
3. **Ticker→CIK for removed constituents.** `company_tickers.json` lacks delisted names. Decide the fallback before Phase 1 (e.g. FMP profile CIK field, or EDGAR full-text/company search), and record it as a source.
4. **Optional LM-lexicon baseline.** Porting v2's tested scorer costs very little and gives a contamination-free text baseline beside SUE. It isn't in the prompt, so add it only if you approve (per "ask before adding").

---

## 9. Suggested port list (small, concrete)

| Copy/adapt | Lines (approx.) | Into |
|---|---|---|
| `RateLimiter`, `clean_html`, `normalize_text`, `extract_tables_from_html` (Ada `market_bridge/utils/helpers.py`) | ~70 | `src/tc/data/edgar.py` or a `src/tc/data/text.py` helper |
| `_table_to_markdown` (Ada `pdf_parser.py`) | ~20 | Ex. 99.1 table → pipe text |
| `company_tickers.json` lookup (Ada `edgar_client._resolve_cik`, cleaned) | ~15 | `edgar.py` |
| `BASE_URL`, `FMPPremiumError`, `_get` error parsing (v2 `fmp_client.py`) | ~30 | `fmp.py`, rewritten on httpx + cache, with no `safe()` |
| `_strip_code_fence` (v2 `llm_analyzer.py`) | ~4 | `analyst.py` |
| `ITEMS_8K_EARNINGS` + item filter idea | ~10 | `edgar.py` |

Everything else in the build (cache, store, event builder, returns, baseline, coverage, checks, holdout sealing, the vLLM backend, tests) is new.
