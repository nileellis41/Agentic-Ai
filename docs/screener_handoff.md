# Screener arm: handoff (paused 2026-11-17)

The user paused the session while on a phone hotspot and will resume on wifi. Read this file first, then `CLAUDE.md`.

## What the user asked for

- **Use every data source the project holds**, plus quantitative components, and **build a better trade criterion** than the news arm's sentiment × materiality > 0.65.
- Follow the user's three-stage spec (pasted 2026-11-17):
  1. **Stage 1:** a deterministic quant pre-filter: trend template, liquidity, volatility contraction, relative strength and range, volume accumulation, a fundamental growth floor, and universe and event hygiene.
  2. **Stage 2:** an LLM determinator at temperature 0, with a weighted rubric and disqualifying flags. Its verdict is APPROVE_SETUP, WATCHLIST_ONLY or REJECT.
  3. **Stage 3:** Python recomputes the composite score and re-derives the verdict.
- Background: the news-arm report "Trade Report" (Claude Doc `65578ac8-761e-495e-95a0-f4c16f267621`) shows news book v3 at −10.3% in 2026. It used Benzinga only, and analyst-note trades lost $5.3k.

## Built so far (not yet tested, ruff not run)

| File | What it does |
|---|---|
| `config/screener.yaml` | All spec thresholds (none fitted), payload settings, determinator weights, GICS sector map, share-count tag priority |
| `src/tc/screener/config.py` | Strict pydantic config; `sector_of()` |
| `src/tc/screener/quant.py` | Indicators at the close of t, assigned to session t+1. Windows run per segment and never span the sealed 2025. Produces the price and volume criteria as booleans; null means missing |
| `src/tc/screener/fundamentals.py` | YoY growth in EPS and revenue as of each filing date (reuses `tc.features.financials`), joined to the last filing strictly before the decision day. Also market cap (shares × previous close) and sessions to the next expected 2.02 filing (last year + 364 days, as in book v4) |
| `src/tc/screener/payload.py` | Builds the Stage 1 → Stage 2 JSON: quant tags, Benzinga headlines (relative ages, no dates), EX-99.1 earnings-release excerpt, deterministic SEC filings notes, FMP analyst actions; "unavailable" when data is missing |
| `src/tc/screener/determinator.py` | The spec's system prompt (plus a note on unavailable fields), strict pydantic schema, `enforce_deterministic_verdict` (keeps the LLM's own score and verdict to count drift) |
| `scripts/screener_ingest.py` | **Ran.** EDGAR, cached. Writes `edgar_filings` (94 names, 728k filings, every form), `screener_xbrl` (EPS facts), `screener_shares` (all 94 names; GOOGL, META, NWSA and HRL use WeightedAverageNumberOfDilutedSharesOutstanding) |
| `scripts/ingest_grades.py` | **Ran** for 80 more names. FMP grades now cover 29 names; the other 65 return "restricted" on this key |
| `scripts/screener_stage1.py` | **Ran.** Writes `data/parquet/screener_stage1/stage1.parquet` and `reports/screener/stage1_checks.md`. No returns and no LLM involved |

## Stage 1 data checks (`reports/screener/stage1_checks.md`)

| Period | Sessions | Symbol-days | Stage 1 passes | Names | New setups |
|---|---|---|---|---|---|
| 2016–19 (calibration) | 1,005 | 94,470 | 19 | 3 (NFLX, NVDA, DE) | 9 |
| 2020–24 | 1,258 | 118,252 | 65 | 12 | 21 |
| 2026 | 215 | 20,142 | **0** | 0 | 0 |

Funnel for 2016–19: 94,470 → trend 19,156 → liquidity 17,946 → **ATR band 3–8%: 604** → VCP 325 → RS 260 → range 224 → up/down volume 177 → pocket pivot 70 → EPS 27 → revenue 20 → market cap 19 → earnings buffer 19.

## Problems to raise with the user (stop point: data checks, report and wait)

1. **2026 cannot be tested, because of how the holdout is sealed.** Bars never include 2025, so 2026 indicators start from zero history. SMA200 plus a 20-session slope needs about 220 sessions, and the 52-week range needs 252. 2026 has only 215, so 2026 coverage is 0% for range and about 60% for trend. Options:
   - (a) Unseal 2025 bars for features only. This is the user's call, under rule 2. Never pass `--unseal-holdout` ourselves.
   - (b) Shorter windows for 2026, which changes the spec.
   - (c) Run forward live: trend becomes computable around now, range around Jan 2027.
   - (d) Treat 2020–24 as the test. The quant stages are uncontaminated there, but the LLM was trained on those years.
2. **The spec suits a broad growth universe, not 94 large caps.** The ATR band (≥3% daily) removes most S&P names. Only 9 new setups in 4 calibration years is too few to fit or test anything. Options: widen the universe (needs bars and news for more names), or loosen the thresholds. That loosening would be fit on 2016–19 only, or set by the user.
3. **Institutional ownership has no point-in-time source.** 13F holdings aren't ingested, and FMP ownership isn't on the key. The criterion is not applied, and the config says `unavailable`.
4. **No earnings-call transcripts.** The EX-99.1 press release stands in. `payload.release_text` fetching (lazy, via `EdgarClient.press_release`) is **not wired yet**.
5. **The spec has no entry, exit or sizing rules.** Ask the user. Default idea: enter at the next open on APPROVE_SETUP; exits reuse book v3's stop/take/flat, with the exit grid fit on 2016–19 only.
6. Smaller notes:
   - Q4 EPS is the fiscal year minus nine months, an approximation.
   - Market cap is understated after a split. It only gates at $2B.
   - Bars are split-adjusted only, so the HON spin-off shows up as a fake crash.
   - The expected earnings date ignores early reporters.

## Next steps (once the user answers)

1. Write `tests/test_screener.py`:
   - Point-in-time checks: an indicator on day d uses no bar from day d; a filing dated d is not used on day d; no window spans the 2025 gap.
   - Stage 3 routing and flag rules.
   - The schema rejects `["NONE", X]`.
   - The payload never contains a calendar date.

   Then run `uv run pytest` and `uv run ruff check .`. Also silence the `join_asof` sortedness warnings in `fundamentals.py` (sort by symbol and key).
2. Wire the EX-99.1 fetch into the payload, then write `scripts/screener_determinator.py`: a pilot of N setups, `--cost-cap`, resume, logs of the prompt hash, raw output and tokens. **Stop and report pilot cost and throughput** before any full run.
3. Build the backtest once the user picks the entry and exit rules: fit on 2016–19, freeze with file hashes, run the test period once.
