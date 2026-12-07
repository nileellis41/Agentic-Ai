"""Step B: pick an option structure per event from the move forecast, fit the policy on 2024,
freeze it, then score 2026 once.

    uv run python scripts/ev_structures.py

Writes reports/event_vol/structures.md, structures_fit.json (frozen before the 2026 scoring)
and data/parquet/event_vol/structure_trades.parquet.
"""

from __future__ import annotations

import itertools
import json
from datetime import date, datetime, time
from pathlib import Path

import polars as pl

from tc.checks.data_checks import md_table
from tc.data.store import write_parquet
from tc.eventvol import forecast as fc
from tc.eventvol import structures as stx
from tc.eventvol.config import EventVolConfig, Policy, load_event_vol
from tc.eventvol.costs import CostModel
from tc.eventvol.kpis import TradeResult, deflated_sharpe, kpis, moments
from tc.eventvol.sessions import Sessions

QS = ("q10", "q25", "q50", "q75", "q90")


def calibrate_scale(moves_2024: pl.DataFrame, grid: list[float]) -> float:
    """One multiplier on all forecast quantiles, chosen by total pinball loss on 2024."""
    y = moves_2024["abs_move"].to_numpy()
    best = None
    for k in grid:
        loss = sum(fc.pinball(y, k * moves_2024[f"ml_{q}"].to_numpy(), int(q[1:]) / 100)
                   for q in QS)
        if best is None or loss < best[1]:
            best = (k, loss)
    return best[0]


def diff_var_day(row: dict) -> float:
    """Market-implied post-event diffusion (T2/T3 split) when positive, else pre-event RV."""
    if row.get("iv_t3") and row.get("n3") and row["n3"] > row["n2"]:
        d = (row["iv_t3"] ** 2 * row["t3_years"] - row["iv_t2"] ** 2 * row["t2_years"]) / (
            row["n3"] - row["n2"])
        if d > 0:
            return d
    return row["rv_daily_var"] or (row["iv_t2"] ** 2 / 252)


def build_structures(row: dict, chain: pl.DataFrame, s: Sessions, ev: EventVolConfig
                     ) -> list[stx.Structure]:
    sc = ev.structures
    r = row["reaction_date"]
    ok = chain.filter(pl.col("entry_px").is_not_null()
                      & (pl.col("entry_px") > 0)
                      & (pl.col("entry_stale_min").abs() <= sc.max_entry_stale_min)
                      & (pl.col("entry_trades") >= sc.min_entry_trades))
    legs: dict[tuple[str, float, str], dict] = {
        (x["tenor"], x["strike"], x["right"]): x for x in ok.iter_rows(named=True)}

    def leg(tenor: str, strike: float, right: str, qty: int) -> stx.Leg | None:
        x = legs.get((tenor, strike, right))
        if x is None:
            return None
        exp: date = x["expiry"]
        t_rem = (datetime.combine(exp, time(16)) - datetime.combine(r, time(16))
                 ).total_seconds() / (86400 * 365)
        return stx.Leg(tenor, strike, right, qty, x["entry_px"], x["exit_open15"],
                       x["exit_close"], exp == r, t_rem, s.count_between(r, exp))

    def nearest(tenor: str, right: str, target: float) -> float | None:
        ks = [k for (t, k, rt) in legs if t == tenor and rt == right]
        return min(ks, key=lambda k: abs(k - target)) if ks else None

    spot, k0, m = row["spot"], row["atm_strike"], row["implied_move_straddle"]
    out: list[stx.Structure] = []

    def add(name: str, spec: list[tuple[str, float | None, str, int]], short_vol: bool) -> None:
        if any(k is None for _, k, _, _ in spec):
            return
        if len({(t, k, rt) for t, k, rt, _ in spec}) < len(spec):
            return  # a wing collapsed onto another strike
        ls = [leg(t, k, rt, q) for t, k, rt, q in spec]
        if all(x is not None for x in ls):
            out.append(stx.Structure(name, tuple(ls), short_vol))

    add("long_straddle", [("T2", k0, "call", 1), ("T2", k0, "put", 1)], False)
    add("short_straddle", [("T2", k0, "call", -1), ("T2", k0, "put", -1)], True)
    for w in sc.ifly_wings:
        add(f"short_ifly_{w}", [("T2", k0, "call", -1), ("T2", k0, "put", -1),
                                ("T2", nearest("T2", "call", k0 * (1 + w * m)), "call", 1),
                                ("T2", nearest("T2", "put", k0 * (1 - w * m)), "put", 1)], True)
    a, z = sc.condor_short, sc.condor_long
    add("short_condor", [("T2", nearest("T2", "call", spot * (1 + a * m)), "call", -1),
                         ("T2", nearest("T2", "put", spot * (1 - a * m)), "put", -1),
                         ("T2", nearest("T2", "call", spot * (1 + z * m)), "call", 1),
                         ("T2", nearest("T2", "put", spot * (1 - z * m)), "put", 1)], True)
    g = sc.strangle
    add("long_strangle", [("T2", nearest("T2", "call", spot * (1 + g * m)), "call", 1),
                          ("T2", nearest("T2", "put", spot * (1 - g * m)), "put", 1)], False)
    add("calendar", [("T2", k0, "call", -1), ("T2", k0, "put", -1),
                     ("T3", nearest("T3", "call", k0), "call", 1),
                     ("T3", nearest("T3", "put", k0), "put", 1)], True)
    return out


def choose(cands: list[dict], pol: Policy, vix: float, rich: float) -> dict | None:
    if vix is None or vix < pol.vix_min:
        return None
    ok = [c for c in cands
          if c[f"pnl_{pol.exit}"] is not None
          and c["score"] >= pol.min_score and c["score"] > 0
          and (pol.allow_naked or c["structure"] != "short_straddle")
          and (not c["short_vol"] or rich >= pol.rich_min)
          and (c["short_vol"] or rich <= 1.0)]
    return max(ok, key=lambda c: c["score"]) if ok else None


def run_policy(events: list[dict], pol: Policy, cost_key: str, budget: float
               ) -> list[TradeResult]:
    out = []
    for e in events:
        c = choose(e["cands"], pol, e["vix"], e["rich"])
        if c is None:
            continue
        units = budget / c["risk"]
        pnl = c[f"pnl_{pol.exit}"][cost_key] * units
        out.append(TradeResult(e["entry_ts"], e["symbol"], -1 if c["short_vol"] else 1,
                               pnl / budget, pnl))
    return out


def main() -> None:
    ev, cfg = load_event_vol(Path("config/event_vol.yaml"))
    sc, tr = ev.structures, ev.trading
    dd = Path(cfg.paths.data_dir) / "parquet" / "event_vol"
    rep = Path(cfg.paths.reports_dir) / "event_vol"
    panel = pl.read_parquet(dd / "events.parquet").filter(pl.col("exclude_reason").is_null())
    chain = pl.read_parquet(dd / "chain.parquet")
    fcs = pl.read_parquet(dd / "move_forecasts.parquet")
    k = calibrate_scale(fcs.filter(pl.col("entry_date").dt.year() == 2024),
                        sc.calibration_scale_grid)
    s = Sessions(ev.nyse_holidays, date(2023, 6, 1), date(2027, 3, 31))
    base = CostModel(tr.base_cost, tr.min_half_spread, tr.commission_per_contract)
    costs = {f"{h}": CostModel(h, tr.min_half_spread, tr.commission_per_contract)
             for h in tr.cost_grid}
    j = panel.join(fcs.select("symbol", "entry_date", *[f"ml_{q}" for q in QS], "ml_mean"),
                   on=["symbol", "entry_date"], how="inner")
    chains = {key: g for key, g in chain.group_by("symbol", "entry_date")}
    events: dict[int, list[dict]] = {2024: [], 2026: []}
    menu_rows = []
    for row in j.iter_rows(named=True):
        ch = chains.get((row["symbol"], row["entry_date"]))
        if ch is None:
            continue
        moves = stx.abs_move_samples(*[k * row[f"ml_{q}"] for q in QS])
        dv = diff_var_day(row)
        cands = []
        for st in build_structures(row, ch, s, ev):
            v = stx.value(st, row["spot"], moves, dv, base)
            cands.append({"structure": st.name, "short_vol": st.short_vol, "ev": v.ev,
                          "risk": v.risk, "score": v.score,
                          "pnl_close": _pnls(st, "close", costs),
                          "pnl_open15": _pnls(st, "open15", costs)})
            menu_rows.append({"year": row["year"], "structure": st.name, "score": v.score,
                              "realized_ret_close": (cands[-1]["pnl_close"] or {}).get(
                                  f"{tr.base_cost}", None) and
                              cands[-1]["pnl_close"][f"{tr.base_cost}"] / v.risk})
        forecast_mean = k * row["ml_mean"]
        events[row["year"]].append({
            "symbol": row["symbol"], "entry_ts": row["entry_ts"], "vix": row["vix"],
            "rich": row["implied_move_straddle"] / forecast_mean if forecast_mean else 0.0,
            "cands": cands})

    # ---- fit the policy on 2024 at the base cost, freeze it ----
    g = sc.policy_grid
    trials = []
    for ms, vm, rm, ex, nk in itertools.product(g.min_score, g.vix_min, g.rich_min, g.exit,
                                                g.allow_naked):
        pol = Policy(min_score=ms, vix_min=vm, rich_min=rm, exit=ex, allow_naked=nk)
        res = run_policy(events[2024], pol, f"{tr.base_cost}", sc.risk_budget)
        kp = kpis(res, len(events[2024]))
        trials.append((pol, kp))
    eligible = [t for t in trials if t[1]["trades"] >= sc.fit_min_trades]
    best_pol, best_kp = max(eligible, key=lambda t: t[1]["total_pnl"])
    frozen = {"calibration_scale": k, "fitted_policy": best_pol.model_dump(),
              "default_policy": sc.default_policy.model_dump(),
              "n_policies_tried": len(trials), "train_2024_kpis": best_kp}
    rep.mkdir(parents=True, exist_ok=True)
    (rep / "structures_fit.json").write_text(json.dumps(frozen, indent=2, default=str),
                                             encoding="utf-8")

    # ---- score: 2024 (fit) and 2026 (test, once) ----
    rows, trade_rows = [], []
    trial_srs = [t[1]["sharpe"] for t in trials if t[1]["sharpe"] is not None]
    for name, pol in (("fitted", best_pol), ("default", sc.default_policy)):
        for yr in (2024, 2026):
            for h in tr.cost_grid:
                res = run_policy(events[yr], pol, f"{h}", sc.risk_budget)
                kp = kpis(res, len(events[yr]))
                rets = [x.ret for x in res]
                sk, ku = moments(rets) if len(rets) > 2 else (0.0, 3.0)
                dsr = (deflated_sharpe(kp["sharpe"], len(rets), sk, ku, trial_srs)
                       if kp["sharpe"] is not None and name == "fitted" else None)
                rows.append({"policy": name, "year": yr, "cost": h, **kp, "dsr": dsr})
                if h == tr.base_cost:
                    for e in events[yr]:
                        c = choose(e["cands"], pol, e["vix"], e["rich"])
                        if c is not None:
                            trade_rows.append({"policy": name, "year": yr, "symbol": e["symbol"],
                                               "entry_ts": e["entry_ts"],
                                               "structure": c["structure"],
                                               "score": c["score"],
                                               "ret": c[f"pnl_{pol.exit}"][f"{h}"] / c["risk"]})
    res_df = pl.DataFrame(rows, infer_schema_length=None)
    trades = pl.DataFrame(trade_rows, infer_schema_length=None)
    write_parquet(trades, dd / "structure_trades.parquet")
    menu = pl.DataFrame(menu_rows, infer_schema_length=None)
    report(rep, res_df, trades, menu, frozen, events, ev)
    print(f"wrote {rep / 'structures.md'}")


def _pnls(st: stx.Structure, exit_: str, costs: dict[str, CostModel]) -> dict | None:
    out = {}
    for key, cm in costs.items():
        v = stx.realized_pnl(st, exit_, cm)
        if v is None:
            return None
        out[key] = v
    return out


def report(rep: Path, res: pl.DataFrame, trades: pl.DataFrame, menu: pl.DataFrame, frozen: dict,
           events: dict, ev: EventVolConfig) -> None:
    tr = ev.trading
    r4 = lambda df: df.with_columns(pl.col(pl.Float64).round(4))  # noqa: E731
    cols = ["policy", "year", "cost", "trades", "share_traded", "long", "short", "mean_ret",
            "hit_rate", "sharpe", "sortino", "total_pnl", "max_drawdown", "worst", "dsr"]
    main_tbl = r4(res.filter(pl.col("cost") == tr.base_cost).select(cols)
                  .sort("policy", "year"))
    grid = r4(res.pivot(on="cost", index=["policy", "year"], values="mean_ret")
              .sort("policy", "year"))
    mix = (trades.filter(pl.col("policy") == "fitted").group_by("year", "structure")
           .agg(n=pl.len(), mean_ret=pl.col("ret").mean().round(3)).sort("year", "structure"))
    # menu: per structure, does the model's score rank realized returns? (2024 only shown)
    m24 = menu.filter((pl.col("year") == 2024) & pl.col("realized_ret_close").is_not_null())
    menu_tbl = (m24.group_by("structure").agg(
        n=pl.len(), mean_score=pl.col("score").mean().round(3),
        mean_realized=pl.col("realized_ret_close").mean().round(3),
        score_corr=pl.corr("score", "realized_ret_close").round(3)).sort("structure"))
    avail = pl.DataFrame([{"year": y, "events_with_chain": len(v),
                           "with_any_candidate": sum(bool(e["cands"]) for e in v)}
                          for y, v in events.items()])
    rep.joinpath("structures.md").write_text("\n".join([
        "# Step B: structure choice", "",
        "Each event: build long straddle, short straddle, short iron fly (wings "
        f"{ev.structures.ifly_wings} implied moves), short condor, long strangle and a T2/T3 "
        "calendar from the chain snapshot; value each under the calibrated move forecast "
        f"(scale {frozen['calibration_scale']}); pick the best expected value per dollar of risk "
        "subject to the policy. Policy fit on 2024 at "
        f"{tr.base_cost:.1%} per leg over {frozen['n_policies_tried']} combinations, frozen in "
        "`structures_fit.json`, then 2026 scored once. Returns are P&L per dollar of risk "
        f"(${ev.structures.risk_budget:,.0f} per trade). DSR uses every policy tried.", "",
        "## Coverage", "", md_table(avail), "",
        f"## Results at {tr.base_cost:.1%} per leg", "", md_table(main_tbl), "",
        "## Cost grid: mean return per trade", "", md_table(grid), "",
        "## Fitted policy: structures chosen", "", md_table(mix), "",
        "## 2024 menu check: does the score rank realized return? (close exit, base cost)", "",
        md_table(menu_tbl), "",
        "## Frozen fit", "", "```json", json.dumps(frozen, indent=2, default=str), "```", "",
    ]), encoding="utf-8")


if __name__ == "__main__":
    main()
