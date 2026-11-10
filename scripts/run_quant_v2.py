"""Quant arms v1 to v4+ (no LLM, no network): fit, compare with error bars, report.

    uv run --env-file .env python scripts/run_quant_v2.py

Reads the event table plus xbrl_facts and company_sic (scripts/ingest_financials.py). Writes
data/parquet/fin_features/all.parquet and reports/quant_v2.md, which compares v2 with the
2-input sleeve on the same events. Calibration-window rows are in-sample for both models.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tc.audit.ic import ic_ci
from tc.audit.stats import hit_rate, information_coefficient
from tc.backtest.book import baseline_signal
from tc.backtest.quant_v2 import QuantV2Fit, load_features, quant_signal
from tc.backtest.quant_v4 import V4Fit, quant_v4_signal, v3_inputs
from tc.config import Config, startup
from tc.control.pipeline import load_events
from tc.data.store import write_parquet
from tc.features.financials import kpi_col

RET = "ret_reaction"  # the same target the agentic arm report scores against


def _show(v: float | None, pct: bool = False) -> str:
    if v is None:
        return "n/a"
    return f"{v:.1%}" if pct else f"{v:.3f}"


def _periods(cfg: Config) -> list[tuple[str, pl.Expr]]:
    w = cfg.calibration_window
    if w is None:
        raise ValueError("calibration_window is null")
    year = pl.col("decision_ts").dt.year()
    return [
        ("Calibration (in-sample)", pl.col("decision_ts").dt.date().is_between(w.start, w.end)),
        (f"{w.start.year - 1} (before calibration)", year == w.start.year - 1),
        (f"{w.end.year + 1}-2023", year.is_between(w.end.year + 1, 2023)),
        ("2024", year == 2024),
    ]


ARMS = (("v1", "v1"), ("v2", "v2"), ("v3", "v3"), ("v4", "v4"), ("v4+", "v4+"))


def error_bar_rows(df: pl.DataFrame, cfg: Config, ret: str) -> list[str]:
    q = cfg.quant_v4
    w = cfg.calibration_window
    assert w is not None
    periods = [*_periods(cfg),
               ("All test years (pooled)", ~pl.col("decision_ts").dt.date().is_between(
                   w.start, w.end))]
    head = " | ".join(label for _, label in ARMS)
    lines = [f"| Period | {head} |", "|---|" + "---|" * len(ARMS)]
    for label, cond in periods:
        part = df.filter(cond)
        cells = []
        for col, _ in ARMS:
            n, ic, lo, hi = ic_ci(part, col, ret, q.bootstrap_resamples, q.seed)
            cells.append("n/a" if ic is None else
                         f"{ic:+.3f} [{lo:+.2f}, {hi:+.2f}] n={n}")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    return lines


def v4_rows(fit: V4Fit, label: str) -> list[str]:
    cv = ", ".join(f"{lam:g}: {mse * 1e4:.3f}" for lam, mse in fit.cv)
    lines = [f"{label}. Rows fit: {fit.n_fit}. Ridge lambda chosen: {fit.lam:g} "
             f"(leave-one-year-out MSE x1e4 by lambda: {cv}). Centring offset: "
             f"{fit.offset:+.5f}.", "",
             "| Input (percentile - 0.5; flag 0/1) | Coefficient |", "|---|---|",
             f"| intercept | {fit.intercept:+.5f} |"]
    lines += [f"| {c} | {b:+.5f} |" for c, b in zip(fit.inputs, fit.coefs, strict=True)]
    return lines


def period_rows(df: pl.DataFrame, cfg: Config) -> list[str]:
    cols = list(ARMS)
    head = " | ".join(f"{label} n | {label} IC | {label} hit" for _, label in cols)
    lines = [f"| Period | Events | {head} |", "|---|---|" + "---|" * 3 * len(cols)]
    for label, cond in _periods(cfg):
        part = df.filter(cond)
        cells = " | ".join(
            f"{part[c].drop_nulls().len()} | {_show(information_coefficient(part, c, RET))} "
            f"| {_show(hit_rate(part, c, RET), True)}" for c, _ in cols
        )
        lines.append(f"| {label} | {part.height} | {cells} |")
    return lines


def beat_miss_rows(df: pl.DataFrame, cfg: Config) -> list[str]:
    """Descriptive: mean reaction per beat/miss case, fit years vs the rest."""
    case = (
        pl.when(pl.col("bm_double_miss") == 1).then(pl.lit("double miss"))
        .when(pl.col("bm_eps_beat_rev_miss") == 1).then(pl.lit("EPS beat, revenue miss"))
        .when(pl.col("bm_eps_miss_rev_beat") == 1).then(pl.lit("EPS miss, revenue beat"))
        .when(pl.col("bm_double_miss") == 0).then(pl.lit("double beat"))
    )
    lines = ["| Period | Case | Events | Mean reaction | Share up |", "|---|---|---|---|---|"]
    for label, cond in _periods(cfg):
        part = df.filter(cond).with_columns(case.alias("_case")).drop_nulls("_case")
        stats = part.group_by("_case").agg(
            pl.len(), pl.col(RET).mean().alias("m"), (pl.col(RET) > 0).mean().alias("up")
        ).sort("m", descending=True)
        for c, n, m, up in stats.iter_rows():
            lines.append(f"| {label} | {c} | {n} | {_show(m, True)} | {_show(up, True)} |")
    return lines


def industry_rows(df: pl.DataFrame, cfg: Config) -> list[str]:
    lines = ["| Industry | Names | Events | Scored | KPIs (sign) |", "|---|---|---|---|---|"]
    for ind in cfg.financials.industries:
        part = df.filter(pl.col("industry") == ind.name)
        if part.is_empty():
            continue
        names = " ".join(sorted(part["symbol"].unique().to_list()))
        kpis = ", ".join(
            f"{k} ({'+' if cfg.financials.kpis[k].sign > 0 else '-'})" for k in ind.kpis
        )
        lines.append(f"| {ind.name} | {names} | {part.height} "
                     f"| {part['fund_score'].drop_nulls().len()} | {kpis} |")
    return lines


def kpi_rows(df: pl.DataFrame, fit: QuantV2Fit, cfg: Config) -> list[str]:  # v3 KPIs
    """Does each KPI's fixed sign agree with the data? IC of sign x KPI against the reaction."""
    w = cfg.calibration_window
    assert w is not None
    in_cal = pl.col("decision_ts").dt.date().is_between(w.start, w.end)
    after = pl.col("decision_ts").dt.date() > w.end
    lines = [
        "| Industry | KPI | Sign | Why | Calib n | Calib IC | After-calib n | After-calib IC |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for ind in cfg.financials.industries:
        part = df.filter(pl.col("industry") == ind.name)
        if part.is_empty():
            continue
        for k in cfg.financials.kpis_for(ind, "v3"):
            spec = cfg.financials.kpis[k]
            signed = part.with_columns((pl.col(kpi_col(k)) * spec.sign).alias("_s"))
            cal, post = signed.filter(in_cal), signed.filter(after)
            usable = "" if fit.z.get((ind.name, k)) else " (unused: too few rows)"
            lines.append(
                f"| {ind.name} | {k}{usable} | {'+' if spec.sign > 0 else '-'} | {spec.why} "
                f"| {cal['_s'].drop_nulls().len()} "
                f"| {_show(information_coefficient(cal, '_s', RET))} "
                f"| {post['_s'].drop_nulls().len()} "
                f"| {_show(information_coefficient(post, '_s', RET))} |"
            )
    return lines


def model_rows(fit: QuantV2Fit, label: str) -> list[str]:
    m = fit.model
    lines = [f"{label}. Rows fit: {m.n_fit}.", "", "| Term | Coefficient |", "|---|---|"]
    lines += [f"| {t} | {c:.5f} |" for t, c in zip(("intercept", *m.columns), m.coefs,
                                                     strict=True)]
    lines += [f"| {t} | dropped: no data in window |" for t in m.dropped]
    return lines


def example_rows(df: pl.DataFrame) -> list[str]:
    part = df.filter(pl.col("decision_ts").dt.year() == 2024).drop_nulls("fund_score")
    picks = pl.concat([part.sort("fund_score").head(4), part.sort("fund_score").tail(4)])
    lines = ["| Event | Industry | Score | Parts (signed z) | Reaction |", "|---|---|---|---|---|"]
    for r in picks.iter_rows(named=True):
        lines.append(f"| {r['symbol']} {r['decision_ts']:%Y-%m-%d} | {r['industry']} "
                     f"| {r['fund_score']:+.2f} | {r['fund_parts']} | {_show(r[RET], True)} |")
    return lines


def missing_rows(features: pl.DataFrame) -> list[str]:
    reasons = (features.filter(pl.col("fin_missing").is_not_null())
               .group_by("industry", "fin_missing").agg(pl.len(), pl.col("symbol").unique())
               .sort("len", descending=True))
    lines = ["| Industry | Missing | Events | Names |", "|---|---|---|---|"]
    lines += [f"| {i} | {m} | {n} | {' '.join(sorted(s))} |" for i, m, n, s in reasons.iter_rows()]
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = parser.parse_args()
    cfg, _ = startup(args.config)
    events = load_events(cfg)
    features = load_features(cfg, events)
    write_parquet(features, cfg.paths.data_dir / "parquet" / "fin_features" / "all.parquet")

    v1, _ = baseline_signal(events, cfg)
    v2, fit2 = quant_signal(events, features, cfg, "v2")
    v3, fit = quant_signal(events, features, cfg, "v3")
    base = v3_inputs(events, features, cfg)
    v4, fit4 = quant_v4_signal(base, cfg, "v4")
    v4p, fit4p = quant_v4_signal(base, cfg, "v4+")
    df = (
        v3.rename({"signal": "v3"})
        .join(v2.select("accession", pl.col("signal").alias("v2")), on="accession", how="left")
        .join(v1.select("accession", pl.col("signal").alias("v1")), on="accession", how="left")
        .join(v4.select("accession", pl.col("signal").alias("v4")), on="accession", how="left")
        .join(v4p.select("accession", pl.col("signal").alias("v4+")), on="accession",
              how="left")
    )
    fin = cfg.financials
    lag = features["fin_lag_days"].drop_nulls()
    text = "\n".join([
        "# Quant arms v1 to v4+ (no LLM)",
        "",
        "v4 = v3's information fit carefully: target ret_reaction, ranked inputs "
        "(calibration percentiles), beat/miss merged into rev_miss, ridge penalty by "
        "leave-one-year-out, centred. v4+ adds prior 20-day return, mean past reaction "
        "size and the previous quarter's SUE. All fit on calibration_window only.",
        "",
        "v3 = v2 plus the four EPS/revenue beat-miss cases (double beat is the base) and a "
        "gross-margin trend KPI (trailing 4 quarters vs the 4 before) for revenue-anchored "
        "industries. v2 is unchanged. Fundamentals scores and examples below are v3's.",
        "",
        "Each industry (by SIC) has its own KPIs, each with a sign fixed in config before any "
        "fit. KPIs are z-scored within the industry on calibration_window rows, signed, clipped "
        f"at +/-{fin.z_clip}, and averaged (at least {fin.min_kpis} usable KPIs). One pooled OLS: "
        "ret_tradable on SUE, revenue surprise and the score, calibration_window only. "
        f"v1 = the 2-input sleeve. IC is Spearman against {RET}, as in the agentic arm report.",
        "",
        "Financials come from 10-Q/10-K filed before the release date, so always the prior "
        "quarter or earlier, compared with the same quarter a year earlier. Anchor-quarter lag "
        f"at release: median {_show(lag.median())} days, max {_show(lag.max())}.",
        "",
        "Universe: the 13 interim names (survivors picked with today's knowledge). Several "
        "industries have one company, so their z-scores are that company's own history. "
        "Plumbing check, not a hypothesis test.",
        "",
        "## IC with 95% bootstrap intervals", "",
        "Spearman IC against ret_reaction; brackets are the 2.5th to 97.5th percentile of "
        f"{cfg.quant_v4.bootstrap_resamples} event resamples. An interval that includes 0 is "
        "not distinguishable from no signal. v1 to v3 are fit on ret_tradable, v4 on "
        "ret_reaction.", "",
        *error_bar_rows(df, cfg, RET), "",
        "Same, against ret_tradable (the return the backtest trades):", "",
        *error_bar_rows(df, cfg, "ret_tradable"), "",
        "## Signal quality by period (IC and hit rate)", "", *period_rows(df, cfg), "",
        "## Industries", "", *industry_rows(df, cfg), "",
        "## KPIs: does the fixed sign hold?", "",
        "IC of sign x KPI against the reaction. Positive = the data agree with the sign.", "",
        *kpi_rows(df, fit, cfg), "",
        "## Beat/miss cases by period", "", *beat_miss_rows(df, cfg), "",
        "## Models", "", *model_rows(fit2, "v2"), "", *model_rows(fit, "v3"), "",
        *v4_rows(fit4, "v4"), "", *v4_rows(fit4p, "v4+ (adds prior_20d_ret, "
                                            "trailing_abs_reaction, prior_sue)"), "",
        "## 2024 examples: lowest and highest scores", "", *example_rows(df), "",
        "## Missing, counted not imputed", "", *missing_rows(features), "",
    ])
    out = cfg.paths.reports_dir / "quant_v2.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
