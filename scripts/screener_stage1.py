"""Screener Stage 1: the deterministic quant pre-filter over every session, plus data checks.

    uv run python scripts/screener_stage1.py

Writes data/parquet/screener_stage1/stage1.parquet (one row per symbol and decision session,
every indicator and criterion) and reports/screener/stage1_checks.md. No LLM call and no
return is read here: the report counts coverage and pass rates only (CLAUDE.md stop point:
report the data checks and wait).
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tc.data.store import read_dataset, write_parquet
from tc.news.panel import assert_no_holdout, trading_calendar
from tc.screener.config import load_screener
from tc.screener.fundamentals import (
    attach_days_to_earnings,
    attach_growth,
    attach_market_cap,
    growth_table,
    stage1_fund_checks,
)
from tc.screener.quant import indicators, stage1_price_checks

CONFIG = Path("config/screener.yaml")
CRITERIA = ["c_trend", "c_liquidity", "c_atr_band", "c_vcp", "c_rs", "c_range", "c_updown",
            "c_pocket_pivot", "c_eps", "c_rev", "c_market_cap", "c_earnings_buffer"]
MAX_MAP_GAP_DAYS = 7  # an expected earnings time mapped across the sealed year is dropped


def sector_rank(df: pl.DataFrame) -> pl.DataFrame:
    med = (df.filter(pl.col("rs_score").is_not_null())
           .group_by("date", "sector").agg(sec_rs=pl.col("rs_score").median())
           .with_columns(sector_rs_rank=pl.col("sec_rs").rank("ordinal", descending=True)
                         .over("date").cast(pl.Int64)))
    return df.join(med.select("date", "sector", "sector_rs_rank"), on=["date", "sector"],
                   how="left")


def build() -> tuple[pl.DataFrame, dict]:
    sc = load_screener(CONFIG)
    from tc.news.config import load_news_config
    ncfg, cfg = load_news_config(sc.news_config)
    s, root = sc.stage1, cfg.paths.data_dir
    bench = cfg.universe.benchmark
    bars = read_dataset(root, "news_bars")
    names = [x for x in cfg.universe.symbols if x not in ncfg.panel.drop_symbols]
    bars = bars.filter(pl.col("symbol").is_in([*names, bench]))
    cal = trading_calendar(bars.filter(pl.col("symbol") == bench), ncfg.panel)
    df = stage1_price_checks(indicators(bars, cal, bench, s), s)
    sector = sc.sector_of()
    df = sector_rank(df.with_columns(sector=pl.col("symbol").replace_strict(sector)))
    facts = pl.concat([read_dataset(root, "xbrl_facts"), read_dataset(root, "screener_xbrl")])
    gt = growth_table(facts.filter(pl.col("symbol").is_in(names)), cfg.financials, s.eps_tags)
    df = attach_growth(df, gt, s)
    df = attach_market_cap(df, read_dataset(root, "screener_shares"))
    df = attach_days_to_earnings(df, read_dataset(root, "news_earnings_hist"), cal, s,
                                 MAX_MAP_GAP_DAYS)
    df = stage1_fund_checks(df, s)
    df = df.with_columns(stage1_pass=pl.all_horizontal(
        [pl.col(c).fill_null(False) for c in CRITERIA])).sort("date", "symbol")
    assert_no_holdout(df, cfg.holdout_year)
    meta = {"names": len(names), "growth_rows": gt.height, "ncfg": ncfg, "cfg": cfg}
    return df, meta


def period(year: pl.Expr) -> pl.Expr:
    return (pl.when(year <= 2019).then(pl.lit("2016-19 calibration"))
            .when(year <= 2024).then(pl.lit("2020-24"))
            .otherwise(pl.lit("2026")))


def md(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in df.iter_rows():
        out.append("| " + " | ".join(
            "" if v is None else f"{v:,.3f}" if isinstance(v, float) else str(v) for v in r)
            + " |")
    return "\n".join(out)


def report(df: pl.DataFrame, meta: dict) -> list[str]:
    d = df.with_columns(period=period(pl.col("date").dt.year()))
    by = ["period"]
    cov = d.group_by(by).agg(
        sessions=pl.col("date").n_unique(), symbol_days=pl.len(),
        **{c.removeprefix("c_"): pl.col(c).is_not_null().mean() for c in CRITERIA}).sort(by)
    rate = d.group_by(by).agg(
        **{c.removeprefix("c_"): pl.col(c).fill_null(False).mean() for c in CRITERIA},
        all_pass=pl.col("stage1_pass").mean()).sort(by)
    passed = d.filter(pl.col("stage1_pass"))
    summ = d.group_by(by).agg(
        pass_rows=pl.col("stage1_pass").sum(),
        sessions_with_pass=pl.col("date").filter(pl.col("stage1_pass")).n_unique(),
        names_ever=pl.col("symbol").filter(pl.col("stage1_pass")).n_unique()).sort(by)
    # Funnel: criteria in spec order, cumulative
    funnel = []
    for p_name, g in d.group_by("period", maintain_order=True):
        alive = g
        row = {"period": p_name[0], "start": g.height}
        for c in CRITERIA:
            alive = alive.filter(pl.col(c).fill_null(False))
            row[c.removeprefix("c_")] = alive.height
        funnel.append(row)
    funnel_df = pl.DataFrame(funnel).sort("period")
    first_full = (d.filter(pl.col("date").dt.year() == 2026)
                  .filter(pl.all_horizontal([pl.col(c).is_not_null() for c in CRITERIA]))
                  ["date"].min())
    top = (passed.group_by("period", "symbol").len().sort("period", "len", descending=[False, True])
           .group_by("period", maintain_order=True).head(8))
    # Starts: first pass day after a non-pass day (distinct setups, what Stage 2 would see)
    starts = (d.sort("symbol", "date").with_columns(
        prev=pl.col("stage1_pass").shift(1).over("symbol").fill_null(False))
        .filter(pl.col("stage1_pass") & ~pl.col("prev")).group_by("period").len().sort("period"))
    stale = d.group_by(by).agg(stale_fundamentals=pl.col("fund_stale").mean()).sort(by)
    return [
        "# Screener Stage 1: data checks", "",
        f"{meta['names']} names (news-arm universe, XOM and APA dropped), decision sessions "
        "from the news bars. Indicators use bars through the previous close; fundamentals use "
        "filings dated before the decision day; windows never span the sealed 2025. "
        "No returns are read in this report.", "",
        "Institutional ownership (spec criterion 2b) has no point-in-time source in the "
        "project and is **not applied**.", "",
        "## Coverage: share of symbol-days where each criterion could be computed", "",
        md(cov), "",
        "## Pass rate per criterion (missing counts as fail)", "", md(rate), "",
        "## Funnel (criteria applied in spec order)", "", md(funnel_df), "",
        "## Stage 1 passes", "", md(summ), "",
        "New setups (first pass day after a non-pass day), i.e. Stage 2 calls if each new "
        "setup is evaluated once:", "", md(starts), "",
        f"First 2026 session with every criterion computable for any name: {first_full}.", "",
        "Most frequent passing names:", "", md(top), "",
        "Fundamentals older than the age limit (set to missing):", "", md(stale), "",
        f"Growth table rows (symbol x filing date): {meta['growth_rows']:,}.", "",
    ]


def main() -> None:
    df, meta = build()
    cfg = meta["cfg"]
    write_parquet(df, cfg.paths.data_dir / "parquet" / "screener_stage1" / "stage1.parquet")
    out = cfg.paths.reports_dir / "screener"
    out.mkdir(parents=True, exist_ok=True)
    lines = report(df, meta)
    (out / "stage1_checks.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
