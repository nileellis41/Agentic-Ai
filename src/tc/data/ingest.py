"""Phase 1 ingestion: FMP + EDGAR -> parquet, one file per (dataset, symbol).

Idempotent and resumable: every response is disk-cached, every parquet write is an atomic
overwrite. Every missing or restricted item is written to the ingest log (CLAUDE.md rule 6).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from tc.config import Config
from tc.data.edgar import EdgarClient, select_earnings_filings
from tc.data.fmp import FmpClient, FmpResult, FmpStatus, PriceKind
from tc.data.store import symbol_path, write_parquet
from tc.data.xbrl import FACT_SCHEMA

INGEST_LOG = "ingest_log"


@dataclass
class IngestLog:
    run_ts: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    rows: list[dict[str, Any]] = field(default_factory=list)

    def add(
        self, dataset: str, symbol: str, status: str, n_rows: int, endpoint: str, detail: str = ""
    ) -> None:
        self.rows.append(
            {
                "run_ts": self.run_ts,
                "dataset": dataset,
                "symbol": symbol,
                "status": status,
                "n_rows": n_rows,
                "endpoint": endpoint,
                "detail": detail,
            }
        )

    def add_fmp(self, dataset: str, symbol: str, res: FmpResult, detail: str = "") -> None:
        self.add(dataset, symbol, res.status.value, len(res.records), res.endpoint, detail)

    def frame(self) -> pl.DataFrame:
        schema = {
            "run_ts": pl.String, "dataset": pl.String, "symbol": pl.String, "status": pl.String,
            "n_rows": pl.Int64, "endpoint": pl.String, "detail": pl.String,
        }
        return pl.DataFrame(self.rows, schema=schema)


# ---- record -> frame ------------------------------------------------------------------------

EARNINGS_SCHEMA = {
    "symbol": pl.String,
    "date": pl.Date,
    "time": pl.String,
    "eps_actual": pl.Float64,
    "eps_estimated": pl.Float64,
    "revenue_actual": pl.Float64,
    "revenue_estimated": pl.Float64,
    "period_ending": pl.Date,
    "fiscal_period": pl.String,
    "fiscal_year": pl.Int64,
    "last_updated": pl.Date,
}
_EARNINGS_FIELDS = {
    "date": "date", "time": "time", "epsActual": "eps_actual", "epsEstimated": "eps_estimated",
    "revenueActual": "revenue_actual", "revenueEstimated": "revenue_estimated",
    "periodEnding": "period_ending", "fiscalPeriod": "fiscal_period",
    "fiscalYear": "fiscal_year", "lastUpdated": "last_updated",
}

PRICE_SCHEMA = {
    "symbol": pl.String, "date": pl.Date, "open": pl.Float64, "high": pl.Float64,
    "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64,
}
# The non-split-adjusted endpoint names its raw fields adjOpen/adjClose (verified by probe:
# AAPL 2019-02-01 adjClose=166.52, the pre-2020-split price).
_PRICE_FIELDS: dict[str, dict[str, str]] = {
    "split_adjusted": {"open": "open", "high": "high", "low": "low", "close": "close"},
    "unadjusted": {"open": "adjOpen", "high": "adjHigh", "low": "adjLow", "close": "adjClose"},
}


def _parse_date(v: Any) -> date | None:
    return None if v is None else date.fromisoformat(str(v)[:10])


def earnings_frame(symbol: str, records: list[dict[str, Any]]) -> pl.DataFrame:
    rows = []
    for r in records:
        row: dict[str, Any] = {"symbol": symbol}
        for src, dst in _EARNINGS_FIELDS.items():
            if src not in r:
                raise KeyError(f"earnings record for {symbol} lacks field {src!r}")
            v = r[src]
            row[dst] = _parse_date(v) if EARNINGS_SCHEMA[dst] == pl.Date else v
        rows.append(row)
    return pl.DataFrame(rows, schema=EARNINGS_SCHEMA).sort("date")


def prices_frame(symbol: str, records: list[dict[str, Any]], kind: PriceKind) -> pl.DataFrame:
    fields = _PRICE_FIELDS[kind]
    rows = [
        {
            "symbol": symbol,
            "date": _parse_date(r["date"]),
            **{dst: r.get(src) for dst, src in fields.items()},
            "volume": r.get("volume"),
        }
        for r in records
    ]
    return pl.DataFrame(rows, schema=PRICE_SCHEMA).sort("date")


def raw_frame(symbol: str, endpoint: str, records: list[dict[str, Any]]) -> pl.DataFrame:
    """For endpoints whose response shape is not yet verified: keep each record as JSON."""
    return pl.DataFrame(
        {
            "symbol": [symbol] * len(records),
            "endpoint": [endpoint] * len(records),
            "raw_json": [json.dumps(r, sort_keys=True) for r in records],
        },
        schema={"symbol": pl.String, "endpoint": pl.String, "raw_json": pl.String},
    )


# ---- per-dataset steps -----------------------------------------------------------------------


def _save(data_dir: Path, dataset: str, symbol: str, df: pl.DataFrame) -> None:
    write_parquet(df, symbol_path(data_dir, dataset, symbol))


def ingest_earnings(cfg: Config, fmp: FmpClient, symbol: str, log: IngestLog) -> None:
    res = fmp.earnings(symbol)
    log.add_fmp("fmp_earnings", symbol, res)
    if res.status is FmpStatus.OK:
        _save(cfg.paths.data_dir, "fmp_earnings", symbol, earnings_frame(symbol, res.records))


def ingest_prices(cfg: Config, fmp: FmpClient, symbol: str, log: IngestLog) -> None:
    for kind, dataset in (("split_adjusted", "prices"), ("unadjusted", "prices_unadjusted")):
        res = fmp.prices(symbol, kind, cfg.lookback_start, cfg.date_range.end)
        log.add_fmp(dataset, symbol, res)
        if res.status is FmpStatus.OK:
            _save(cfg.paths.data_dir, dataset, symbol, prices_frame(symbol, res.records, kind))


def ingest_splits(cfg: Config, fmp: FmpClient, symbol: str, log: IngestLog) -> None:
    res = fmp.splits(symbol)
    log.add_fmp("splits", symbol, res)
    df = pl.DataFrame(
        [
            {"symbol": symbol, "date": _parse_date(r["date"]), "numerator": r["numerator"],
             "denominator": r["denominator"], "split_type": r.get("splitType")}
            for r in res.records
        ],
        schema={"symbol": pl.String, "date": pl.Date, "numerator": pl.Float64,
                "denominator": pl.Float64, "split_type": pl.String},
    )
    _save(cfg.paths.data_dir, "splits", symbol, df)


def ingest_profile(cfg: Config, fmp: FmpClient, symbol: str, log: IngestLog) -> int | None:
    """Store static profile fields; return FMP's CIK if present.

    Current market cap and price are deliberately not stored: they are not point-in-time.
    """
    res = fmp.profile(symbol)
    log.add_fmp("profile", symbol, res)
    if res.status is not FmpStatus.OK:
        return None
    r = res.records[0]
    cik = int(r["cik"]) if r.get("cik") else None
    df = pl.DataFrame(
        [{"symbol": symbol, "company_name": r.get("companyName"), "cik_fmp": cik,
          "exchange": r.get("exchange"), "sector": r.get("sector"),
          "industry": r.get("industry"), "ipo_date": _parse_date(r.get("ipoDate"))}],
        schema={"symbol": pl.String, "company_name": pl.String, "cik_fmp": pl.Int64,
                "exchange": pl.String, "sector": pl.String, "industry": pl.String,
                "ipo_date": pl.Date},
    )
    _save(cfg.paths.data_dir, "profile", symbol, df)
    return cik


def ingest_transcripts(cfg: Config, fmp: FmpClient, symbol: str, log: IngestLog) -> None:
    res = fmp.transcript_dates(symbol)
    detail = ""
    if res.status is FmpStatus.OK:
        _save(cfg.paths.data_dir, "transcript_dates", symbol,
              raw_frame(symbol, res.endpoint, res.records))
        detail = "dates only; transcript bodies not ingested until the response shape is verified"
    log.add_fmp("transcripts", symbol, res, detail)


def ingest_news(cfg: Config, fmp: FmpClient, symbol: str, log: IngestLog) -> None:
    """Per-year windows over the full range; stops at the first plan restriction."""
    frames = []
    for year in range(cfg.lookback_start.year, cfg.date_range.end.year + 1):
        res = fmp.news(symbol, date(year, 1, 1), date(year, 12, 31))
        if res.status is FmpStatus.RESTRICTED:
            log.add_fmp("news", symbol, res, "restricted; remaining years skipped")
            return
        frames.append(raw_frame(symbol, res.endpoint, res.records))
    df = pl.concat(frames)
    log.add("news", symbol, "ok" if df.height else "empty", df.height, "news/stock")
    _save(cfg.paths.data_dir, "news", symbol, df)


EDGAR_SCHEMA = {
    "symbol": pl.String, "cik": pl.Int64, "accession": pl.String, "form": pl.String,
    "filing_date": pl.Date, "acceptance_et": pl.Datetime("us"), "items": pl.String,
    "primary_document": pl.String, "exhibit_status": pl.String, "exhibit_type": pl.String,
    "exhibit_url": pl.String, "text": pl.String, "text_chars": pl.Int64,
}


def ingest_edgar(cfg: Config, edgar: EdgarClient, symbol: str, cik: int, log: IngestLog) -> None:
    filings = select_earnings_filings(
        edgar.filings(cik), cfg.edgar.earnings_item, cfg.edgar.forms,
        cfg.lookback_start, cfg.date_range.end,
    )
    rows = []
    for f in filings:
        row: dict[str, Any] = {
            "symbol": symbol, "cik": cik, "accession": f.accession, "form": f.form,
            "filing_date": f.filing_date, "acceptance_et": f.acceptance_et,
            "items": ",".join(f.items), "primary_document": f.primary_document,
            "exhibit_status": None, "exhibit_type": None, "exhibit_url": None,
            "text": None, "text_chars": None,
        }
        status, doc, text = edgar.press_release(f, cfg.edgar.press_release_types)
        row["exhibit_status"] = status
        if doc is not None:
            row.update(exhibit_type=doc.doc_type, exhibit_url=doc.url)
        if text is not None:
            row.update(text=text, text_chars=len(text))
        rows.append(row)
    df = pl.DataFrame(rows, schema=EDGAR_SCHEMA)
    n_ok = df.filter(pl.col("exhibit_status") == "ok").height
    log.add("edgar_8k", symbol, "ok" if rows else "empty", len(rows), "submissions+index",
            f"{n_ok}/{len(rows)} with press release text")
    _save(cfg.paths.data_dir, "edgar_8k", symbol, df)


def ingest_shares(cfg: Config, edgar: EdgarClient, symbol: str, cik: int, log: IngestLog) -> None:
    """Share counts for the backtest's cost tiers. FMP historical market cap is 402 on this plan."""
    rows = edgar.shares_outstanding(cik)
    if not rows:
        log.add("shares_outstanding", symbol, "missing", 0, "companyconcept")
        return
    log.add("shares_outstanding", symbol, "ok", len(rows), "companyconcept")
    df = pl.DataFrame(
        [{"symbol": symbol, **r} for r in rows],
        schema={"symbol": pl.String, "filed": pl.Date, "end": pl.Date, "shares": pl.Float64},
    )
    _save(cfg.paths.data_dir, "shares_outstanding", symbol, df.sort("filed", "end"))


XBRL_FACTS = "xbrl_facts"
COMPANY_SIC = "company_sic"


def ingest_financials(
    cfg: Config, edgar: EdgarClient, symbol: str, cik: int, log: IngestLog
) -> None:
    """Every configured XBRL tag, as filed, plus the SIC code that picks the bank model.

    A tag the company never used is 404 and counted as missing for that tag; the feature step
    decides whether another tag covers the period.
    """
    sic, sic_desc = edgar.sic(cik)
    log.add(COMPANY_SIC, symbol, "ok" if sic is not None else "missing", int(sic is not None),
            "submissions", sic_desc or "")
    _save(cfg.paths.data_dir, COMPANY_SIC, symbol, pl.DataFrame(
        [{"symbol": symbol, "cik": cik, "sic": sic, "sic_description": sic_desc}],
        schema={"symbol": pl.String, "cik": pl.Int64, "sic": pl.Int64,
                "sic_description": pl.String},
    ))
    rows: list[dict[str, Any]] = []
    for tag in cfg.financials.tags.all_tags():
        facts = edgar.concept_facts(cik, tag, symbol)
        log.add(XBRL_FACTS, symbol, "missing" if facts is None else "ok",
                len(facts or []), "companyconcept", tag)
        rows.extend(facts or [])
    df = pl.DataFrame(rows, schema=FACT_SCHEMA)
    _save(cfg.paths.data_dir, XBRL_FACTS, symbol, df.sort("tag", "end", "filed"))


def resolve_cik(symbol: str, ticker_map: dict[str, int], fmp_cik: int | None) -> tuple[int, str]:
    """EDGAR company_tickers.json first, then FMP profile; raise if neither has it."""
    if symbol.upper() in ticker_map:
        return ticker_map[symbol.upper()], "edgar_company_tickers"
    if fmp_cik is not None:
        return fmp_cik, "fmp_profile"
    raise LookupError(f"no CIK for {symbol}")


# ---- top level -------------------------------------------------------------------------------


def ingest_symbol(
    cfg: Config, fmp: FmpClient, edgar: EdgarClient, ticker_map: dict[str, int],
    symbol: str, log: IngestLog,
) -> None:
    ingest_earnings(cfg, fmp, symbol, log)
    ingest_prices(cfg, fmp, symbol, log)
    ingest_splits(cfg, fmp, symbol, log)
    fmp_cik = ingest_profile(cfg, fmp, symbol, log)
    ingest_transcripts(cfg, fmp, symbol, log)
    ingest_news(cfg, fmp, symbol, log)
    try:
        cik, source = resolve_cik(symbol, ticker_map, fmp_cik)
    except LookupError as exc:
        log.add("cik", symbol, "missing", 0, "company_tickers+profile", str(exc))
        return
    log.add("cik", symbol, "ok", 1, source, str(cik))
    ingest_edgar(cfg, edgar, symbol, cik, log)
    ingest_shares(cfg, edgar, symbol, cik, log)
    ingest_financials(cfg, edgar, symbol, cik, log)


def ingest_constituents(cfg: Config, fmp: FmpClient, log: IngestLog) -> None:
    res = fmp.historical_constituents()
    log.add_fmp("constituents", "*", res)
    if res.status is FmpStatus.OK:
        write_parquet(
            raw_frame("*", res.endpoint, res.records),
            cfg.paths.data_dir / "parquet" / "constituents" / "all.parquet",
        )


def run_ingest(
    cfg: Config, fmp: FmpClient, edgar: EdgarClient, symbols: list[str]
) -> pl.DataFrame:
    log = IngestLog()
    ingest_constituents(cfg, fmp, log)
    ingest_prices(cfg, fmp, cfg.universe.benchmark, log)
    ticker_map = edgar.ticker_map()
    for i, symbol in enumerate(symbols, 1):
        print(f"[{i}/{len(symbols)}] {symbol}", flush=True)
        ingest_symbol(cfg, fmp, edgar, ticker_map, symbol, log)
    frame = log.frame()
    run_name = log.run_ts[:19].replace(":", "")
    write_parquet(frame, cfg.paths.data_dir / "parquet" / INGEST_LOG / f"{run_name}.parquet")
    return frame
