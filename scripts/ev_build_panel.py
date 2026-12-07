"""Event-vol Phase 1: build the event panel and its data-quality report.

    uv run --env-file .env python scripts/ev_build_panel.py [--symbols AAPL MSFT]

Writes data/parquet/event_vol/events.parquet and reports/event_vol/data_quality.md.
Every external call is cached (rule 3); nothing in 2025 is requested (rule 2).
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path

import polars as pl

from tc.checks.data_checks import md_table
from tc.config import require_env
from tc.data.alpaca_options import AlpacaOptionsClient
from tc.data.cache import DiskCache
from tc.data.fred import FredClient
from tc.data.store import write_parquet
from tc.eventvol.config import load_event_vol
from tc.eventvol.panel import MarketData, SymbolInputs, assert_point_in_time, build_symbol
from tc.eventvol.sessions import Sessions

HIST_START = date(2016, 1, 1)


def year_ranges(a: date, z: date, holdout: int) -> list[tuple[date, date]]:
    out = [(a, min(z, date(holdout - 1, 12, 31)))]
    if z >= date(holdout + 1, 1, 1):
        out.append((max(a, date(holdout + 1, 1, 1)), z))
    return [(x, y) for x, y in out if x <= y]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=Path("config/event_vol.yaml"))
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    ev, cfg = load_event_vol(args.config)
    env = require_env("EDGAR_USER_AGENT", "ALPACA_API_KEY", "ALPACA_SECRET_KEY", "FRED_API_KEY")
    cache = DiskCache(Path(cfg.paths.cache_dir))
    api = AlpacaOptionsClient.build(ev.alpaca, cache, env["ALPACA_API_KEY"],
                                    env["ALPACA_SECRET_KEY"], cfg.holdout_year)
    fred = FredClient.build(ev.fred, cache, env["FRED_API_KEY"])
    hy = cfg.holdout_year
    today = date.today()
    last_day = min(today, date(ev.sample.end.year, 12, 31))
    s = Sessions(ev.nyse_holidays, date(2015, 6, 1), date(2027, 3, 31))

    # Calendar check: listed holidays vs SPY daily bars wherever bars exist.
    spy_days = set()
    for a, z in year_ranges(HIST_START, last_day, hy):
        a = max(a, date(2024, 1, 1))
        if a <= z:
            spy_days |= {x.start_et.date() for x in api.stock_bars(
                ev.sample.market_underlying, datetime.combine(a, datetime.min.time()),
                datetime.combine(z, datetime.min.time()), "1Day", "split")}
    lo = date(2024, 1, 1)
    cal_days = {d for d in s.days if lo <= d <= max(spy_days)} - {
        d for d in s.days if d.year == hy}
    cal_mismatch = sorted(cal_days ^ {d for d in spy_days if d >= lo})

    def fred_series(sid: str) -> list[tuple[date, float]]:
        out = []
        for a, z in year_ranges(ev.fred.start, last_day, hy):
            out += fred.series(sid, a, z)
        return sorted(out)

    mkt = MarketData(fred_series(ev.fred.vix), fred_series(ev.fred.rate_1m),
                     fred_series(ev.fred.rate_3m))
    symbols = args.symbols or list(cfg.universe.symbols)
    ex: dict[str, list[date]] = {}
    for a, z in year_ranges(ev.sample.start, last_day, hy):
        for i in range(0, len(symbols), 50):
            for k, v in api.ex_dividend_dates(symbols[i:i + 50], a, z).items():
                ex.setdefault(k, []).extend(v)

    rows: list[dict] = []
    data_dir = Path(cfg.paths.data_dir)
    for sym in symbols:
        rel_path = data_dir / "parquet" / "news_earnings_hist" / f"{sym}.parquet"
        if not rel_path.exists():
            rows.append({"symbol": sym, "sector": ev.sector_of(sym),
                         "exclude_reason": "no_edgar_releases"})
            continue
        releases = pl.read_parquet(rel_path)["acceptance_et"].to_list()
        daily = []
        for a, z in year_ranges(HIST_START, last_day, hy):
            daily += api.stock_bars(sym, datetime.combine(a, datetime.min.time()),
                                    datetime.combine(z, datetime.min.time()), "1Day", "split")
        sh_path = data_dir / "parquet" / "screener_shares" / f"{sym}.parquet"
        shares = (sorted(pl.read_parquet(sh_path).select("filed", "shares").iter_rows())
                  if sh_path.exists() else [])
        inp = SymbolInputs(sym, ev.sector_of(sym), releases, daily, shares, sorted(ex.get(sym, [])))
        try:
            rows += build_symbol(inp, ev, s, mkt, api, hy)
        except Exception as exc:  # recorded and counted, never silently dropped (rule 6)
            print(f"{sym}: FAILED {type(exc).__name__}: {exc}")
            rows.append({"symbol": sym, "sector": ev.sector_of(sym),
                         "exclude_reason": f"symbol_error:{type(exc).__name__}"})
    n_checked = assert_point_in_time(rows)
    chain = pl.DataFrame([c for r in rows for c in r.pop("_chain", [])], infer_schema_length=None)
    write_parquet(chain, data_dir / "parquet" / "event_vol" / f"chain{args.tag}.parquet")
    df = pl.DataFrame(rows, infer_schema_length=None)
    out = data_dir / "parquet" / "event_vol" / f"events{args.tag}.parquet"
    write_parquet(df, out)
    report = Path(cfg.paths.reports_dir) / "event_vol" / f"data_quality{args.tag}.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(quality_report(df, cal_mismatch, n_checked, api.fetcher.stats,
                                     api.dropped_adjusted),
                      encoding="utf-8")
    print(f"wrote {out} ({df.height} rows) and {report}")


def quality_report(df: pl.DataFrame, cal_mismatch: list[date], n_checked: int, stats,
                   dropped_adjusted: int) -> str:
    ok = df.filter(pl.col("exclude_reason").is_null())
    q = (df.filter(pl.col("entry_date").is_not_null())
         .with_columns(quarter=pl.col("entry_date").dt.year().cast(pl.Utf8) + "Q"
                       + pl.col("entry_date").dt.quarter().cast(pl.Utf8))
         .group_by("quarter").agg(events=pl.len(),
                                  usable=pl.col("exclude_reason").is_null().sum())
         .sort("quarter"))
    reasons = (df.group_by(pl.col("exclude_reason").fill_null("(usable)"))
               .len().sort("len", descending=True))
    timing = df.group_by("timing_flag").len().sort("len", descending=True)
    sector = (df.group_by("sector").agg(events=pl.len(),
                                        usable=pl.col("exclude_reason").is_null().sum(),
                                        names_usable=pl.col("symbol").filter(
                                            pl.col("exclude_reason").is_null()).n_unique())
              .sort("sector"))
    parts = [
        "# Event-vol panel: data quality", "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M}. Rows {df.height}, usable {ok.height}. "
        f"Look-ahead guard checked {n_checked} feature timestamps, none after entry. "
        f"API calls: {stats.network} network, {stats.cache_hits} cache hits. "
        f"Adjusted (non-OCC) contracts dropped: {dropped_adjusted}.", "",
        "## Coverage by entry quarter", "", md_table(q), "",
        "## Exclusions", "", md_table(reasons), "",
        "## Timing label (EDGAR vs gap check)", "", md_table(timing), "",
        "## By sector", "", md_table(sector), "",
        f"## Calendar check\n\nListed holidays vs SPY bars (2024 and 2026): "
        f"{len(cal_mismatch)} mismatched days {cal_mismatch[:10]}", "",
    ]
    if ok.height:
        agree = ok.filter(pl.col("implied_move_event").is_not_null())
        stats_tbl = pl.DataFrame({
            "metric": ["implied_move (median)", "straddle move (median)", "event move (median)",
                       "corr(event, straddle)", "event/straddle (median)",
                       "event var clipped", "method=realized", "method=two_expiry",
                       "rr25 available", "T3 IV available", "ex-div inside window",
                       "ATM > 5% from spot", "realized_close (median)",
                       "share realized_close > implied", "share realized_open15 > implied"],
            "value": [
                ok["implied_move"].median(), ok["implied_move_straddle"].median(),
                agree["implied_move_event"].median(),
                agree.select(pl.corr("implied_move_event", "implied_move_straddle")).item()
                if agree.height > 2 else None,
                (agree["implied_move_event"] / agree["implied_move_straddle"]).median()
                if agree.height else None,
                float(ok["event_var_clipped"].fill_null(False).sum()),
                float((ok["event_method"] == "realized").sum()),
                float((ok["event_method"] == "two_expiry").sum()),
                float(ok["rr25"].is_not_null().sum()), float(ok["iv_t3"].is_not_null().sum()),
                float(ok["ex_div_in_window"].sum()), float(ok["deep_itm_flag"].sum()),
                ok["realized_close"].median(), ok["exceed_close"].cast(pl.Float64).mean(),
                ok["exceed_open15"].cast(pl.Float64).mean(),
            ]})
        parts += ["## Implied vs realized (usable events)", "", md_table(stats_tbl), ""]
        exits = (ok.group_by("exit_method_close").agg(
            events=pl.len(),
            both_legs=(pl.col("call_exit_close").is_not_null()
                       & pl.col("put_exit_close").is_not_null()).sum(),
            open15_both_legs=(pl.col("call_exit_open15").is_not_null()
                              & pl.col("put_exit_open15").is_not_null()).sum(),
            stale_min_median=pl.col("exit_stale_min_close").median()))
        parts += ["## Option exit prices", "", md_table(exits), ""]
    return "\n".join(parts)


if __name__ == "__main__":
    main()
