# Send-off for 2026-12-08: EM FX morning session

Read this first tomorrow, then `docs/em_prereg.md`. The full history is in `docs/session_handoff.md`.

## Where things stand (end of 2026-12-07)

| Track | State |
|---|---|
| **LLM risk overlay on the enhanced index (V1)** | Frozen and run on OpenRouter for 2024 and 2026. **Failed for both models in both years**: lower Sharpe, worst drop about unchanged, timing no better than random cuts. A simple VIX rule did better in 2026. `reports/portfolio/overlay_report.md`. About $6 spent. |
| **HPC (official Llama run, Qwen reproduction)** | Ready on our side. `hpc/README.md`, `hpc/overlay_vllm.sbatch`, bundle `hpc/agentic_hpc_bundle.zip` (rebuild with `uv run python scripts/make_hpc_bundle.py` after any change). The freeze check now works on Linux. **Waiting on you:** the GPU check output (README step 1), Meta's approval for Llama on Hugging Face, and the one-time setup. |
| **FX / commodities diagnostic** | Done. Gold yes; trend-following probably (needs roll-adjusted futures); long dollar as a hedge only; commodities and FX carry no. `reports/portfolio/diversifiers_report.md`. |
| **EM data layer** | BIS daily policy rates and exchange rates for Brazil, Mexico, Chile, Colombia, India, Thailand and the US are in `data/parquet/em_macro/` (`scripts/ingest_em_macro.py`). EM bond, currency and country ETFs from 2016 are in `data/parquet/etf_bars/`. **No EM currency return computed yet**, so the design is still blind. |
| **EM FX book** | DRAFT pre-registration `docs/em_prereg.md`, built like the bond book: A1 held basket, A2 50/50 with cash, B weekly risk-on/off rules, C LLM later. **Needs your review before any code or returns.** |
| **Bond book H** | Still waiting for the Bloomberg files (`data/manual/bloomberg/` doesn't exist yet). |

## Morning agenda: "optimize FX and other currencies"

1. **Review `docs/em_prereg.md`.** The choices to confirm:
   - B times the whole basket (as in the bond book), or B also ranks the currencies (carry, value, momentum)?
   - Carry from BIS policy rates (approximate for the offshore-traded currencies BRL, CLP, COP, INR), or from official forward or NDF data where an API has it (see below)?
   - Costs: 10 bp, stressed at 25 bp.
   - Windows: fit 2001-2019, test 2020-2024, 2026 once.
   - "Optimize" must mean **choosing the design before seeing returns**. Any tuning on 2001-2019 has to be by a stated rule (median, percentile), never by maximizing a backtest.
2. **Wire in the official APIs** below. Priority: Banxico and BCB (expectation surveys, official exchange rates), then Chile, then Thailand.
3. **Freeze, then run A1, A2 and B** on 2001-2019 and 2020-2024. 2026 is scored once, after the test.
4. **Start the central-bank text archive** for the LLM version C: release times first, text second.
5. **"Other currencies":** decide whether to add more EM countries (each needs its rates, exchange rate and text source, plus the models' language coverage) or G10 (Canada through Valet, already in the macro dashboard).

## Data sources

Keys and passwords go in `.env` only, under the names below. Never paste them in chat or commit
them.

| Country | Source | Access | What to pull | Status |
|---|---|---|---|---|
| All 6 + US | **BIS statistics API** `stats.bis.org/api/v1/data/` | open | policy rates (WS_CBPOL), daily exchange rates (WS_XRU) | **in use** |
| Mexico | **Banxico SIE API** `banxico.org.mx/SieAPIRest/service/v1/` | free token (`BANXICO_TOKEN`) | FIX exchange rate (series SF43718), target rate, TIIE, Cetes and Mbono yields, inflation, expectation surveys | to wire |
| Brazil | **BCB SGS** `api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados?formato=json` | open | Selic, PTAX exchange rate, CDI, IPCA | to wire (verify the codes) |
| Brazil | **BCB Olinda OData** `olinda.bcb.gov.br/olinda/servico/<SERVICE>/versao/<v>/odata/` | open | **Focus survey** of market expectations (Selic, inflation, exchange rate), dated by survey: a point-in-time expectations series | to wire (find the service name) |
| Chile | **BCCh BDE API** `si3.bcentral.cl/SieteRestWS/` (REST) or the `bcchapi` Python package | free account, then "Activate API usage", then API key token (`BCCH_API_KEY`) | dollar exchange rate, policy rate, BCP/BTP yields, inflation, expectation surveys | to wire. Note: `bcchapi` is a new dependency, so ask first, or call the REST service with httpx |
| Thailand | **BOT API portal** `portal.api.bot.or.th` | free account and app token (`BOT_API_TOKEN`) | weighted-average interbank THB/USD, policy rate, deposit rates | to verify on the official portal (the details found came from third parties) |
| Colombia | **BanRep** statistics portal (SUAMECA / new statistics site) | no documented API found | TRM exchange rate, policy rate, TES yields | check for its "system-to-system" service. The TRM is also on Colombia's open-data portal (datos.gov.co), to verify |
| India | **RBI DBIE** `data.rbi.org.in` | web and Excel only, no official API | repo rate, reference rate, G-sec yields | BIS covers the rates; script the downloads only if needed |
| Canada (G10) | **Bank of Canada Valet** `bankofcanada.ca/valet/` | open, no key | exchange rates, policy rate, bond yields | optional (G10, not EM) |
| Cross-country | **IMF SDMX** (IFS), **OECD**, **FRED**, **World Bank** | open (FRED key exists) | inflation, growth, reserves, current account | as needed |

Every new source follows the project rules:
- cache every call on disk (rule 3)
- read nothing from 2025 (rule 2)
- record a release date for every value, because a value is usable only after its release (rule 1)
- count missing data, never fill it (rule 6)

## Text sources for the LLM layer (version C)

| Bank | Main language | English available? | Where the LLM's edge is |
|---|---|---|---|
| Banco Central do Brasil (Copom) | Portuguese | statements and minutes yes | directors' speeches, press conferences, Focus commentary, finance ministry |
| Banxico | Spanish | statements and minutes yes | board speeches, inflation-report press conferences, SHCP (finance ministry) |
| Banco Central de Chile | Spanish | statements and IPoM summaries yes | board speeches, Senate presentations |
| Banco de la República (Colombia) | Spanish | partial | board communiqués, minutes, finance ministry |
| Reserve Bank of India | English (and Hindi) | mostly yes | small language edge. The value is in reading volume: MPC minutes, governor speeches |
| Bank of Thailand | Thai | statements yes | MPC press conferences and speeches in Thai, finance ministry |
| Many banks | mixed | **BIS central bankers' speeches** collection (bis.org/cbspeeches), dated | an easy first source for dated speeches across banks |

**Model language coverage:** Llama 3.1 officially covers Portuguese, Spanish, Hindi and Thai.
Qwen2.5 covers more. Log the original next to every translation. Only 2024 and 2026 can be scored
(the models' training cutoffs).

## Open decisions (also in yesterday's list)

1. **Bloomberg:** HY, IG and MOVE for book H, plus the EMBI (total return and spread) and local
   10-year yields for the six countries, if possible.
2. **HPC:** run both models (recommended) or Llama only.
3. **The overlay's failure:** report it as the finding, design a stricter version (paper-traded
   from December 2026), and/or move the LLM's effort to the EM books (recommended: report it, and
   move to EM).
4. **Gold and trend-following sleeves:** pre-register them? Trend needs IBKR or Databento
   continuous futures.
5. **"Global data pipeline":** which project is it in? If APM, the user's OK is needed (the
   projects stay separate).
6. **Survivorship-free S&P list:** wait for WRDS, or keep the 95-name caveat.
7. **Event books E and O:** keep them or retire them.
8. **Housekeeping:** nothing from 2026-12-06/07 is committed; the old config test is still
   failing.

## Commands

```
uv run python scripts/ingest_em_macro.py                       # BIS EM rates and FX (cached)
uv run python scripts/run_overlay.py score --model llama --period y2024 --tag hpc   # after HPC
uv run python scripts/run_overlay.py agree --model llama --period y2024 --tags openrouter hpc
uv run python scripts/make_hpc_bundle.py                       # rebuild the HPC bundle
uv run --extra app streamlit run app/Home.py                   # dashboard
```
