"""Step A: earnings-move forecaster. Trains on 2017-2023 (stock data only), tests on 2024 and
2026, and compares the forecast with the options-implied move on the panel events.

    uv run --env-file .env python scripts/ev_moves.py

Writes data/parquet/event_vol/moves.parquet, move_forecasts.parquet and
reports/event_vol/move_forecast.md. All Alpaca daily bars come from the cache built by the panel.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import numpy as np
import polars as pl

from tc.checks.data_checks import md_table
from tc.config import require_env
from tc.data.alpaca_options import AlpacaOptionsClient
from tc.data.cache import DiskCache
from tc.data.fred import FredClient
from tc.data.store import write_parquet
from tc.eventvol import forecast as fc
from tc.eventvol.config import load_event_vol
from tc.eventvol.moves import FEATURES, daily_bars, event_rows
from tc.eventvol.panel import assert_point_in_time
from tc.eventvol.sessions import Sessions

TRAIN_YEARS = range(2017, 2023)  # 2017-2022 fit, 2023 early-stopping validation
VALID_YEAR = 2023
SEED = 20261202


def ranges(a: date, z: date, hy: int) -> list[tuple[date, date]]:
    out = [(a, min(z, date(hy - 1, 12, 31)))]
    if z >= date(hy + 1, 1, 1):
        out.append((date(hy + 1, 1, 1), z))
    return out


def main() -> None:
    ev, cfg = load_event_vol(Path("config/event_vol.yaml"))
    env = require_env("EDGAR_USER_AGENT", "ALPACA_API_KEY", "ALPACA_SECRET_KEY", "FRED_API_KEY")
    hy = cfg.holdout_year
    cache = DiskCache(Path(cfg.paths.cache_dir))
    api = AlpacaOptionsClient.build(ev.alpaca, cache, env["ALPACA_API_KEY"],
                                    env["ALPACA_SECRET_KEY"], hy)
    fred = FredClient.build(ev.fred, cache, env["FRED_API_KEY"])
    last = min(date.today(), date(ev.sample.end.year, 12, 31))  # same requests as the panel
    s = Sessions(ev.nyse_holidays + _old_holidays(), date(2014, 6, 1), date(2027, 3, 31))
    vix = sorted(v for a, z in ranges(date(2015, 6, 1), last, hy)
                 for v in fred.series(ev.fred.vix, a, z))
    data_dir = Path(cfg.paths.data_dir)
    rows: list[dict] = []
    bar_days: set[date] = set()
    for sym in cfg.universe.symbols:
        rel = data_dir / "parquet" / "news_earnings_hist" / f"{sym}.parquet"
        if not rel.exists():
            continue
        bars = []
        for a, z in ranges(date(2016, 1, 1), last, hy):  # same requests as the panel (cached)
            bars += api.stock_bars(sym, datetime.combine(a, datetime.min.time()),
                                   datetime.combine(z, datetime.min.time()), "1Day", "split")
        bar_days |= {b.start_et.date() for b in bars}
        rows += event_rows(sym, ev.sector_of(sym), pl.read_parquet(rel)["acceptance_et"].to_list(),
                           daily_bars(bars), vix, ev, s, hy)
    n_checked = assert_point_in_time(rows)
    cal_lo, cal_hi = date(2016, 1, 4), max(bar_days)
    cal_mismatch = sorted({d for d in s.days if cal_lo <= d <= cal_hi and d.year != hy}
                          ^ {d for d in bar_days if d >= cal_lo})
    moves = pl.DataFrame(rows, infer_schema_length=None)
    write_parquet(moves, data_dir / "parquet" / "event_vol" / "moves.parquet")

    feats, sectors = list(FEATURES), sorted(ev.sectors)
    train = moves.filter(pl.col("year").is_in(list(TRAIN_YEARS)))
    valid = moves.filter(pl.col("year") == VALID_YEAR)
    tests = {"2023_valid": valid, "2024": moves.filter(pl.col("year") == 2024),
             "2026": moves.filter(pl.col("year") == 2026)}
    preds = fc.fit_predict(train, tests, feats, sectors, SEED, valid=valid)

    # Scale baseline: |move| ~ c * hist_mean_8, c fit on train (no intercept)
    c = float((train["abs_move"] * train["hist_mean_8"]).sum() / (train["hist_mean_8"] ** 2).sum())
    acc_rows, cov_rows = [], []
    for k, df in tests.items():
        y = df["abs_move"].to_numpy()
        cands = {"ml_mean": preds[k]["mean"], "ml_median": preds[k]["q50"],
                 "hist_mean_8": df["hist_mean_8"].to_numpy(),
                 "hist_scaled": c * df["hist_mean_8"].to_numpy(),
                 "hist_median_8": df["hist_median_8"].to_numpy()}
        for name, f in cands.items():
            acc_rows.append({"split": k, "forecast": name, "n": len(y),
                             "mae": float(np.mean(np.abs(y - f))),
                             "rmse": float(np.sqrt(np.mean((y - f) ** 2))),
                             "corr": float(np.corrcoef(y, f)[0, 1])})
        for q in fc.QUANTILES:
            qp = preds[k][f"q{int(q * 100)}"]
            cov_rows.append({"split": k, "quantile": q, "coverage": float(np.mean(y <= qp)),
                             "pinball_ml": fc.pinball(y, qp, q)})

    # Forecasts for every panel event, then the comparison with the implied move
    fc_frames = []
    for k in ("2024", "2026"):
        d = tests[k].select("symbol", "entry_date", "abs_move")
        fc_frames.append(d.with_columns(
            **{f"ml_{n}": pl.Series(preds[k][n]) for n in preds[k]},
            hist_scaled=pl.Series(c * tests[k]["hist_mean_8"].to_numpy())))
    forecasts = pl.concat(fc_frames)
    write_parquet(forecasts, data_dir / "parquet" / "event_vol" / "move_forecasts.parquet")
    panel = pl.read_parquet(data_dir / "parquet" / "event_vol" / "events.parquet").filter(
        pl.col("exclude_reason").is_null())
    j = panel.join(forecasts, on=["symbol", "entry_date"], how="inner")
    vs_rows, dm_rows, enc_rows = [], [], []
    for yr in (2024, 2026):
        d = j.filter(pl.col("year") == yr)
        y = d["realized_close"].to_numpy()
        f = {"implied_straddle": d["implied_move_straddle"].to_numpy(),
             "implied_event": d["implied_move"].to_numpy(),
             "ml_mean": d["ml_mean"].to_numpy(), "hist_scaled": d["hist_scaled"].to_numpy()}
        for name, v in f.items():
            vs_rows.append({"year": yr, "forecast": name, "n": len(y),
                            "mae": float(np.mean(np.abs(y - v))),
                            "mean_forecast": float(np.mean(v)), "mean_realized": float(np.mean(y)),
                            "corr": float(np.corrcoef(y, v)[0, 1])})
        for a, b in (("ml_mean", "implied_event"), ("ml_mean", "implied_straddle"),
                     ("ml_mean", "hist_scaled")):
            st, p = fc.diebold_mariano(np.abs(y - f[a]), np.abs(y - f[b]))
            dm_rows.append({"year": yr, "a": a, "b": b, "dm_stat_abs_err": st, "p": p})
        # encompassing: realized = a + b*implied + c*ml
        x = np.column_stack([np.ones(len(y)), f["implied_event"], f["ml_mean"]])
        beta, *_ = np.linalg.lstsq(x, y, rcond=None)
        resid = y - x @ beta
        cov = np.linalg.inv(x.T @ x) * (resid @ resid) / (len(y) - 3)
        enc_rows.append({"year": yr, "n": len(y), "b_implied": beta[1],
                         "t_implied": beta[1] / np.sqrt(cov[1, 1]), "b_ml": beta[2],
                         "t_ml": beta[2] / np.sqrt(cov[2, 2])})
    imp = (moves.with_columns(pl.col("year").cast(pl.Utf8)).group_by("year").len().sort("year"))
    rep = Path(cfg.paths.reports_dir) / "event_vol" / "move_forecast.md"
    r4 = lambda df: df.with_columns(pl.col(pl.Float64).round(4))  # noqa: E731
    rep.write_text("\n".join([
        "# Step A: earnings-move forecaster", "",
        f"Stock-data events {moves.height} (2025 sealed), look-ahead guard checked {n_checked} "
        f"timestamps. Train {train.height} events (2017-2022), early stopping on 2023 "
        f"({valid.height}), out of sample 2024 and 2026. Target |log close(R)/close(E)|. "
        f"Features: {', '.join(feats)} + sector. No fundamentals, no options inputs. "
        f"hist_scaled = {c:.3f} x hist_mean_8 (fit on train). Session calendar vs bar dates "
        f"2016-2026: {len(cal_mismatch)} mismatches {cal_mismatch[:5]}.", "",
        "## Events by entry year", "", md_table(imp), "",
        "## Forecast accuracy, all stock events", "", md_table(r4(pl.DataFrame(acc_rows))), "",
        "## Quantile calibration (share of moves at or below the predicted quantile)", "",
        md_table(r4(pl.DataFrame(cov_rows))), "",
        "## Versus the options-implied move (usable panel events; realized = entry spot to "
        "reaction close)", "", md_table(r4(pl.DataFrame(vs_rows))), "",
        "## Diebold-Mariano on absolute errors (negative = first forecast better)", "",
        md_table(r4(pl.DataFrame(dm_rows))), "",
        "## Encompassing regression: realized = a + b*implied_event + c*ml_mean", "",
        md_table(r4(pl.DataFrame(enc_rows))), "",
    ]), encoding="utf-8")
    print(f"wrote {rep}")


def _old_holidays() -> list[date]:
    """NYSE full closures 2014-2023 (pre-sample history only; checked against bars by
    the session counts not being used for expiries here)."""
    d = date
    return [d(2014, 7, 4), d(2014, 9, 1), d(2014, 11, 27), d(2014, 12, 25),
            d(2015, 1, 1), d(2015, 1, 19), d(2015, 2, 16), d(2015, 4, 3), d(2015, 5, 25),
            d(2015, 7, 3), d(2015, 9, 7), d(2015, 11, 26), d(2015, 12, 25),
            d(2016, 1, 1), d(2016, 1, 18), d(2016, 2, 15), d(2016, 3, 25), d(2016, 5, 30),
            d(2016, 7, 4), d(2016, 9, 5), d(2016, 11, 24), d(2016, 12, 26),
            d(2017, 1, 2), d(2017, 1, 16), d(2017, 2, 20), d(2017, 4, 14), d(2017, 5, 29),
            d(2017, 7, 4), d(2017, 9, 4), d(2017, 11, 23), d(2017, 12, 25),
            d(2018, 1, 1), d(2018, 1, 15), d(2018, 2, 19), d(2018, 3, 30), d(2018, 5, 28),
            d(2018, 7, 4), d(2018, 9, 3), d(2018, 11, 22), d(2018, 12, 5), d(2018, 12, 25),
            d(2019, 1, 1), d(2019, 1, 21), d(2019, 2, 18), d(2019, 4, 19), d(2019, 5, 27),
            d(2019, 7, 4), d(2019, 9, 2), d(2019, 11, 28), d(2019, 12, 25),
            d(2020, 1, 1), d(2020, 1, 20), d(2020, 2, 17), d(2020, 4, 10), d(2020, 5, 25),
            d(2020, 7, 3), d(2020, 9, 7), d(2020, 11, 26), d(2020, 12, 25),
            d(2021, 1, 1), d(2021, 1, 18), d(2021, 2, 15), d(2021, 4, 2), d(2021, 5, 31),
            d(2021, 7, 5), d(2021, 9, 6), d(2021, 11, 25), d(2021, 12, 24),
            d(2022, 1, 17), d(2022, 2, 21), d(2022, 4, 15), d(2022, 5, 30), d(2022, 6, 20),
            d(2022, 7, 4), d(2022, 9, 5), d(2022, 11, 24), d(2022, 12, 26),
            d(2023, 1, 2), d(2023, 1, 16), d(2023, 2, 20), d(2023, 4, 7), d(2023, 5, 29),
            d(2023, 6, 19), d(2023, 7, 4), d(2023, 9, 4), d(2023, 11, 23), d(2023, 12, 25)]


if __name__ == "__main__":
    main()
