"""Core equity book (F): dividend- and split-adjusted daily bars for the 95 names + SPY.

    uv run --env-file=../.env --env-file=.env python scripts/ingest_core_bars.py

Same Alpaca client and 2025 guard as the news arm's bars, but adjustment=all so close-to-close
returns are total returns. Writes dataset `core_bars` (does not touch news_bars). The sealed
year 2025 is never requested, and a returned 2025 bar stops the write.

--opens (llm_roles.text_features.outcome_prices, Nile 2026-12-07): the same request for the same
95 names + SPY, with the open kept, written to dataset `core_bars_open`, so the text_features
outcome's next-open entry and close exit come from bars adjusted the same way as core_bars.
core_bars itself is not rewritten.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path

import polars as pl

from tc.config import require_env
from tc.data.alpaca import AlpacaClient
from tc.data.cache import DiskCache
from tc.data.ingest import IngestLog
from tc.data.store import symbol_path, write_parquet
from tc.news.config import load_news_config
from tc.news.dates import bar_ranges

SCHEMA = {"symbol": pl.String, "date": pl.Date, "close": pl.Float64, "volume": pl.Float64}
DATASET = "core_bars"
OPEN_SCHEMA = {"symbol": pl.String, "date": pl.Date, "open": pl.Float64, "close": pl.Float64,
               "volume": pl.Float64}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/news_arm.yaml"))
    p.add_argument("--start", type=date.fromisoformat, default=date(2015, 11, 1))
    p.add_argument("--adjustment", choices=["all", "raw"], default="all")
    p.add_argument("--symbols", nargs="+", help="other symbols (e.g. ETFs); written to --dataset")
    p.add_argument("--dataset", default="etf_bars", help="dataset for --symbols")
    p.add_argument("--opens", action="store_true",
                   help="keep the open too; write dataset core_bars_open (adjustment=all only)")
    args = p.parse_args()
    news_cfg, cfg = load_news_config(args.config)
    env = require_env("ALPACA_API_KEY", "ALPACA_SECRET_KEY")
    root = cfg.paths.data_dir
    names = sorted(
        pl.read_parquet(root / "parquet" / "event_vol" / "moves.parquet")["symbol"]
        .unique()
        .to_list()
    )
    symbols = args.symbols or [*names, cfg.universe.benchmark]
    client = AlpacaClient.build(
        cfg.alpaca.model_copy(update={"timeframe": "1Day", "adjustment": args.adjustment}),
        DiskCache(cfg.paths.cache_dir),
        env["ALPACA_API_KEY"],
        env["ALPACA_SECRET_KEY"],
    )
    ranges = bar_ranges(args.start, cfg.date_range.end, cfg.holdout_year)
    dataset = DATASET if args.adjustment == "all" else "core_bars_raw"
    if args.symbols:
        dataset = args.dataset if args.adjustment == "all" else f"{args.dataset}_raw"
    if args.opens:
        if args.symbols or args.adjustment != "all":
            raise SystemExit("--opens is for the core names, adjustment=all")
        dataset = "core_bars_open"
    schema = OPEN_SCHEMA if args.opens else SCHEMA
    log = IngestLog()
    for i, symbol in enumerate(symbols, 1):
        bars = []
        for a, b in ranges:
            bars += client.bars_et(
                symbol, datetime(a.year, a.month, a.day), datetime(b.year, b.month, b.day, 23, 59)
            )
        frame = (
            pl.DataFrame(
                [
                    {
                        "symbol": symbol,
                        "date": x.start_et.date(),
                        **({"open": x.open} if args.opens else {}),
                        "close": x.close,
                        "volume": float(x.volume),
                    }
                    for x in bars
                ],
                schema=schema,
            )
            .unique("date")
            .sort("date")
        )
        if frame.filter(pl.col("date").dt.year() == cfg.holdout_year).height:
            raise RuntimeError(f"{symbol}: sealed-year bars returned; refusing to write")
        write_parquet(frame, symbol_path(root, dataset, symbol))
        log.add(
            dataset,
            symbol,
            "ok" if frame.height else "empty",
            frame.height,
            f"stocks/bars 1Day adjustment={args.adjustment}" + (" with open" if args.opens else ""),
        )
        if i % 10 == 0:
            print(f"[{i}/{len(symbols)}] {symbol}: {frame.height}", flush=True)
    frame = log.frame()
    write_parquet(
        frame, root / "parquet" / f"{dataset}_log" / f"{log.run_ts[:19].replace(':', '')}.parquet"
    )
    print(frame.group_by("status").agg(pl.len(), pl.col("n_rows").sum()))


if __name__ == "__main__":
    main()
