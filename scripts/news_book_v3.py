"""News-arm book v3 ($100k, at most half invested): exit on take-profit, stop-loss or flat.

    uv run python scripts/news_book_v3.py fit     # calibration 2016-2019 only
    uv run python scripts/news_book_v3.py test    # 2026, frozen rule (SEEN-AFTER, see config)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).parent))
from news_book import KEYS, inputs, monthly, signals_for, tbl, trade_summary  # noqa: E402
from news_portfolio import spy_hold, table  # noqa: E402

from tc.data.store import read_dataset  # noqa: E402
from tc.news.book_v3 import ExitRule, V3Settings, load_v3, run_v3  # noqa: E402
from tc.news.config import load_news_config  # noqa: E402
from tc.news.portfolio import stats  # noqa: E402

CONFIG = Path("config/news_book_v3.yaml")
FROZEN_FILES = ["config/news_book_v3.yaml", "config/news_arm.yaml", "src/tc/news/book_v3.py",
                "src/tc/news/book.py", "src/tc/news/portfolio.py", "src/tc/news/panel.py",
                "src/tc/news/score.py", "scripts/news_book_v3.py", "scripts/news_book.py",
                "scripts/news_portfolio.py"]
KEYS3 = KEYS + ["avg_cash_usd"]


def file_hashes() -> dict[str, str]:
    return {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FROZEN_FILES}


def grid(p: V3Settings) -> list[ExitRule]:
    return [ExitRule(p.signal, p.threshold, s, t, f, p.flat_band, p.max_hold_days)
            for s in p.fit_stop_mult for t in p.fit_take_mult for f in p.fit_flat_days]


def label(r: ExitRule) -> str:
    return (f"{r.signal} > {r.threshold}; stop {r.stop_mult}σ, take-profit {r.take_mult}σ, "
            f"flat from day {r.flat_days} (< {r.flat_band}σ·√days), max {r.max_hold_days}d")


def book_stats(daily: pl.DataFrame, p: V3Settings) -> dict:
    return {**stats(daily, p.start_equity_usd), "avg_cash_usd": float(daily["cash_usd"].mean())}


def report(title: str, intro: list[str], st_rows: list[dict], daily: pl.DataFrame,
           trades: pl.DataFrame, extra: list[str]) -> list[str]:
    gross_r = daily["pnl"] + daily["cost"]
    held = trades["days_held"]
    return [title, "", *intro, "", "## Result", "", table(st_rows), "",
            f"Before costs: Sharpe {gross_r.mean() / gross_r.std() * 252 ** 0.5:.2f}. "
            f"Trades: {trades.height:,}; days held median {held.median():.0f}, mean "
            f"{held.mean():.1f}, max {held.max()}. Average invested: "
            f"{daily['gross'].mean():.0%} of equity.", "", *extra,
            *trade_summary(trades), "## Monthly", "", tbl(monthly(daily)), ""]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["fit", "test"])
    args = ap.parse_args()
    p = load_v3(CONFIG)
    ncfg, cfg = load_news_config(p.news_config)
    rd = cfg.paths.reports_dir / "news_arm"
    fit_path, frozen_path = rd / "book_v3_fit.json", rd / "book_v3_frozen.txt"

    if args.mode == "fit":
        years = ncfg.eval.periods["calibration"]
        df, days, px, spy = inputs(years)
        rows = []
        for r in grid(p):
            sig, _ = signals_for(df, r, p)
            daily, trades, _ = run_v3(days, sig, px, spy, r, p)
            rows.append({"rule": r.__dict__, "label": label(r), "trades": trades.height,
                         **book_stats(daily, p)})
        best = max(rows, key=lambda g: g["sharpe"] if g["sharpe"] is not None else -9e9)
        fit_path.write_text(json.dumps({"rule": best["rule"], "grid": rows,
                                        "trials": len(rows)}, indent=1, default=str),
                            encoding="utf-8")
        frozen_path.write_text(json.dumps(file_hashes(), indent=1), encoding="utf-8")
        r = ExitRule(**best["rule"])
        sig, _ = signals_for(df, r, p)
        daily, trades, k = run_v3(days, sig, px, spy, r, p)
        top = sorted(rows, key=lambda g: -(g["sharpe"] or -9e9))
        R = report(f"# News book v3: calibration {years[0]}-{years[1]}",
                   [f"In-sample: chosen from {len(rows)} exit rules on these years. "
                    f"Chosen: **{label(r)}**. At most {p.max_gross:.0%} invested, "
                    f"{p.max_name_weight:.0%} per name."],
                   [{k2: g[k2] for k2 in KEYS3} | {"": "calibration"}
                    for g in [book_stats(daily, p)]], daily, trades,
                   [f"Counts: {k.__dict__}.", "", "## Exit-rule grid (calibration)", "",
                    table([{"rule": g["label"], "trades": g["trades"], "sharpe": g["sharpe"],
                            "total_return": g["total_return"],
                            "max_drawdown": g["max_drawdown"]} for g in top]), ""])
        (rd / "book_v3_calibration.md").write_text("\n".join(R), encoding="utf-8")
        trades.write_csv(rd / "book_v3_calibration_trades.csv")
        daily.write_csv(rd / "book_v3_calibration_daily.csv")
        print("\n".join(R[:14]))
        print("\n".join(R[R.index("## Exit-rule grid (calibration)"):][:24]))
        return

    if json.loads(frozen_path.read_text(encoding="utf-8")) != file_hashes():
        raise SystemExit("frozen files changed since the fit; refit and report the change")
    fit = json.loads(fit_path.read_text(encoding="utf-8"))
    r = ExitRule(**fit["rule"])
    years = ncfg.eval.periods["post_cutoff"]
    df, days, px, spy = inputs(years)
    sig, _ = signals_for(df, r, p)
    daily, trades, k = run_v3(days, sig, px, spy, r, p)
    calib = next(g for g in fit["grid"] if g["rule"] == fit["rule"])
    bars = read_dataset(cfg.paths.data_dir, "news_bars")
    spyh = spy_hold(bars, cfg.universe.benchmark, days, p.start_equity_usd)
    R = report(f"# News book v3: ${p.start_equity_usd:,.0f}, {years[0]} (seen-after check)",
               ["**Not a clean out-of-sample test**: v3 was designed after the 2026 results of "
                "v1 and v2 were seen. Exit rule fit on 2016-2019 only, frozen, then run on "
                f"2026: **{label(r)}**. At most {p.max_gross:.0%} invested."],
               [{"book": "v3 2026", **{k2: book_stats(daily, p)[k2] for k2 in KEYS3}},
                {"book": "v3 calibration 2016-19", **{k2: calib[k2] for k2 in KEYS3}}],
               daily, trades,
               [f"Counts: {k.__dict__}.", "",
                f"SPY buy and hold, same days: end equity ${spyh['end_equity']:,.0f}, "
                f"total return {spyh['total_return']:.2%} (not hedged, fully invested).", ""])
    (rd / "book_v3_2026.md").write_text("\n".join(R), encoding="utf-8")
    trades.write_csv(rd / "book_v3_2026_trades.csv")
    daily.write_csv(rd / "book_v3_2026_daily.csv")
    print("\n".join(R[:40]))


if __name__ == "__main__":
    main()
