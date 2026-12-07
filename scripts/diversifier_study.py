"""Would FX or commodities help the stock portfolio? A diagnostic, not a book: nothing is fitted
or selected, and no result here changes a frozen book. Reads data up to 2024 only (2025 sealed,
2026 is the final period of every book and stays out).

    uv run python scripts/diversifier_study.py

Sleeves (daily excess returns over the 3-month bill):
- long history, macro dashboard (2002-2019 primary; 2020-2024 labelled "seen before"):
  gold, broad commodities and crude oil from Yahoo front-month futures (NOT roll-adjusted: each
  roll adds a jump, checked against the DBC ETF below); a short-USD basket of 7 G10 currencies with
  carry; FX carry (long the 2 highest-rate, short the 2 lowest-rate currencies vs USD); trend
  (12-month time-series momentum on 7 commodities and 7 currencies, equal risk); Treasuries 7-10y
  (the existing diversifier, as the bar).
- investable ETFs, Alpaca 2016-2024: GLD, DBC, PDBC, USO, CPER, DBA, UUP, FXE, FXY, FXA, IEF,
  DBMF (from 2019-05), KMLM (from 2020-12).
Equity: SPY (dividend-adjusted); the enhanced index V1 (frozen F2 runs) for 2017-2024.
Writes reports/portfolio/diversifiers/{results.json, report tables}.
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
MACRO = (ROOT / "../../Q2/macro engine/macro_dashboard/data").resolve()
OUT = ROOT / "reports" / "portfolio" / "diversifiers"
LAST = date(2024, 12, 31)
WINDOWS = {
    "2002-2019": (date(2002, 7, 1), date(2019, 12, 31)),
    "2020-2024 (seen)": (date(2020, 1, 1), LAST),
    "2016-2024 (ETFs)": (date(2016, 1, 4), LAST),
}
CRISES = {
    "GFC 2007-09": (date(2007, 10, 9), date(2009, 3, 9)),
    "Euro crisis 2011": (date(2011, 7, 22), date(2011, 10, 3)),
    "Q4 2018": (date(2018, 9, 20), date(2018, 12, 24)),
    "COVID 2020": (date(2020, 2, 19), date(2020, 3, 23)),
    "2022 bear": (date(2022, 1, 3), date(2022, 10, 12)),
}
COMMOD = ["YF_CL", "YF_NG", "YF_HG", "YF_ZC", "YF_ZS", "YF_SI", "YF_GC"]
# currency, spot series, True if quoted USD per foreign unit, foreign 3m rate
FX = [
    ("EUR", "DEXUSEU", True, "IR3TIB01DEM156N"),
    ("GBP", "DEXUSUK", True, "IRSTCI01GBM156N"),
    ("AUD", "DEXUSAL", True, "IR3TIB01AUM156N"),
    ("NZD", "DEXUSNZ", True, "IR3TIB01NZM156N"),
    ("JPY", "DEXJPUS", False, "IR3TIB01JPM156N"),
    ("CAD", "DEXCAUS", False, "IR3TIB01CAM156N"),
    ("CHF", "DEXSZUS", False, "IR3TIB01CHM156N"),
]
ETFS = [
    "GLD",
    "DBC",
    "PDBC",
    "USO",
    "CPER",
    "DBA",
    "UUP",
    "FXE",
    "FXY",
    "FXA",
    "IEF",
    "DBMF",
    "KMLM",
]
RATE_LAG_MONTHS = 2  # a monthly rate is used two months after its month (publication lag)


def series(ids: list[str]) -> pl.DataFrame:
    con = duckdb.connect(str(MACRO / "cache.duckdb"), read_only=True)
    try:
        rows = con.execute(
            "select series_id, date, value from obs where series_id in ("
            + ",".join("?" * len(ids))
            + ") and value is not null and date <= ? "
            "qualify row_number() over (partition by series_id, date "
            "order by vintage_date desc nulls last) = 1",
            [*ids, LAST],
        ).fetchall()
    finally:
        con.close()
    df = pl.DataFrame(
        rows, schema={"id": pl.String, "date": pl.Date, "v": pl.Float64}, orient="row"
    )
    return df.pivot(on="id", index="date", values="v").sort("date")


def pct(df: pl.DataFrame, cols: list[str]) -> pl.DataFrame:
    return df.with_columns([(pl.col(c) / pl.col(c).shift(1) - 1).alias(c) for c in cols])


def load() -> tuple[pl.DataFrame, list[str]]:
    b = (
        pl.read_parquet(MACRO / "returns" / "bucket_returns_daily.parquet")
        .with_columns(pl.col("date").cast(pl.Date))
        .filter(pl.col("date") <= LAST)
    )
    cal = b.filter(pl.col("bucket") == "cash").select("date", pl.col("ret").alias("cash"))
    t710 = b.filter(pl.col("bucket") == "t7_10").select(
        "date", pl.col("ret").alias("Treasuries 7-10y")
    )
    px = series(["YF_SPY", *COMMOD, *[f[1] for f in FX]])
    # each series' return over its own previous observation, then aligned to the bill calendar
    rets = None
    for c in px.columns[1:]:
        s = px.select("date", c).drop_nulls()
        s = pct(s, [c])
        rets = s if rets is None else rets.join(s, on="date", how="full", coalesce=True)
    d = cal.join(t710, on="date", how="left").join(rets, on="date", how="left").sort("date")
    d = d.filter(pl.col("date") >= date(2000, 9, 1)).fill_null(0.0)
    # FX: foreign-currency return vs USD + carry (foreign rate - US rate), rates lagged 2 months
    rates = series([f[3] for f in FX] + ["TB3MS"]).with_columns(
        pl.col("date").dt.offset_by(f"{RATE_LAG_MONTHS}mo").dt.month_start().alias("m")
    )
    rates = rates.drop("date").group_by("m").agg(pl.all().last())
    d = d.with_columns(pl.col("date").dt.month_start().alias("m")).join(rates, on="m", how="left")
    d = d.sort("date").with_columns(pl.all().exclude("date").forward_fill())
    fxcols = []
    for ccy, sid, usd_per, rid in FX:
        spot = pl.col(sid) if usd_per else (1 / (1 + pl.col(sid)) - 1)
        d = d.with_columns(
            (spot + (pl.col(rid) - pl.col("TB3MS")) / 100 / 252).alias(ccy),
            (pl.col(rid) - pl.col("TB3MS")).alias(f"diff_{ccy}"),
        )
        fxcols.append(ccy)
    d = d.with_columns(
        pl.mean_horizontal(fxcols).alias("Short USD (7 G10, with carry)"),
        (pl.col("YF_SPY") - pl.col("cash")).alias("SPY_ex"),
        (pl.col("Treasuries 7-10y") - pl.col("cash")).alias("Treasuries 7-10y"),
        pl.col("YF_GC").alias("Gold (front-month)"),
        pl.col("YF_CL").alias("Crude oil (front-month)"),
        pl.mean_horizontal(COMMOD).alias("Commodities EW (front-month)"),
    )
    return d, fxcols


def carry_and_trend(d: pl.DataFrame, fxcols: list[str]) -> pl.DataFrame:
    dates = d["date"].to_list()
    month_end = [i for i in range(len(dates) - 1) if dates[i + 1].month != dates[i].month]
    diffs = d.select([f"diff_{c}" for c in fxcols]).to_numpy()
    fx = d.select(fxcols).to_numpy()
    assets = np.nan_to_num(np.hstack([d.select(COMMOD).to_numpy(), fx]))  # pre-2002 FX: flat
    carry = np.zeros(len(dates))
    trend = np.zeros(len(dates))
    for k, i in enumerate(month_end):
        nxt = month_end[k + 1] if k + 1 < len(month_end) else len(dates) - 1
        rk = np.argsort(diffs[i])
        w = np.zeros(len(fxcols))
        w[rk[-2:]], w[rk[:2]] = 0.5, -0.5
        if np.isfinite(diffs[i]).all():
            carry[i + 1 : nxt + 1] = fx[i + 1 : nxt + 1] @ w
        if i >= 252:
            past = np.prod(1 + assets[i - 251 : i + 1], axis=0) - 1
            vol = assets[i - 62 : i + 1].std(axis=0, ddof=1) * math.sqrt(252)
            pos = np.sign(past) * (0.10 / math.sqrt(assets.shape[1])) / np.maximum(vol, 0.02)
            trend[i + 1 : nxt + 1] = assets[i + 1 : nxt + 1] @ pos
    return d.with_columns(
        pl.Series("FX carry (top 2 - bottom 2)", carry), pl.Series("Trend (14 futures + FX)", trend)
    )


def etfs(cal: pl.DataFrame) -> pl.DataFrame:
    e = (
        pl.read_parquet(ROOT / "data/parquet/etf_bars/*.parquet")
        .filter(pl.col("date") <= LAST)
        .sort("symbol", "date")
        .with_columns((pl.col("close") / pl.col("close").shift(1).over("symbol") - 1).alias("r"))
    )
    w = e.pivot(on="symbol", index="date", values="r")
    w = cal.join(w, on="date", how="inner").filter(pl.col("SPY").is_not_null())
    return w.with_columns([(pl.col(s) - pl.col("cash")).alias(f"ETF {s}") for s in ETFS]).select(
        "date",
        "cash",
        (pl.col("SPY") - pl.col("cash")).alias("SPY_ex"),
        *[f"ETF {s}" for s in ETFS],
    )


def v1_series() -> pl.DataFrame:
    fr = [
        pl.read_parquet(ROOT / f"reports/portfolio/books/F2V1_{p}.parquet")
        for p in ("calibration", "test")
    ]
    return (
        pl.concat(fr)
        .filter(pl.col("series") == "Enhanced V1")
        .select("date", pl.col("ret").alias("V1"))
    )


# --- metrics ----------------------------------------------------------------------------------


def stats(ex: np.ndarray, cash: np.ndarray, eq_ex: np.ndarray, dates: list[date]) -> dict:
    tot = ex + cash
    g = np.cumprod(1 + tot)
    m = (
        pl.DataFrame({"d": dates, "x": ex, "e": eq_ex})
        .group_by_dynamic("d", every="1mo")
        .agg(((pl.col("x") + 1).product() - 1), ((pl.col("e") + 1).product() - 1))
    )
    worst = m.filter(pl.col("e") <= pl.col("e").quantile(0.10))
    return {
        "ann_excess": float(np.mean(ex) * 252),
        "vol": float(np.std(ex, ddof=1) * math.sqrt(252)),
        "sharpe": float(np.mean(ex) / np.std(ex, ddof=1) * math.sqrt(252)),
        "max_dd": float((g / np.maximum.accumulate(g) - 1).min()),
        "corr_daily": float(np.corrcoef(ex, eq_ex)[0, 1]),
        "corr_monthly": float(np.corrcoef(m["x"], m["e"])[0, 1]),
        "worst_eq_months_avg": float(worst["x"].mean()),
        "eq_worst_months_avg": float(worst["e"].mean()),
    }


def blend(ex: np.ndarray, eq_ex: np.ndarray, cash: np.ndarray, w: float) -> dict:
    """(1-w) equity + w sleeve, constant mix (daily rebalanced), both as total returns."""
    r = (1 - w) * eq_ex + w * ex
    g = np.cumprod(1 + r + cash)
    return {
        "sharpe": float(np.mean(r) / np.std(r, ddof=1) * math.sqrt(252)),
        "ann_excess": float(np.mean(r) * 252),
        "max_dd": float((g / np.maximum.accumulate(g) - 1).min()),
    }


def crisis(df: pl.DataFrame, col: str) -> dict:
    out = {}
    for k, (a, b) in CRISES.items():
        x = df.filter(pl.col("date").is_between(a, b))
        if x.height > 5 and x[col].null_count() == 0:
            out[k] = float(np.prod(1 + x[col].to_numpy() + x["cash"].to_numpy()) - 1)
    return out


def analyse(df: pl.DataFrame, sleeves: list[str], eq: str, windows: list[str]) -> dict:
    res: dict = {}
    for wn in windows:
        a, b = WINDOWS[wn]
        x = df.filter(pl.col("date").is_between(a, b))
        cash, e = x["cash"].to_numpy(), x[eq].to_numpy()
        dates = x["date"].to_list()
        base = blend(np.zeros_like(e), e, cash, 0.0)
        bars = {"equity only": base}
        if "Treasuries 7-10y" in x.columns:
            bars["80/20 with Treasuries"] = blend(x["Treasuries 7-10y"].to_numpy(), e, cash, 0.2)
        if "ETF IEF" in x.columns:
            bars["80/20 with Treasuries"] = blend(x["ETF IEF"].to_numpy(), e, cash, 0.2)
        res[wn] = {
            "equity": {
                **stats(e, cash, e, dates),
                "crises": crisis(x.with_columns(pl.col(eq).alias("_e")), "_e"),
            },
            "bars": bars,
            "sleeves": {},
        }
        for s in sleeves:
            xs = x.filter(pl.col(s).is_not_null())
            if xs.height < 250 or xs.height < 0.9 * x.height:
                continue
            res[wn]["sleeves"][s] = {
                **stats(
                    xs[s].to_numpy(), xs["cash"].to_numpy(), xs[eq].to_numpy(), xs["date"].to_list()
                ),
                "blend_80_20": blend(
                    xs[s].to_numpy(), xs[eq].to_numpy(), xs["cash"].to_numpy(), 0.2
                ),
                "crises": crisis(xs, s),
            }
    return res


def main() -> None:
    d, fxcols = load()
    d = carry_and_trend(d, fxcols)
    long_sleeves = [
        "Treasuries 7-10y",
        "Gold (front-month)",
        "Commodities EW (front-month)",
        "Crude oil (front-month)",
        "Short USD (7 G10, with carry)",
        "FX carry (top 2 - bottom 2)",
        "Trend (14 futures + FX)",
    ]
    d = d.with_columns(
        pl.Series("Long USD (7 G10, with carry)", -d["Short USD (7 G10, with carry)"].to_numpy())
    )
    long_sleeves.append("Long USD (7 G10, with carry)")
    out = {"spy_long": analyse(d, long_sleeves, "SPY_ex", ["2002-2019", "2020-2024 (seen)"])}
    cal = d.select("date", "cash")
    e = etfs(cal)
    out["spy_etf"] = analyse(e, [f"ETF {s}" for s in ETFS], "SPY_ex", ["2016-2024 (ETFs)"])
    v1 = (
        v1_series()
        .join(cal, on="date")
        .with_columns((pl.col("V1") - pl.col("cash")).alias("V1_ex"))
    )
    ev = e.join(v1.select("date", "V1_ex"), on="date", how="inner")
    WINDOWS["2017-2024 (V1)"] = (date(2017, 1, 3), LAST)
    out["v1_etf"] = analyse(ev, [f"ETF {s}" for s in ETFS], "V1_ex", ["2017-2024 (V1)"])
    # proxy check: front-month commodity basket vs DBC, monthly
    chk = d.select(
        "date", "Commodities EW (front-month)", "Gold (front-month)", "Crude oil (front-month)"
    ).join(e.select("date", "ETF DBC", "ETF GLD", "ETF USO"), on="date", how="inner")
    m = chk.group_by_dynamic("date", every="1mo").agg(pl.all().exclude("date").add(1).product() - 1)
    out["proxy_check_2016_2024"] = {
        f"{a} vs {b}": {
            "corr_monthly": float(np.corrcoef(m[a], m[b])[0, 1]),
            "ann_gap": float((m[a].mean() - m[b].mean()) * 12),
        }
        for a, b in (
            ("Commodities EW (front-month)", "ETF DBC"),
            ("Gold (front-month)", "ETF GLD"),
            ("Crude oil (front-month)", "ETF USO"),
        )
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out["proxy_check_2016_2024"], indent=1))


if __name__ == "__main__":
    main()
