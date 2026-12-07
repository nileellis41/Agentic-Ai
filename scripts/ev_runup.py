"""Step C: pre-earnings implied-vol run-up (pre-registered: docs/event_vol_runup_prereg.md).

    uv run --env-file .env python scripts/ev_runup.py build   # pull bars, write runup_legs
    uv run python scripts/ev_runup.py fit                     # 2024 only; freeze the policy
    uv run python scripts/ev_runup.py test                    # 2026 once, if the gate passed

build stores prices only (no P&L). fit computes 2024 P&L for the 6 policies, picks one, writes
runup_fit.json, file hashes (runup_frozen.txt) and reports/event_vol/runup.md. test refuses
unless the hashes match and the 2024 gate passed, then scores 2026 once (runup_test.md).
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import statistics
from datetime import date, datetime, time, timedelta
from pathlib import Path

import polars as pl

from tc.checks.data_checks import md_table
from tc.config import require_env
from tc.data.alpaca_options import AlpacaOptionsClient
from tc.data.cache import DiskCache
from tc.data.store import write_parquet
from tc.eventvol import runup as ru
from tc.eventvol.config import EventVolConfig, RunupPolicy, load_event_vol
from tc.eventvol.costs import CostModel
from tc.eventvol.kpis import TradeResult, deflated_sharpe, kpis, moments
from tc.eventvol.panel import build_chain
from tc.eventvol.sessions import Sessions

CONFIG = Path("config/event_vol.yaml")
FROZEN_FILES = ["config/event_vol.yaml", "src/tc/eventvol/runup.py", "scripts/ev_runup.py",
                "src/tc/eventvol/costs.py"]
OPEN_T = time(9, 30)
CLOSE_T = time(16, 0)
STRICT_TRIALS = 262
EXPIRY_HORIZON_DAYS = 35
MAX_EXPIRIES = 3


def file_hashes() -> dict[str, str]:
    return {f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in FROZEN_FILES}


def paths(cfg) -> tuple[Path, Path]:
    return (Path(cfg.paths.data_dir) / "parquet" / "event_vol",
            Path(cfg.paths.reports_dir) / "event_vol")


# ------------------------------------------------------------------------------------ build


def date_predictable(sym: str, release: date, data_dir: Path, s: Sessions, tol: int
                     ) -> bool | None:
    """Last year's same-quarter release + 364 days within `tol` sessions of the actual date.
    Reads EDGAR filing dates only (no prices). None when no prior-year release is found."""
    p = data_dir / "parquet" / "news_earnings_hist" / f"{sym}.parquet"
    if not p.exists():
        return None
    target = release - timedelta(days=364)
    prior = [t.date() for t in pl.read_parquet(p)["acceptance_et"].to_list()
             if abs((t.date() - target).days) <= 30]
    if not prior:
        return None
    proj = min(prior, key=lambda d: abs((d - target).days)) + timedelta(days=364)
    a, z = sorted((proj, release))
    return s.count_between(a, z) <= tol


def build_event(row: dict, ev: EventVolConfig, s: Sessions, api: AlpacaOptionsClient,
                holdout: int) -> list[dict]:
    rc = ev.runup
    sym, x, r = row["symbol"], row["entry_date"], row["reaction_date"]
    base = {"symbol": sym, "year": row["year"], "exit_date": x, "reaction_date": r,
            "release_ts": row["release_ts"]}
    e0s = {n: s.back(x, n) for n in rc.entry_sessions}
    out: dict[int, dict] = {}
    for n, e0 in e0s.items():
        if e0.year == holdout:
            out[n] = {**base, "n": n, "entry_date": e0, "reason": "entry_in_holdout"}
        elif e0 < ev.sample.options_data_start:
            out[n] = {**base, "n": n, "entry_date": e0, "reason": "before_options_data"}
    valid = {n: e for n, e in e0s.items() if n not in out}
    if not valid:
        return list(out.values())
    a = min(valid.values())
    w0, w1 = ev.entry.window_start, ev.entry.window_end
    stock = api.stock_bars(sym, datetime.combine(a, OPEN_T), datetime.combine(x, CLOSE_T))
    spots = {}
    for n, e0 in valid.items():
        m = [b.close for b in stock if b.start_et.date() == e0
             and w0 <= b.start_et.time() < w1]
        if m:
            spots[n] = m[-1]
        else:
            out[n] = {**base, "n": n, "entry_date": e0, "reason": "no_stock_at_entry"}
    if not spots:
        return list(out.values())
    band = rc.atm_band_pct
    contracts = api.contracts(sym, r, r + timedelta(days=EXPIRY_HORIZON_DAYS),
                              min(spots.values()) * (1 - band), max(spots.values()) * (1 + band))
    exps = sorted({c.expiry for c in contracts if c.expiry >= r})[:MAX_EXPIRIES]
    if not exps:
        for n in spots:
            out[n] = {**base, "n": n, "entry_date": valid[n], "reason": "no_expiry_after_event"}
        return list(out.values())
    bars = api.option_bars([c.symbol for c in contracts if c.expiry in exps],
                           datetime.combine(a, OPEN_T), datetime.combine(x, CLOSE_T))
    chains = {e: build_chain(contracts, e, bars) for e in exps}
    by_exp = {e: [b for (_, _), bs in chains[e].items() for b in bs] for e in exps}
    for n in spots:
        e0 = valid[n]
        rec = {**base, "n": n, "entry_date": e0}
        exp = ru.listed_expiry(exps, by_exp, e0)
        if exp is None:
            out[n] = {**rec, "reason": "no_listed_expiry_at_entry"}
            continue
        q, why = ru.entry_quote(chains[exp], stock, e0, w0, w1, ev.liquidity.min_leg_volume,
                                ev.liquidity.min_leg_trades)
        if q is None:
            out[n] = {**rec, "expiry": exp, "reason": why}
            continue
        call, put = chains[exp].get((q.strike, "call"), []), chains[exp].get((q.strike, "put"), [])
        marks = [ru.Mark(q.asof, q.spot, q.call, q.put)]
        missing = False
        for d in [d for d in s.days if e0 < d <= x]:
            m = ru.close_mark(call, put, stock, d, w0, w1, rc.max_exit_stale_min)
            if m is None:
                missing = True
                break
            marks.append(m)
        reason = None
        if missing:
            reason = "no_stock_mark_in_window"
        elif ru.split_in_window(marks, rc.max_split_jump):
            reason = "split_in_window"
        elif marks[-1].call is None or marks[-1].put is None:
            reason = "no_exit_price"
        out[n] = {**rec, "expiry": exp, "event_expiry": exp == exps[0], "strike": q.strike,
                  "entry_call_volume": q.call_volume, "entry_put_volume": q.put_volume,
                  "reason": reason,
                  "marks": [{"asof": m.asof, "spot": m.spot, "call": m.call, "put": m.put}
                            for m in marks]}
    return list(out.values())


def cmd_build(ev: EventVolConfig, cfg) -> None:
    env = require_env("ALPACA_API_KEY", "ALPACA_SECRET_KEY")
    api = AlpacaOptionsClient.build(ev.alpaca, DiskCache(Path(cfg.paths.cache_dir)),
                                    env["ALPACA_API_KEY"], env["ALPACA_SECRET_KEY"],
                                    cfg.holdout_year)
    dd, rep = paths(cfg)
    s = Sessions(ev.nyse_holidays, date(2023, 6, 1), date(2027, 3, 31))
    years = ev.sample.train_years + ev.sample.test_years
    events = (pl.read_parquet(dd / "events.parquet")
              .filter(pl.col("entry_date").is_not_null() & pl.col("reaction_date").is_not_null()
                      & pl.col("year").is_in(years))
              .unique(["symbol", "entry_date"], keep="first").sort("symbol", "entry_date"))
    rows = []
    for i, row in enumerate(events.iter_rows(named=True)):
        try:
            legs = build_event(row, ev, s, api, cfg.holdout_year)
        except Exception as exc:  # recorded and counted (rule 6)
            print(f"{row['symbol']} {row['entry_date']}: FAILED {type(exc).__name__}: {exc}")
            legs = [{"symbol": row["symbol"], "year": row["year"], "exit_date": row["entry_date"],
                     "n": n, "reason": f"error:{type(exc).__name__}"}
                    for n in ev.runup.entry_sessions]
        pred = date_predictable(row["symbol"], row["release_ts"].date(),
                                Path(cfg.paths.data_dir), s, ev.runup.date_check_sessions)
        for leg in legs:
            leg["date_predictable"] = pred
        rows += legs
        if (i + 1) % 25 == 0:
            print(f"{i + 1}/{events.height} events, network {api.fetcher.stats}")
    df = pl.DataFrame(rows, infer_schema_length=None)
    write_parquet(df, dd / "runup_legs.parquet")
    print(f"wrote {dd / 'runup_legs.parquet'} ({df.height} rows)")


# ------------------------------------------------------------------------- fit / test


def load_legs(dd: Path) -> pl.DataFrame:
    return pl.read_parquet(dd / "runup_legs.parquet")


def to_leg(row: dict) -> ru.RunupLeg:
    return ru.RunupLeg(row["strike"], row["expiry"],
                       [ru.Mark(m["asof"], m["spot"], m["call"], m["put"])
                        for m in row["marks"]])


def run_policy(df: pl.DataFrame, year: int, pol: RunupPolicy, cm: CostModel,
               ev: EventVolConfig) -> tuple[list[TradeResult], list[dict]]:
    rc = ev.runup
    res, detail = [], []
    rows = df.filter((pl.col("year") == year) & (pl.col("n") == pol.entry_sessions)
                     & pl.col("reason").is_null())
    for row in rows.iter_rows(named=True):
        p = ru.trade_pnl(to_leg(row), pol.hedge == "daily", cm, rc.premium_per_trade,
                         rc.hedge_cost_bp)
        if p is None:
            continue
        ts = datetime.combine(row["entry_date"], CLOSE_T)
        res.append(TradeResult(ts, row["symbol"], 1, p.ret, p.net))
        detail.append({"symbol": row["symbol"], "entry_date": row["entry_date"],
                       "exit_date": row["exit_date"], "n": pol.entry_sessions,
                       "hedge": pol.hedge, "ret": p.ret, "option_net": p.option_net,
                       "hedge_pnl": p.hedge_pnl, "hedge_cost": p.hedge_cost})
    return res, detail


def iv_ramp(df: pl.DataFrame, year: int) -> pl.DataFrame:
    """Straddle-implied vol at entry and at exit for the same contracts (vol points)."""
    out = []
    for row in df.filter((pl.col("year") == year) & pl.col("reason").is_null()).iter_rows(
            named=True):
        leg = to_leg(row)
        e, x = leg.entry, leg.exit
        ive = ru.straddle_iv(e.call, e.put, leg.strike, e.spot, leg.expiry, e.asof)
        ivx = ru.straddle_iv(x.call, x.put, leg.strike, x.spot, leg.expiry, x.asof)
        if ive is not None and ivx is not None:
            out.append({"n": row["n"], "iv_entry": ive, "iv_exit": ivx,
                        "d_iv_pts": 100 * (ivx - ive),
                        "spot_move": abs(math.log(x.spot / e.spot))})
    d = pl.DataFrame(out)
    return (d.group_by("n").agg(
        events=pl.len(), iv_entry=(100 * pl.col("iv_entry").mean()).round(1),
        iv_exit=(100 * pl.col("iv_exit").mean()).round(1),
        mean_d_iv_pts=pl.col("d_iv_pts").mean().round(2),
        median_d_iv_pts=pl.col("d_iv_pts").median().round(2),
        t_stat=(pl.col("d_iv_pts").mean() / (pl.col("d_iv_pts").std() / pl.len().sqrt())
                ).round(2),
        share_up=(pl.col("d_iv_pts") > 0).mean().round(3),
        mean_abs_spot_move=pl.col("spot_move").mean().round(4)).sort("n"))


def sr0_for(trial_srs: list[float], n_trials: int) -> float:
    from statistics import NormalDist
    nd = NormalDist()
    g = 0.5772156649
    return math.sqrt(statistics.pvariance(trial_srs)) * (
        (1 - g) * nd.inv_cdf(1 - 1 / n_trials) + g * nd.inv_cdf(1 - 1 / (n_trials * math.e)))


def dsr_strict(sr: float, n_obs: int, skew: float, kurt: float, trial_srs: list[float]
               ) -> float | None:
    from statistics import NormalDist
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    if n_obs < 3 or denom <= 0 or len(trial_srs) < 2:
        return None
    return NormalDist().cdf((sr - sr0_for(trial_srs, STRICT_TRIALS)) * math.sqrt(n_obs - 1)
                            / math.sqrt(denom))


def policies(ev: EventVolConfig) -> list[RunupPolicy]:
    return [RunupPolicy(entry_sessions=n, hedge=h)
            for n, h in itertools.product(ev.runup.entry_sessions, ev.runup.hedges)]


def cost_models(ev: EventVolConfig) -> dict[float, CostModel]:
    tr = ev.trading
    return {h: CostModel(h, tr.min_half_spread, tr.commission_per_contract) for h in tr.cost_grid}


def score_rows(df: pl.DataFrame, year: int, pols: dict[str, RunupPolicy], ev: EventVolConfig,
               trial_srs: list[float]) -> tuple[list[dict], list[dict]]:
    rows, details = [], []
    n_events = df.filter(pl.col("year") == year).select("symbol", "exit_date").unique().height
    for name, pol in pols.items():
        for h, cm in cost_models(ev).items():
            res, det = run_policy(df, year, pol, cm, ev)
            kp = kpis(res, n_events)
            rets = [x.ret for x in res]
            sk, ku = moments(rets) if len(rets) > 2 else (0.0, 3.0)
            dsr = dsr6 = None
            if name == "fitted" and kp["sharpe"] is not None:
                dsr6 = deflated_sharpe(kp["sharpe"], len(rets), sk, ku, trial_srs)
                dsr = dsr_strict(kp["sharpe"], len(rets), sk, ku, trial_srs)
            t = (kp["mean_ret"] / (statistics.stdev(rets) / math.sqrt(len(rets)))
                 if len(rets) > 2 and statistics.stdev(rets) > 0 else None)
            rows.append({"policy": name, "label": f"N={pol.entry_sessions},{pol.hedge}",
                         "year": year, "cost": h, **kp, "t_stat": t, "dsr_6": dsr6,
                         f"dsr_{STRICT_TRIALS}": dsr})
            if h == ev.trading.base_cost:
                details += [{"policy": name, "year": year, **d} for d in det]
    return rows, details


def coverage(df: pl.DataFrame) -> pl.DataFrame:
    return (df.with_columns(pl.col("reason").fill_null("ok"))
            .group_by("year", "n", "reason").len().sort("year", "n", "len",
                                                         descending=[False, False, True]))


def cmd_fit(ev: EventVolConfig, cfg) -> None:
    dd, rep = paths(cfg)
    df = load_legs(dd)
    tr, rc = ev.trading, ev.runup
    base = cost_models(ev)[tr.base_cost]
    trials = []
    for pol in policies(ev):
        res, _ = run_policy(df, 2024, pol, base, ev)
        trials.append((pol, kpis(res, 0)))
    eligible = [t for t in trials if t[1]["trades"] >= rc.fit_min_trades]
    if not eligible:
        raise SystemExit("no policy has enough 2024 trades")
    best, best_kp = max(eligible, key=lambda t: t[1]["mean_ret"])
    trial_srs = [t[1]["sharpe"] for t in trials if t[1]["sharpe"] is not None]
    gate = best_kp["mean_ret"] > 0
    fit = {"fitted_policy": best.model_dump(), "default_policy": rc.default_policy.model_dump(),
           "n_policies_tried": len(trials), "base_cost": tr.base_cost,
           "train_2024_kpis": best_kp, "trial_sharpes": trial_srs,
           "gate_mean_ret_gt_0_at_base_cost": gate,
           "trials": [{"policy": p.model_dump(), "trades": k["trades"], "mean_ret": k["mean_ret"],
                       "sharpe": k["sharpe"]} for p, k in trials]}
    rep.mkdir(parents=True, exist_ok=True)
    (rep / "runup_fit.json").write_text(json.dumps(fit, indent=2, default=str), encoding="utf-8")
    (rep / "runup_frozen.txt").write_text(json.dumps(file_hashes(), indent=1), encoding="utf-8")
    pols = {"fitted": best, "default": rc.default_policy}
    rows, details = score_rows(df, 2024, pols, ev, trial_srs)
    # every policy at every cost on 2024 (all of these are fit-sample numbers)
    all_rows = []
    for pol in policies(ev):
        for h, cm in cost_models(ev).items():
            res, _ = run_policy(df, 2024, pol, cm, ev)
            all_rows.append({"label": f"N={pol.entry_sessions},{pol.hedge}", "cost": h,
                             "mean_ret": kpis(res, 0)["mean_ret"], "trades": len(res)})
    write_parquet(pl.DataFrame(details, infer_schema_length=None), dd / "runup_trades_2024.parquet")
    write_report(rep / "runup.md", ev, df, pl.DataFrame(rows, infer_schema_length=None),
                 pl.DataFrame(all_rows), pl.DataFrame(details, infer_schema_length=None), fit,
                 2024)
    print(f"fitted {best} 2024 mean_ret {best_kp['mean_ret']:.4f}; gate "
          f"{'PASSED' if gate else 'FAILED (2026 stays untouched)'}; wrote {rep / 'runup.md'}")


def cmd_test(ev: EventVolConfig, cfg) -> None:
    dd, rep = paths(cfg)
    fit_p, frz = rep / "runup_fit.json", rep / "runup_frozen.txt"
    if not fit_p.exists() or not frz.exists():
        raise SystemExit("run fit first")
    if json.loads(frz.read_text(encoding="utf-8")) != file_hashes():
        raise SystemExit("frozen files changed since the fit; refusing to score 2026")
    fit = json.loads(fit_p.read_text(encoding="utf-8"))
    if not fit["gate_mean_ret_gt_0_at_base_cost"]:
        raise SystemExit("2024 gate failed: 2026 stays untouched (pre-registered)")
    if (rep / "runup_test.md").exists():
        raise SystemExit("2026 already scored once (runup_test.md exists)")
    df = load_legs(dd)
    pols = {"fitted": RunupPolicy(**fit["fitted_policy"]),
            "default": RunupPolicy(**fit["default_policy"])}
    rows, details = score_rows(df, 2026, pols, ev, fit["trial_sharpes"])
    write_parquet(pl.DataFrame(details, infer_schema_length=None), dd / "runup_trades_2026.parquet")
    write_report(rep / "runup_test.md", ev, df, pl.DataFrame(rows, infer_schema_length=None),
                 None, pl.DataFrame(details, infer_schema_length=None), fit, 2026)
    print(f"wrote {rep / 'runup_test.md'}")


def write_report(path: Path, ev: EventVolConfig, df: pl.DataFrame, res: pl.DataFrame,
                 all_pols: pl.DataFrame | None, details: pl.DataFrame, fit: dict,
                 year: int) -> None:
    r4 = lambda d: d.with_columns(pl.col(pl.Float64).round(4))  # noqa: E731
    base = ev.trading.base_cost
    cols = ["policy", "label", "year", "cost", "trades", "share_traded", "mean_ret", "t_stat",
            "hit_rate", "sharpe", "total_pnl", "max_drawdown", "worst", "dsr_6",
            f"dsr_{STRICT_TRIALS}"]
    main = r4(res.filter(pl.col("cost") == base).select(cols))
    grid = r4(res.pivot(on="cost", index=["policy", "label"], values="mean_ret"))
    split = (details.group_by("policy").agg(
        trades=pl.len(), option_net=pl.col("option_net").mean().round(2),
        hedge_pnl=pl.col("hedge_pnl").mean().round(2),
        hedge_cost=pl.col("hedge_cost").mean().round(2)) if details.height else pl.DataFrame())
    pred = (df.filter(pl.col("year") == year).select("symbol", "exit_date", "date_predictable")
            .unique().group_by("date_predictable").len().sort("date_predictable"))
    parts = [
        f"# Step C: pre-earnings implied-vol run-up, {year}"
        + (" (fit sample)" if year == 2024 else " (test, scored once)"), "",
        "Pre-registered in `docs/event_vol_runup_prereg.md` before any run-up data. Long ATM "
        "straddle on the event expiry, bought N sessions before the last pre-release close and "
        "sold at that close; optional daily delta hedge. $"
        f"{ev.runup.premium_per_trade:,.0f} premium per trade; returns are net P&L / premium. "
        f"Gate for 2026: fitted 2024 mean return > 0 at {base:.1%} per leg: "
        f"**{'passed' if fit['gate_mean_ret_gt_0_at_base_cost'] else 'failed'}**.", "",
        "## Coverage (rows = event x N; `ok` = traded if the policy uses that N)", "",
        md_table(coverage(df.filter(pl.col("year") == year))), "",
        "Release date predictable from last year's date (+364 days, within "
        f"{ev.runup.date_check_sessions} sessions):", "", md_table(pred), "",
        "## The run-up: straddle-implied vol of the held contracts, entry vs exit", "",
        md_table(iv_ramp(df, year)), "",
        f"## Results at {base:.1%} per leg", "", md_table(main), "",
        "## Cost grid: mean return per trade", "", md_table(grid), "",
    ]
    if all_pols is not None:
        parts += ["## All 6 policies, 2024 (fit sample): mean return per trade", "",
                  md_table(r4(all_pols.pivot(on="cost", index="label", values="mean_ret"))), ""]
    if split.height:
        parts += [f"## P&L split per trade at {base:.1%} (dollars)", "", md_table(split), ""]
    parts += ["## Frozen fit", "", "```json",
              json.dumps({k: v for k, v in fit.items() if k != "trials"}, indent=2, default=str),
              "```", ""]
    path.write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "fit", "test"])
    args = ap.parse_args()
    ev, cfg = load_event_vol(CONFIG)
    {"build": cmd_build, "fit": cmd_fit, "test": cmd_test}[args.cmd](ev, cfg)


if __name__ == "__main__":
    main()
