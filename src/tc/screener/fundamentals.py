"""Stage 1 fundamentals and event hygiene, point-in-time.

Growth: for every date a periodic report was filed, the latest quarter known after that filing
(revenue anchors it) is compared with the same quarter a year earlier, on revenue and on EPS.
A decision on day d uses the last filing dated strictly before d (rule 1: a filing dated d may
land after 09:00). Restatements: the latest filing before the cutoff wins, as in
tc.features.financials, whose quarter and YoY helpers are reused unchanged. A fourth quarter
is the fiscal year minus nine months; for EPS that difference is an approximation (share
counts move within the year), noted in the data checks.

Market cap: the latest dei:EntityCommonStockSharesOutstanding filed before d times the
previous close. Bars are split-adjusted while share counts are as filed, so the product is
understated for a name that split after the count was filed (it only gates at $2B).

Days to earnings: the next expected item 2.02 session = same quarter last year + 52 weeks
(book v4's rule), counted in sessions from the decision day.
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from tc.config import FinancialsConfig
from tc.features.financials import growth, quarter_series, yoy_pair
from tc.screener.config import Stage1Settings

GROWTH_SCHEMA = {"symbol": pl.String, "filed": pl.Date, "fund_period_end": pl.Date,
                 "rev_yoy": pl.Float64, "eps_yoy": pl.Float64, "rev_tag": pl.String,
                 "eps_tag": pl.String}


def known_as_of(facts: pl.DataFrame, cutoff: date, forms: list[str]) -> pl.DataFrame:
    """Facts filed on or before `cutoff`, any unit, one per (tag, unit, start, end): latest."""
    return (facts.filter(pl.col("form").is_in(forms) & (pl.col("filed") <= cutoff))
            .sort("filed", "accn")
            .unique(subset=["tag", "unit", "start", "end"], keep="last", maintain_order=True))


def growth_at(known: pl.DataFrame, fin: FinancialsConfig, eps_tags: list[str]
              ) -> dict | None:
    """Latest revenue quarter and its YoY revenue and EPS growth (None where unavailable)."""
    usd = known.filter(pl.col("unit") == "USD")
    rev = {t: quarter_series(usd, t, fin) for t in fin.tags.revenue}
    ends = [e for series in rev.values() for e in series]
    if not ends:
        return None
    end = max(ends)
    rp = yoy_pair(rev, end, fin.yoy_tolerance_days)
    per_share = known.filter(pl.col("unit") == "USD/shares")
    eps = {t: quarter_series(per_share, t, fin) for t in eps_tags}
    ep = yoy_pair(eps, end, fin.yoy_tolerance_days)
    return {"fund_period_end": end, "rev_yoy": growth(rp), "eps_yoy": growth(ep),
            "rev_tag": rp.tag if rp else None, "eps_tag": ep.tag if ep else None}


def growth_table(facts: pl.DataFrame, fin: FinancialsConfig, eps_tags: list[str]
                 ) -> pl.DataFrame:
    """One row per (symbol, filing date): what was known right after that day's filings."""
    rows = []
    periodic = facts.filter(pl.col("form").is_in(fin.forms))
    for (symbol,), f in periodic.group_by("symbol"):
        for filed in sorted(set(f["filed"].to_list())):
            g = growth_at(known_as_of(f, filed, fin.forms), fin, eps_tags)
            if g is not None:
                rows.append({"symbol": symbol, "filed": filed, **g})
    return pl.DataFrame(rows, schema=GROWTH_SCHEMA)


def attach_growth(df: pl.DataFrame, table: pl.DataFrame, s: Stage1Settings) -> pl.DataFrame:
    """Join the last filing strictly before each decision date; stale quarters become null."""
    t = table.sort("filed").with_columns(avail=pl.col("filed") + timedelta(days=1))
    out = df.sort("date").join_asof(t.drop("filed"), left_on="date", right_on="avail",
                                    by="symbol", strategy="backward")
    stale = (pl.col("date") - pl.col("fund_period_end")).dt.total_days() \
        > s.max_fundamental_age_days
    return out.with_columns(
        fund_stale=stale.fill_null(False),
        rev_yoy=pl.when(stale).then(None).otherwise(pl.col("rev_yoy")),
        eps_yoy=pl.when(stale).then(None).otherwise(pl.col("eps_yoy")),
    ).drop("avail")


def attach_market_cap(df: pl.DataFrame, shares: pl.DataFrame) -> pl.DataFrame:
    """shares: symbol, filed, end, shares (instant facts). Latest filed strictly before d."""
    sh = (shares.sort("filed", "end").unique(subset=["symbol", "filed"], keep="last")
          .select("symbol", avail=pl.col("filed") + timedelta(days=1), shares_out="shares")
          .sort("avail"))
    out = df.sort("date").join_asof(sh, left_on="date", right_on="avail", by="symbol",
                                    strategy="backward").drop("avail")
    return out.with_columns(market_cap=pl.col("shares_out") * pl.col("close_t"))


def attach_days_to_earnings(df: pl.DataFrame, earnings: pl.DataFrame, cal: pl.DataFrame,
                            s: Stage1Settings, max_map_gap_days: int) -> pl.DataFrame:
    """Sessions from the decision day to the next expected item 2.02 reaction session."""
    exp = (earnings.select("symbol", t=pl.col("acceptance_et")
                           + pl.duration(days=s.expected_earnings_lag_days)).sort("t")
           .join_asof(cal.select("idx", "date", "open_ts").sort("open_ts"), left_on="t",
                      right_on="open_ts", strategy="forward"))
    gap = (pl.col("date") - pl.col("t").dt.date()).dt.total_days()
    exp = exp.filter(pl.col("idx").is_not_null() & (gap <= max_map_gap_days)).select(
        "symbol", exp_idx="idx").unique().sort("exp_idx")
    d = df.join(cal.select("date", "idx"), on="date", how="left")
    nxt = (d.select("symbol", "date", key=pl.col("idx") + 1).sort("key")
           .join_asof(exp, left_on="key", right_on="exp_idx", by="symbol", strategy="forward"))
    return (d.join(nxt.select("symbol", "date", "exp_idx"), on=["symbol", "date"], how="left")
            .with_columns(days_to_earnings=pl.col("exp_idx") - pl.col("idx"))
            .drop("exp_idx", "idx"))


def stage1_fund_checks(df: pl.DataFrame, s: Stage1Settings) -> pl.DataFrame:
    return df.with_columns(
        c_eps=pl.col("eps_yoy") >= s.min_eps_yoy,
        c_rev=pl.col("rev_yoy") >= s.min_rev_yoy,
        c_market_cap=pl.col("market_cap") >= s.min_market_cap,
        c_earnings_buffer=pl.col("days_to_earnings") >= s.min_trading_days_to_earnings,
    )
