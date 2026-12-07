"""Ingest for the news arm: Alpaca news, Alpaca daily bars, EDGAR item 2.02 dates. No LLM.

    uv run --env-file ../.env --env-file .env python scripts/news_ingest.py [--only news]

Datasets (under data/parquet): news_stories/<YYYY-MM>.parquet, news_bars/<SYMBOL>.parquet,
news_earnings/<SYMBOL>.parquet; log in news_ingest_log. Every call is cached (rule 3).
Bars for the sealed holdout year are never requested (rule 2). News is not a return, so news
months are fetched back to back through the sealed year: Alpaca sorts by updated time, and a
gap in the windows could drop stories edited later. The panel never builds holdout rows.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import httpx
import polars as pl

from tc.config import Config, require_env
from tc.data.alpaca import AlpacaClient
from tc.data.alpaca_news import AlpacaNewsClient, stories_frame
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient, select_earnings_filings
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.ingest import IngestLog, resolve_cik
from tc.data.store import symbol_path, write_parquet
from tc.news.config import NewsArmConfig, load_news_config
from tc.news.dates import bar_ranges, month_windows

BAR_SCHEMA = {"symbol": pl.String, "date": pl.Date, "open": pl.Float64, "high": pl.Float64,
              "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64, "vwap": pl.Float64}


def ingest_news(news_cfg: NewsArmConfig, cfg: Config, client: AlpacaNewsClient,
                log: IngestLog) -> None:
    symbols = list(cfg.universe.symbols)
    windows = month_windows(news_cfg.news.fetch_start, cfg.date_range.end,
                            news_cfg.news.window_months)
    for i, (a, b) in enumerate(windows, 1):
        rows = client.window(symbols, a, b)
        frame = stories_frame(rows)
        write_parquet(frame, symbol_path(cfg.paths.data_dir, "news_stories", f"{a:%Y-%m}"))
        log.add("news_stories", f"{a:%Y-%m}", "ok" if rows else "empty", frame.height, "news")
        print(f"[news {i}/{len(windows)}] {a:%Y-%m}: {frame.height} stories "
              f"({client.fetcher.stats})", flush=True)


def ingest_alias_news(news_cfg: NewsArmConfig, cfg: Config, client: AlpacaNewsClient,
                      log: IngestLog) -> None:
    """Second pass for alias tickers (FB for META, ...); the panel maps them back."""
    aliases = sorted({a for alist in news_cfg.news.symbol_aliases.values() for a in alist})
    if not aliases:
        return
    windows = month_windows(news_cfg.news.fetch_start, cfg.date_range.end,
                            news_cfg.news.window_months)
    for i, (a, b) in enumerate(windows, 1):
        frame = stories_frame(client.window(aliases, a, b))
        write_parquet(frame, symbol_path(cfg.paths.data_dir, "news_stories",
                                         f"alias_{a:%Y-%m}"))
        log.add("news_stories_alias", f"{a:%Y-%m}", "ok" if frame.height else "empty",
                frame.height, "news")
        print(f"[alias {i}/{len(windows)}] {a:%Y-%m}: {frame.height}", flush=True)


def ingest_bars(news_cfg: NewsArmConfig, cfg: Config, client: AlpacaClient,
                log: IngestLog) -> None:
    symbols = [*cfg.universe.symbols, cfg.universe.benchmark]
    ranges = bar_ranges(news_cfg.bars.fetch_start, cfg.date_range.end, cfg.holdout_year)
    for i, symbol in enumerate(symbols, 1):
        bars = []
        for a, b in ranges:
            bars += client.bars_et(symbol, datetime(a.year, a.month, a.day),
                                   datetime(b.year, b.month, b.day, 23, 59))
        frame = pl.DataFrame(
            [{"symbol": symbol, "date": x.start_et.date(), "open": x.open, "high": x.high,
              "low": x.low, "close": x.close, "volume": x.volume, "vwap": x.vwap} for x in bars],
            schema=BAR_SCHEMA).unique("date").sort("date")
        if frame.filter(pl.col("date").dt.year() == cfg.holdout_year).height:
            raise RuntimeError(f"{symbol}: holdout-year bars returned; refusing to write")
        write_parquet(frame, symbol_path(cfg.paths.data_dir, "news_bars", symbol))
        log.add("news_bars", symbol, "ok" if frame.height else "empty", frame.height,
                "stocks/bars 1Day")
        print(f"[bars {i}/{len(symbols)}] {symbol}: {frame.height}", flush=True)


def ingest_earnings(news_cfg: NewsArmConfig, cfg: Config, edgar: EdgarClient,
                    log: IngestLog) -> None:
    ticker_map = edgar.ticker_map()
    schema = {"symbol": pl.String, "cik": pl.Int64, "accession": pl.String,
              "acceptance_et": pl.Datetime("us")}
    for i, symbol in enumerate(cfg.universe.symbols, 1):
        try:
            cik, _ = resolve_cik(symbol, ticker_map, news_cfg.news.cik_overrides.get(symbol))
        except LookupError as exc:
            log.add("news_earnings", symbol, "missing", 0, "company_tickers", str(exc))
            continue
        hits = select_earnings_filings(edgar.filings(cik), cfg.edgar.earnings_item,
                                       cfg.edgar.forms, news_cfg.bars.fetch_start,
                                       cfg.date_range.end)
        frame = pl.DataFrame([{"symbol": symbol, "cik": cik, "accession": f.accession,
                               "acceptance_et": f.acceptance_et} for f in hits], schema=schema)
        write_parquet(frame, symbol_path(cfg.paths.data_dir, "news_earnings", symbol))
        log.add("news_earnings", symbol, "ok" if hits else "empty", frame.height, "submissions")
        print(f"[earnings {i}/{len(cfg.universe.symbols)}] {symbol}: {frame.height}", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/news_arm.yaml"))
    p.add_argument("--only", nargs="*", choices=["news", "alias", "bars", "earnings"],
                   default=["earnings", "bars", "news", "alias"])
    args = p.parse_args()
    news_cfg, cfg = load_news_config(args.config)
    env = require_env("EDGAR_USER_AGENT", "ALPACA_API_KEY", "ALPACA_SECRET_KEY")
    cache = DiskCache(cfg.paths.cache_dir)
    log = IngestLog()
    try:
        if "earnings" in args.only:
            with httpx.Client(timeout=cfg.edgar.timeout_s, follow_redirects=True, headers={
                    "User-Agent": env["EDGAR_USER_AGENT"],
                    "Accept-Encoding": "gzip, deflate"}) as http:
                fetcher = Fetcher(source="edgar", version=cfg.edgar.api_version, cache=cache,
                                  client=http, limiter=RateLimiter(cfg.edgar.max_rps),
                                  max_retries=cfg.edgar.max_retries, refresh=False)
                ingest_earnings(news_cfg, cfg, EdgarClient(fetcher), log)
        if "bars" in args.only:
            bars_cfg = cfg.alpaca.model_copy(update={"timeframe": news_cfg.bars.timeframe,
                                                     "adjustment": news_cfg.bars.adjustment})
            ingest_bars(news_cfg, cfg, AlpacaClient.build(
                bars_cfg, cache, env["ALPACA_API_KEY"], env["ALPACA_SECRET_KEY"]), log)
        news_client = AlpacaNewsClient.build(
            news_cfg.news, cache, env["ALPACA_API_KEY"], env["ALPACA_SECRET_KEY"])
        if "news" in args.only:
            ingest_news(news_cfg, cfg, news_client, log)
        if "alias" in args.only:
            ingest_alias_news(news_cfg, cfg, news_client, log)
    finally:
        frame = log.frame()
        name = log.run_ts[:19].replace(":", "")
        write_parquet(frame, cfg.paths.data_dir / "parquet" / "news_ingest_log" /
                      f"{name}.parquet")
        print(frame.group_by("dataset", "status").agg(pl.len(), pl.col("n_rows").sum())
              .sort("dataset", "status"))


if __name__ == "__main__":
    main()
