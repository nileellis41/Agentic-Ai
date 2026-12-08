"""B1/B2: the universe sleeves' panels from the Bloomberg exports that pass the audit
(reports/universe/audit.md). One validated parquet per sleeve in data/parquet/universe/<sleeve>/
(git-ignored, refused by the HPC bundle). Nothing dated 2025 is read (tc.data.bloomberg drops
it); lookbacks join 2024 to 2026 across the gap; a decision whose next period falls in 2025 has
no outcome and is dropped.

Monthly macro panels (tc.agents.sleeves contract): date (month-end), instrument, mom_vol_adj,
carry, vol_12m, ret_next. Weekly HY panel (book H's evidence columns) plus hy_ret_next,
ust_ret_next, cash_next. Return definitions: sleeves.return_series.*.
"""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from tc.data.bloomberg import read_blocks
from tc.data.rates import excess_returns

MONTH_CODES = "FGHJKMNQUVXZ"


def series(path: Path, sheet: str, sealed: int, keep_text: tuple[str, ...] = ()
           ) -> dict[str, pl.DataFrame]:
    return {b.ticker: b.frame().sort("date") for b in read_blocks(path, sheet, sealed, keep_text)
            if b.rows}


def px(df: pl.DataFrame, name: str = "px") -> pl.DataFrame:
    return df.select("date", pl.col("PX_LAST").alias(name)).drop_nulls()


# --- monthly panel from daily excess returns ------------------------------------------------


def monthly_panel(daily: pl.DataFrame, carry_daily: pl.DataFrame, instrument: str) -> pl.DataFrame:
    """daily: date, r (daily excess return). carry_daily: date, carry (annualized decimal).
    Month-end rows: mom_vol_adj = 12-1 month compounded return / trailing 12-month vol; carry
    at the month end; vol_12m; ret_next = next calendar month's compounded return (dropped
    when that month is missing, e.g. in the sealed year)."""
    d = daily.sort("date").with_columns(pl.col("date").dt.truncate("1mo").alias("m"))
    mon = (d.group_by("m", maintain_order=True)
           .agg(pl.col("date").max().alias("date"), ((pl.col("r") + 1).product() - 1).alias("mr"),
                pl.col("r").alias("rs")))
    months = mon["m"].to_list()
    mr = mon["mr"].to_numpy()
    rs = mon["rs"].to_list()
    car = carry_daily.sort("date")
    out = []
    for i in range(12, len(months)):
        mom = float(np.prod(1 + mr[i - 11:i]) - 1)  # 11 months ending one month before t
        window = np.concatenate([np.asarray(x, float) for x in rs[i - 11:i + 1]])
        vol = float(np.nanstd(window, ddof=1) * math.sqrt(252)) if len(window) > 20 else None
        nxt = months[i + 1] if i + 1 < len(months) else None
        m = months[i]
        exp_next = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        if nxt != exp_next:  # next month missing (sealed year or data end): no outcome
            continue
        c = car.filter(pl.col("date") <= mon["date"][i]).tail(1)
        if not vol or c.height == 0:
            continue
        out.append({"date": mon["date"][i], "instrument": instrument, "mom_vol_adj": mom / vol,
                    "carry": float(c["carry"][0]), "vol_12m": vol, "ret_next": float(mr[i + 1])})
    return pl.DataFrame(out)


def month_end_calendar(panel: pl.DataFrame) -> pl.DataFrame:
    """Align every instrument on the calendar month (last trading day per month varies)."""
    return panel.with_columns(pl.col("date").dt.month_end().alias("date"))


# --- US rates -------------------------------------------------------------------------------

US_TENORS = {"USGG2YR Index": ("ust2", 2.0), "USGG5YR Index": ("ust5", 5.0),
             "USGG10YR Index": ("ust10", 10.0), "USGG30YR Index": ("ust30", 30.0)}
FRED_DIR = Path(__file__).resolve().parents[3] / "data" / "parquet" / "fred_universe"


def us_short(fred_dir: Path = FRED_DIR) -> pl.DataFrame:
    """sleeves.macro.us_rates_short (Nile 2026-12-08): FRED DTB3, percent, daily."""
    return (pl.read_parquet(fred_dir / "DTB3.parquet").drop_nulls()
            .rename({"value": "short"}).sort("date"))


def us_rates(folder: Path, sealed: int) -> tuple[pl.DataFrame, dict[str, pl.DataFrame]]:
    s = series(folder / "06_HY_Index_Inputs.xlsx", "Rates_Hedge", sealed)
    short = us_short()
    panels, daily = [], {}
    for tk, (name, tenor) in US_TENORS.items():
        y = px(s[tk], "y").sort("date").join_asof(short, on="date", strategy="backward")            .drop_nulls("short")
        car = (y["y"] - y["short"]).to_numpy()
        r = excess_returns(y["y"].to_numpy(), tenor, car)
        dd = pl.DataFrame({"date": y["date"][1:], "r": r, "y": y["y"][1:]})
        daily[name] = dd
        cd = y.select("date", ((pl.col("y") - pl.col("short")) / 100).alias("carry"))
        panels.append(monthly_panel(dd, cd, name))
    return month_end_calendar(pl.concat(panels)), daily


# --- FX (G10 vs USD) --------------------------------------------------------------------------

FX = {  # code: (spot ticker, forward ticker, USD per foreign unit?, forward points scale)
    "EUR": ("EURUSD Curncy", "EUR1M Curncy", True, 1e4),
    "GBP": ("GBPUSD Curncy", "GBP1M Curncy", True, 1e4),
    "AUD": ("AUDUSD Curncy", "AUD1M Curncy", True, 1e4),
    "NZD": ("NZDUSD Curncy", "NZD1M Curncy", True, 1e4),
    "JPY": ("USDJPY Curncy", "JPY1M Curncy", False, 1e2),
    "CAD": ("USDCAD Curncy", "CAD1M Curncy", False, 1e4),
    "CHF": ("USDCHF Curncy", "CHF1M Curncy", False, 1e4),
    "NOK": ("USDNOK Curncy", "NOK1M Curncy", False, 1e4),
    "SEK": ("USDSEK Curncy", "SEK1M Curncy", False, 1e4),
}


def fx(folder: Path, sealed: int) -> pl.DataFrame:
    """Long the foreign currency vs USD, rolled monthly: return = spot change + carry from the
    1M forward points (sleeves.return_series.fx). Daily vol from the spot in that direction."""
    sp = series(folder / "09_FX.xlsx", "Spot", sealed)
    fw = series(folder / "09_FX.xlsx", "Carry_Fwd", sealed)
    panels = []
    for code, (stk, ftk, usd_per_fcy, scale) in FX.items():
        d = px(sp[stk], "s").join(px(fw[ftk], "pts"), on="date", how="inner").sort("date")
        d = d.with_columns((pl.col("s") + pl.col("pts") / scale).alias("f"))
        if usd_per_fcy:
            d = d.with_columns((pl.col("s").pct_change()).alias("r"),
                               ((pl.col("s") / pl.col("f") - 1) * 12).alias("carry"))
        else:
            d = d.with_columns((pl.col("s").shift(1) / pl.col("s") - 1).alias("r"),
                               ((pl.col("f") / pl.col("s") - 1) * 12).alias("carry"))
        d = d.drop_nulls("r")
        # monthly outcome from the month-end forward: long FCY bought forward at F_t
        me = (d.with_columns(pl.col("date").dt.truncate("1mo").alias("m"))
              .group_by("m", maintain_order=True).last().sort("m"))
        rows = []
        for i in range(len(me) - 1):
            m, n = me["m"][i], me["m"][i + 1]
            if n != date(m.year + (m.month == 12), m.month % 12 + 1, 1):
                continue
            s1, f0 = me["s"][i + 1], me["f"][i]
            rows.append({"date": me["date"][i],
                         "ret_month": s1 / f0 - 1 if usd_per_fcy else f0 / s1 - 1})
        mret = pl.DataFrame(rows)
        p = monthly_panel(d.select("date", "r"), d.select("date", "carry"), code)
        # replace the spot-only next-month return with the forward-based excess return
        p = p.join(mret, on="date", how="inner").drop("ret_next").rename({"ret_month": "ret_next"})
        panels.append(p)
    return month_end_calendar(pl.concat(panels))


# --- commodities: second-nearby, matched by contract ticker ------------------------------------


def contract_month(ticker: str) -> int | None:
    """Months since year 0 from a contract ticker such as 'CLG15' or 'C H15'."""
    t = (ticker or "").strip()
    if len(t) < 3 or t[-3] not in MONTH_CODES or not t[-2:].isdigit():
        return None
    return (2000 + int(t[-2:])) * 12 + MONTH_CODES.index(t[-3])


def commodity(folder: Path, sheet: str, sealed: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(daily second-nearby excess returns, daily carry). Each day holds the contract that was
    the 2nd generic yesterday and prices it today by its own ticker in any of the 1-12
    columns: generic tickers are never spliced. Carry = annualized log(F1 / F2) over the months
    between the two contracts."""
    s = series(folder / "08_Commodities.xlsx", sheet, sealed, keep_text=("FUT_CUR_GEN_TICKER",))
    gens = sorted(s, key=lambda k: int("".join(ch for ch in k.split()[0][-2:] if ch.isdigit())
                                       or 0))
    long = pl.concat([s[g].select("date", pl.col("PX_LAST").alias("p"),
                                  pl.col("FUT_CUR_GEN_TICKER").alias("tk"),
                                  pl.lit(i + 1).alias("gen")) for i, g in enumerate(gens)])
    long = long.drop_nulls(["p", "tk"])
    by_day = {k[0]: g for k, g in long.group_by("date")}
    days = sorted(by_day)
    rows, carry = [], []
    for a, b in zip(days, days[1:], strict=False):
        ga, gb = by_day[a], by_day[b]
        held = ga.filter(pl.col("gen") == 2)
        if held.height:
            today = gb.filter(pl.col("tk") == held["tk"][0])
            if today.height:
                rows.append({"date": b, "r": float(today["p"][0] / held["p"][0] - 1)})
        g1, g2 = gb.filter(pl.col("gen") == 1), gb.filter(pl.col("gen") == 2)
        if g1.height and g2.height:
            m1, m2 = contract_month(g1["tk"][0]), contract_month(g2["tk"][0])
            if m1 is not None and m2 is not None and m2 > m1 and g1["p"][0] > 0 and g2["p"][0] > 0:
                carry.append({"date": b,
                              "carry": math.log(g1["p"][0] / g2["p"][0]) * 12 / (m2 - m1)})
    return pl.DataFrame(rows).sort("date"), pl.DataFrame(carry).sort("date")


COMMODITIES = ("Crv_CL", "Crv_CO", "Crv_NG", "Crv_HO", "Crv_XB", "Crv_HG", "Crv_GC", "Crv_SI",
               "Crv_C", "Crv_S", "Crv_W")


def commodities(folder: Path, sealed: int) -> tuple[pl.DataFrame, dict[str, pl.DataFrame]]:
    panels, daily = [], {}
    for sh in COMMODITIES:
        r, c = commodity(folder, sh, sealed)
        daily[sh[4:]] = r
        panels.append(monthly_panel(r, c, sh[4:]))
    return month_end_calendar(pl.concat(panels)), daily


# --- HY (book H evidence, weekly) -----------------------------------------------------------


def hy(folder: Path, sealed: int, ust_daily: pl.DataFrame) -> pl.DataFrame:
    """Weekly (Friday) rows with book H's evidence columns and next week's HY, Treasury and cash
    returns. HY = LF98TRUU; spread = LF98OAS; Treasury leg = the 5Y par bond from USGG5YR
    (sleeves.hy_treasury_leg); cash = FRED DTB3 (sleeves.hy_cash, confirm)."""
    idx = series(folder / "06_HY_Index_Inputs.xlsx", "Index", sealed)
    risk = series(folder / "06_HY_Index_Inputs.xlsx", "Risk_ECO", sealed)
    d = (px(idx["LF98TRUU Index"], "tr").join(px(idx["LF98OAS Index"], "oas"), on="date",
                                                how="full", coalesce=True)
         .join(px(risk["VIX Index"], "vix"), on="date", how="full", coalesce=True)
         .join(px(risk["MOVE Index"], "move"), on="date", how="full", coalesce=True)
         .join(ust_daily, on="date", how="left").sort("date")
         .with_columns(pl.all().exclude("date").forward_fill()))
    wk = (d.with_columns(pl.col("date").dt.truncate("1w").alias("w"))
          .group_by("w", maintain_order=True).last().sort("w"))
    wk = wk.with_columns(
        pl.col("oas").alias("spread_level"),
        (pl.col("oas") - pl.col("oas").shift(4)).alias("spread_chg_4w"),
        (pl.col("tr") / pl.col("tr").rolling_mean(40) - 1).alias("hy_trend"),
        (pl.col("vix") - pl.col("vix").shift(4)).alias("vix_chg_4w"),
        pl.col("vix").alias("vix_level"), pl.col("move").alias("move_level"),
        (pl.col("tr").shift(-1) / pl.col("tr") - 1).alias("hy_ret_next"),
        (pl.col("ust_tr").shift(-1) / pl.col("ust_tr") - 1).alias("ust_ret_next"),
        (pl.col("short").shift(0) / 100 / 52).alias("cash_next"),
        (pl.col("w").shift(-1) - pl.col("w")).dt.total_days().alias("gap"))
    return (wk.filter(pl.col("gap") == 7).drop_nulls(["hy_ret_next", "ust_ret_next"])
            .select("date", "spread_level", "spread_chg_4w", "hy_trend", "vix_chg_4w",
                    "vix_level", "move_level", "hy_ret_next", "ust_ret_next", "cash_next"))


def hy_daily(folder: Path, sealed: int, ust_daily: pl.DataFrame) -> pl.DataFrame:
    """Daily HY inputs for monthly HY returns (sleeves.combined.hy_month, Nile 2026-12-08):
    date (LF98TRUU trading days), hy_r and ust_r (daily total returns of LF98TRUU and of the 5Y
    par-bond index of ust_total_index), short (DTB3, percent, last value on or before the date).
    A return across a gap of more than 7 days (the sealed year) is null, never bridged."""
    idx = series(folder / "06_HY_Index_Inputs.xlsx", "Index", sealed)
    d = (px(idx["LF98TRUU Index"], "tr").sort("date")
         .join_asof(ust_daily.sort("date"), on="date", strategy="backward"))
    gap = pl.col("date").diff().dt.total_days()
    return (d.with_columns(
        pl.when(gap <= 7).then(pl.col("tr") / pl.col("tr").shift(1) - 1).alias("hy_r"),
        pl.when(gap <= 7).then(pl.col("ust_tr") / pl.col("ust_tr").shift(1) - 1).alias("ust_r"))
        .select("date", "hy_r", "ust_r", "short"))


def ust_total_index(folder: Path, sealed: int) -> pl.DataFrame:
    """date, ust_tr (5Y par bond total-return index), short (DTB3, percent)."""
    s = series(folder / "06_HY_Index_Inputs.xlsx", "Rates_Hedge", sealed)
    y = (px(s["USGG5YR Index"], "y").sort("date")
         .join_asof(us_short(), on="date", strategy="backward").drop_nulls("short"))
    r = excess_returns(y["y"].to_numpy(), 5.0, y["y"].to_numpy())  # total: carry = the yield
    idx = np.concatenate([[1.0], np.cumprod(1 + r)])
    return pl.DataFrame({"date": y["date"], "ust_tr": idx, "short": y["short"]})


def check(panel: pl.DataFrame, sealed: int, name: str) -> None:
    if panel.height == 0:
        raise ValueError(f"{name}: empty panel")
    if (panel["date"].dt.year() == sealed).any():
        raise ValueError(f"{name}: rows in the sealed year")
    num = [c for c, t in panel.schema.items() if t.is_numeric()]
    bad = panel.select([pl.col(c).is_infinite().sum() for c in num if panel[c].dtype.is_float()])
    if bad.height and sum(bad.row(0)):
        raise ValueError(f"{name}: infinite values")


# --- international bonds from FRED OECD monthly yields (Nile 2026-12-08, item 5) -------------

INTL = {  # country: (FX code in 09_FX hedged, or None = unhedged)
    "DE": "EUR", "FR": "EUR", "IT": "EUR", "GB": "GBP", "JP": "JPY", "CA": "CAD", "AU": "AUD",
    "MX": None,
}


def intl_bonds(fred_dir: Path, folder: Path, sealed: int) -> pl.DataFrame:
    """Monthly 10Y excess return in USD per country: local total return of a par 10Y bond
    (-D x yield change + yield / 12) plus the 1M forward premium (hedged; 09_FX forwards of a
    pair that passed the audit) or the spot change (unhedged), minus the US 3-month bill (DTB3)
    for the month. Carry = 10Y - the country's 3-month interbank rate (forward-filled when the
    3-month series stops: sleeves.intl_bonds.short_fill, confirm). Monthly vol over 12 months."""
    from tc.data.rates import par_mod_duration
    sp = series(folder / "09_FX.xlsx", "Spot", sealed)
    fw = series(folder / "09_FX.xlsx", "Carry_Fwd", sealed)
    dtb3 = (pl.read_parquet(fred_dir / "DTB3.parquet").drop_nulls()
            .with_columns(pl.col("date").dt.month_start().alias("m")).group_by("m").last()
            .select("m", (pl.col("value") / 100 / 12).alias("us_cash")))
    out = []
    for cc, fx_code in INTL.items():
        y = pl.read_parquet(fred_dir / f"IRLTLT01{cc}M156N.parquet").rename({"value": "y"})
        s3 = pl.read_parquet(fred_dir / f"IR3TIB01{cc}M156N.parquet").rename({"value": "s3"})
        d = (y.join(s3, on="date", how="left").sort("date")
             .with_columns(pl.col("s3").forward_fill(), pl.col("date").dt.month_start().alias("m"))
             .join(dtb3, on="m", how="left").drop_nulls(["y"]))
        code = fx_code
        if code:
            stk, ftk, usd_per, scale = FX[code]
            f = (px(sp[stk], "s").join(px(fw[ftk], "pts"), on="date", how="inner")
                 .with_columns(pl.col("date").dt.month_start().alias("m"))
                 .group_by("m").last().select("m", "s", ((pl.col("s") + pl.col("pts") / scale))
                                                .alias("f")))
            # long FCY bond hedged: premium earned on the FCY sold forward, in FCY-per-USD terms
            prem = (f.with_columns(((pl.col("f") / pl.col("s") - 1) if usd_per else
                                    (pl.col("s") / pl.col("f") - 1)).alias("prem"))
                    .select("m", "prem"))
            d = d.join(prem, on="m", how="left")
        else:
            ms = (px(sp["USDMXN Curncy"], "s").with_columns(pl.col("date").dt.month_start()
                                                             .alias("m"))
                  .group_by("m").last().sort("m")
                  .with_columns((pl.col("s") / pl.col("s").shift(-1) - 1).alias("fxr"))
                  .select("m", "fxr"))
            d = d.join(ms, on="m", how="left")
        d = d.sort("m")
        rows = []
        mlist = d["m"].to_list()
        for i in range(len(d) - 1):
            m, n = mlist[i], mlist[i + 1]
            if n != date(m.year + (m.month == 12), m.month % 12 + 1, 1):
                continue
            y0, y1 = d["y"][i], d["y"][i + 1]
            dur = float(par_mod_duration(np.array([y0]), 10.0)[0])
            local = -dur * (y1 - y0) / 100 + y0 / 100 / 12
            cur = d["prem"][i] if code else d["fxr"][i]
            if cur is None or d["us_cash"][i] is None or d["s3"][i] is None:
                continue
            rows.append({"m": m, "date": d["date"][i], "r": local + cur - d["us_cash"][i],
                         "carry": (y0 - d["s3"][i]) / 100})
        r = pl.DataFrame(rows)
        rr = r["r"].to_numpy()
        for i in range(12, len(r) - 1):
            mom = float(np.prod(1 + rr[i - 11:i]) - 1)
            vol = float(np.std(rr[i - 11:i + 1], ddof=1) * math.sqrt(12))
            nxt, cur_m = r["m"][i + 1], r["m"][i]
            if nxt != date(cur_m.year + (cur_m.month == 12), cur_m.month % 12 + 1, 1) or vol <= 0:
                continue
            out.append({"date": cur_m, "instrument": cc, "mom_vol_adj": mom / vol,
                        "carry": float(r["carry"][i]), "vol_12m": vol, "ret_next": float(rr[i + 1]),
                        "hedged": code is not None})
    return pl.DataFrame(out).with_columns(pl.col("date").dt.month_end())
