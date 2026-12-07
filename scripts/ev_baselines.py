"""Event-vol Phase 2: baselines fit on 2024, scored on 2026, across the cost grid.

    uv run python scripts/ev_baselines.py

Writes reports/event_vol/baselines.md, reports/event_vol/baseline_fits.json (frozen before any
test P&L is computed) and data/parquet/event_vol/baseline_trades.parquet.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import polars as pl

from tc.checks.data_checks import md_table
from tc.data.store import write_parquet
from tc.eventvol import baselines as bl
from tc.eventvol.config import load_event_vol
from tc.eventvol.costs import CostModel
from tc.eventvol.kpis import kpis

KPI_COLS = ["trades", "share_traded", "long", "short", "mean_ret", "hit_rate", "avg_win",
            "avg_loss", "sharpe", "sortino", "total_pnl", "max_drawdown", "worst"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=Path("config/event_vol.yaml"))
    args = ap.parse_args()
    ev, cfg = load_event_vol(args.config)
    tr = ev.trading
    data_dir, rep_dir = Path(cfg.paths.data_dir), Path(cfg.paths.reports_dir) / "event_vol"
    panel = bl.add_derived(pl.read_parquet(data_dir / "parquet" / "event_vol" / "events.parquet"),
                           ev.baselines.hist_rule.hist_column)

    def cm(h: float) -> CostModel:
        return CostModel(h, tr.min_half_spread, tr.commission_per_contract)

    fits: dict = {}
    signals: dict[tuple[str, str], tuple[list[int], list[int]]] = {}  # (exit, strat) -> sides
    samples: dict[str, tuple[pl.DataFrame, pl.DataFrame]] = {}
    clf_rows = []
    # ---- 1. fit everything on train only, freeze, then build test signals ----
    for exit_ in tr.exits:
        d = bl.tradable(panel, exit_).sort("entry_ts", "symbol")
        train = d.filter(pl.col("year").is_in(ev.sample.train_years))
        test = d.filter(pl.col("year").is_in(ev.sample.test_years))
        samples[exit_] = (train, test)
        base = cm(tr.base_cost)
        signals[(exit_, "always_short")] = (bl.always(-1)(train), bl.always(-1)(test))
        signals[(exit_, "always_long")] = (bl.always(1)(train), bl.always(1)(test))
        f = bl.fit_hist_rule(train, ev, exit_, base)
        rule = bl.hist_rule(f.params["k"], f.params["m"], ev.baselines.hist_rule.hist_column)
        fits[f"{exit_}/hist_rule"] = vars(f)
        signals[(exit_, "hist_rule")] = (rule(train), rule(test))
        for kind in ("logistic", "lgbm"):
            oof = bl.oof_probs(train, kind, ev)
            th = bl.fit_thresholds(train, oof, ev, exit_, base)
            fits[f"{exit_}/{kind}"] = vars(th)
            u, lo = th.params["upper"], th.params["lower"]
            model = bl.ProbModel(kind, ev).fit(train)
            p_fixed = model.predict(test)
            p_wf = bl.walk_forward_probs(train, test, kind, ev)
            signals[(exit_, kind)] = (bl.prob_signal(oof, u, lo), bl.prob_signal(p_fixed, u, lo))
            signals[(exit_, f"{kind}_wf")] = (bl.prob_signal(oof, u, lo),
                                              bl.prob_signal(p_wf, u, lo))
            for tag, probs, frame in (("train_oof", oof, train), ("test_fixed", p_fixed, test),
                                      ("test_wf", p_wf, test)):
                clf_rows.append({"exit": exit_, "model": kind, "split": tag,
                                 **classification(frame, probs, ev.baselines.model.target
                                                  .replace("close", exit_))})
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "baseline_fits.json").write_text(json.dumps(fits, indent=2), encoding="utf-8")

    # ---- 2. score ----
    rows, trade_rows = [], []
    for (exit_, strat), (s_tr, s_te) in signals.items():
        train, test = samples[exit_]
        for h in tr.cost_grid:
            for split, frame, sides in (("train_2024", train, s_tr), ("test_2026", test, s_te)):
                res = bl.trade_results(frame, sides, exit_, cm(h), tr.premium_per_trade)
                rows.append({"exit": exit_, "strategy": strat, "cost": h, "split": split,
                             **kpis(res, frame.height)})
                if h == tr.base_cost:
                    trade_rows += [{"exit": exit_, "strategy": strat, "split": split,
                                    "entry_ts": t.entry_ts, "symbol": t.symbol, "side": t.side,
                                    "ret": t.ret, "pnl": t.pnl} for t in res]
    res_df = pl.DataFrame(rows, infer_schema_length=None)
    trades = pl.DataFrame(trade_rows, infer_schema_length=None)
    write_parquet(trades, data_dir / "parquet" / "event_vol" / "baseline_trades.parquet")
    (rep_dir / "baselines.md").write_text(
        report(res_df, trades, panel, samples, fits, pl.DataFrame(clf_rows), ev),
        encoding="utf-8")
    print(f"wrote {rep_dir / 'baselines.md'}")


def classification(df: pl.DataFrame, probs: list[float | None], target: str) -> dict:
    from sklearn.metrics import roc_auc_score
    y = df[target].cast(pl.Int8).to_list()
    pairs = [(p, t) for p, t in zip(probs, y, strict=True) if p is not None and t is not None]
    if len(pairs) < 10 or len({t for _, t in pairs}) < 2:
        return {"n": len(pairs), "base_rate": None, "auc": None, "brier": None,
                "brier_base": None}
    p = np.array([a for a, _ in pairs])
    t = np.array([b for _, b in pairs])
    return {"n": len(pairs), "base_rate": float(t.mean()), "auc": float(roc_auc_score(t, p)),
            "brier": float(np.mean((p - t) ** 2)),
            "brier_base": float(np.mean((t.mean() - t) ** 2))}


def report(res: pl.DataFrame, trades: pl.DataFrame, panel: pl.DataFrame, samples, fits,
           clf: pl.DataFrame, ev) -> str:
    tr = ev.trading
    r = res.with_columns(pl.col(pl.Float64).round(4))
    main_tbl = (r.filter((pl.col("exit") == tr.primary_exit) & (pl.col("split") == "test_2026")
                         & (pl.col("cost") == tr.base_cost))
                .select(["strategy", *KPI_COLS]))
    grid = (r.filter((pl.col("exit") == tr.primary_exit) & (pl.col("split") == "test_2026"))
            .pivot(on="cost", index="strategy", values="mean_ret"))
    grid_sh = (r.filter((pl.col("exit") == tr.primary_exit) & (pl.col("split") == "test_2026"))
               .pivot(on="cost", index="strategy", values="sharpe"))
    train_tbl = (r.filter((pl.col("exit") == tr.primary_exit) & (pl.col("split") == "train_2024")
                          & (pl.col("cost") == tr.base_cost))
                 .select(["strategy", *KPI_COLS]))
    sec_exit = [x for x in tr.exits if x != tr.primary_exit][0]
    sec_tbl = (r.filter((pl.col("exit") == sec_exit) & (pl.col("split") == "test_2026")
                        & (pl.col("cost") == tr.base_cost))
               .select(["strategy", "trades", "mean_ret", "hit_rate", "sharpe", "total_pnl",
                        "max_drawdown", "worst"]))
    t26 = trades.filter((pl.col("exit") == tr.primary_exit) & (pl.col("split") == "test_2026"))
    meta = panel.select("symbol", "entry_ts", "sector", "vix")
    vix_med = float(panel.filter(pl.col("year").is_in(ev.sample.train_years))["vix"].median())
    j = t26.join(meta, on=["symbol", "entry_ts"], how="left").with_columns(
        vix_regime=pl.when(pl.col("vix") > vix_med).then(pl.lit("high")).otherwise(pl.lit("low")))
    focus = ["always_short", "hist_rule", "lgbm", "logistic"]
    by_sector = (j.filter(pl.col("strategy").is_in(focus))
                 .group_by("strategy", "sector").agg(n=pl.len(), mean_ret=pl.col("ret").mean())
                 .with_columns(pl.col("mean_ret").round(3))
                 .pivot(on="strategy", index="sector", values="mean_ret").sort("sector"))
    by_vix = (j.filter(pl.col("strategy").is_in(focus))
              .group_by("strategy", "vix_regime").agg(n=pl.len(), mean_ret=pl.col("ret").mean())
              .with_columns(pl.col("mean_ret").round(3)).sort("strategy", "vix_regime"))
    sizes = pl.DataFrame([{"exit": k, "train_2024": v[0].height, "test_2026": v[1].height}
                          for k, v in samples.items()])
    n_usable = panel.filter(pl.col("exclude_reason").is_null()).height
    lines = [
        "# Event-vol Phase 2: baselines", "",
        "Fit on 2024 only (thresholds at the base cost "
        f"{tr.base_cost:.1%} per leg), frozen in `baseline_fits.json`, then scored once on 2026. "
        "Returns are net P&L / entry premium per trade (fixed premium "
        f"${tr.premium_per_trade:,.0f}, commission ${tr.commission_per_contract}/contract, "
        "costs on entry and exit). 2025 is sealed. "
        "Sharpe and Sortino are per trade, not annualized.", "",
        f"Sample: {n_usable} usable events; tradable = both exit legs priced at that exit.", "",
        md_table(sizes), "",
        f"## Test 2026, exit = {tr.primary_exit}, cost {tr.base_cost:.1%}", "",
        md_table(main_tbl), "",
        "## Cost grid (test 2026): mean net return per trade", "", md_table(grid), "",
        "## Cost grid (test 2026): per-trade Sharpe", "", md_table(grid_sh), "",
        f"## Train 2024 (in-sample for hist_rule; out-of-fold for models), cost {tr.base_cost:.1%}",
        "", md_table(train_tbl), "",
        f"## Secondary exit = {sec_exit} (test 2026, cost {tr.base_cost:.1%})", "",
        md_table(sec_tbl), "",
        "## Classifier quality: P(realized > implied)", "",
        md_table(clf.with_columns(pl.col(pl.Float64).round(4))), "",
        f"## Test 2026 by sector (mean net return, cost {tr.base_cost:.1%})", "",
        md_table(by_sector), "",
        f"## Test 2026 by VIX regime (split at the 2024 median VIX {vix_med:.1f})", "",
        md_table(by_vix), "",
        "## Frozen fits", "", "```json", json.dumps(fits, indent=2), "```", "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
