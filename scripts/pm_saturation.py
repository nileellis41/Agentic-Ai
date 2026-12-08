"""PM saturation diagnostic (Nile 2026-12-08, decision 1; report only).

Every (date, instrument) of each sleeve through the LangGraph graph (base rules), recording the
PM's requested size, the pm_limits bound, the Risk Manager's size, and net vs the fit-window
band. Writes reports/universe_report/<tag>/pm_saturation_events.parquet (per event),
pm_saturation.csv (per sleeve and window) and pm_saturation.md (the tables, with the register
values that produce them).

    uv run python scripts/pm_saturation.py [--tag substitute] [--md-only]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

import decisions
from tc.agents.sleeves import _ts, fit, nodes, windows
from tc.control.event_graph import Rules, run_event
from tc.experiments.books import get_book

ROOT = Path(__file__).resolve().parents[1]
MACRO = ("us_rates", "intl_bonds", "fx", "commodities")


def sleeve_events(sleeve: str) -> pl.DataFrame:
    book = get_book(sleeve)
    panel = book.prepared_panel()
    scaler, band = fit(panel, sleeve)
    ev = nodes(sleeve, scaler, band)
    rules = Rules().model_copy(update={"highvol_gate": False})
    key = "ticker" if sleeve == "equity" else "instrument"
    limit = float(decisions.get("sleeves.equity.max_tilt" if sleeve == "equity"
                                else "sleeves.macro.max_position"))
    rows = []
    for e in panel.drop("ret_next").to_dicts():
        e["decision_ts"] = _ts(e["date"])
        st = run_event(ev, rules, e)
        d = st["decision"]
        rows.append({"sleeve": sleeve, "date": e["date"], "name": e[key], "band": band,
                     "net": d.net, "direction": d.direction,
                     "no_evidence": d.reason.startswith("missing_input"),
                     "requested": d.requested_size, "limit": limit,
                     "risk_size": st["risk_size"], "final": st["final_size"]})
    return pl.DataFrame(rows)


def hy_events() -> pl.DataFrame:
    book = get_book("hy")
    panel = book.with_ts(book.panel())
    scaler, band = book.fit(panel)
    from tc.agents.books import make_highvol_gate, make_nodes
    from tc.agents.pm import PMParams
    nodes_hy = make_nodes("hy", scaler, PMParams(book="hy", band=band), make_highvol_gate(0.0),
                          asof_col="decision_ts")
    rules = Rules().model_copy(update={"highvol_gate": False})
    wts = decisions.get("pm.hy.weights")
    mc = float(decisions.get("pm.hy.max_change"))
    held, rows = 1.0, []
    for e in panel.drop("hy_ret_next", "ust_ret_next", "cash_next").to_dicts():
        e["prev_weight"] = held
        st = run_event(nodes_hy, rules, e)
        d = st["decision"]
        missing = d.reason.startswith("missing_input")
        target = held if missing else float(wts[d.direction])
        rows.append({"sleeve": "hy", "date": e["date"], "name": "HY", "band": band,
                     "net": d.net, "direction": d.direction, "no_evidence": missing,
                     "target": target, "requested": d.requested_size,
                     "limit_low": held - mc, "limit_high": held + mc,
                     "limited": d.requested_size != target,
                     "risk_size": st["risk_size"], "final": st["final_size"]})
        held = float(st["final_size"])
    return pl.DataFrame(rows)


def summary(ev: pl.DataFrame, sleeve: str) -> list[dict]:
    out = []
    for wname, (a, b) in windows(sleeve).items():
        w = ev.filter((pl.col("date") >= a) & (pl.col("date") <= b))
        if w.height == 0:
            continue
        r = w.with_columns((pl.col("net").abs() / pl.col("band")).alias("abs_net_over_band"))
        q = r["abs_net_over_band"].quantile
        row = {"sleeve": sleeve, "window": wname, "events": w.height,
               "band": float(w["band"][0]),
               "share_no_evidence": float(w["no_evidence"].mean()),
               "share_abs_net_le_band": float((r["abs_net_over_band"] <= 1).mean()),
               "abs_net_over_band_p10": q(0.1), "abs_net_over_band_p50": q(0.5),
               "abs_net_over_band_p90": q(0.9),
               "requested_values": ", ".join(
                   f"{v:g}: {c}" for v, c in w["requested"].round(3).value_counts()
                   .sort("requested").iter_rows()) if sleeve != "equity" else None,
               "requested_p10": w["requested"].quantile(0.1),
               "requested_p50": w["requested"].quantile(0.5),
               "requested_p90": w["requested"].quantile(0.9)}
        if sleeve == "hy":
            row["share_requested_eq_target"] = float((~w["limited"]).mean())
            row["share_limited_by_max_change"] = float(w["limited"].mean())
        else:
            trading = w.filter(pl.col("requested") > 0)
            row["share_requested_eq_limit_all"] = float((w["requested"] == w["limit"]).mean())
            row["share_requested_eq_limit_nonzero"] = float(
                (trading["requested"] == trading["limit"]).mean()) if trading.height else None
            row["share_risk_cut_by_limit"] = float((w["risk_size"] < w["requested"]).mean())
        out.append(row)
    return out


def write_md(out: Path) -> None:
    c = pl.read_csv(out / "pm_saturation.csv")
    def f(v: object) -> str:
        return "-" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))

    def table(df: pl.DataFrame) -> list[str]:
        return (["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
                + ["| " + " | ".join(f(v) for v in r) + " |" for r in df.iter_rows()])
    keys = ["sleeves.macro.pm_rule", "sleeves.macro.max_position", "sleeves.equity.tilt",
            "sleeves.equity.max_tilt", "pm.hy.weights", "pm.hy.max_change"]
    L = ["# PM requested size vs the limit, and net vs band (base rules, every event)", "",
         "Register values:", ""] + [f"- `{k}`: {decisions.get(k)}" for k in keys] + [
        "", "## Net vs band", "", "abs_net_over_band = |bull score - bear score| / band; the "
        "band is the median of that |net| over the fit window, so the fit window has half its "
        "events at or below 1 by construction.", ""]
    L += table(c.select("sleeve", "window", "events", "band", "share_no_evidence",
                        "share_abs_net_le_band", "abs_net_over_band_p10",
                        "abs_net_over_band_p50", "abs_net_over_band_p90"))
    L += ["", "## Requested size vs the limit", "",
          "Macro and equity: the pm_limits bound (sleeves.macro.max_position, "
          "sleeves.equity.max_tilt); share_risk_cut_by_limit = events where the Risk Manager's "
          "size is below the PM's request. HY: the PM's target from pm.hy.weights and the "
          "share of weeks pm.hy.max_change moved it.", ""]
    L += table(c.select("sleeve", "window", "requested_values", "requested_p10",
                        "requested_p50", "requested_p90", "share_requested_eq_limit_all",
                        "share_requested_eq_limit_nonzero", "share_risk_cut_by_limit",
                        "share_limited_by_max_change"))
    (out / "pm_saturation.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("->", out / "pm_saturation.md")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tag", default="substitute")
    p.add_argument("--md-only", action="store_true", help="rewrite the .md from the .csv")
    a = p.parse_args()
    out = ROOT / "reports" / "universe_report" / a.tag
    if a.md_only:
        write_md(out)
        return
    evs, rows = [], []
    for s in (*MACRO, "hy", "equity"):
        ev = hy_events() if s == "hy" else sleeve_events(s)
        evs.append(ev)
        rows += summary(ev, s)
        print(s, "done", flush=True)
    pl.concat(evs, how="diagonal_relaxed").write_parquet(out / "pm_saturation_events.parquet")
    pl.DataFrame(rows, infer_schema_length=None).write_csv(out / "pm_saturation.csv")
    print("->", out / "pm_saturation.csv")
    write_md(out)


if __name__ == "__main__":
    main()
