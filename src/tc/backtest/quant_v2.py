"""Quant arm v2 (no LLM): surprises plus an industry fundamentals score.

Each industry has its own KPIs (config `financials.industries`), and each KPI a sign fixed in
config with a one-line reason. A KPI is z-scored within its industry using calibration_window
rows only (rule 9), multiplied by its sign, clipped, and the event's score is the mean over its
usable KPIs. One pooled OLS then fits ret_tradable on SUE, revenue surprise and the score,
also on calibration_window only. The 2-input sleeve in `tc.backtest.book.baseline_signal` stays
as the reference.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean, stdev
from typing import Literal

import polars as pl

from tc.audit.residual import ResidualModel, fit_residual_model, fitted_values
from tc.backtest.book import BASELINE_TARGET
from tc.config import Config, FinancialsConfig
from tc.data.ingest import COMPANY_SIC, XBRL_FACTS
from tc.data.store import read_dataset
from tc.events.build import in_window
from tc.features.analyst import rating_revisions
from tc.features.financials import KPI_NAMES, build_financial_features, kpi_col

Version = Literal["v2", "v3"]
V2_COLUMNS = ("sue", "rev_surprise", "fund_score")
BEAT_MISS_COLUMNS = ("bm_eps_beat_rev_miss", "bm_eps_miss_rev_beat", "bm_double_miss")
# v3 (2026-11-09): v2 plus the beat/miss cases and, inside fund_score, the gross-margin trend.
# v3 also adds analyst rating revisions (ana_net_rev) before the release.
COLUMNS: dict[str, tuple[str, ...]] = {
    "v2": V2_COLUMNS, "v3": (*V2_COLUMNS, *BEAT_MISS_COLUMNS, "ana_net_rev"),
}


@dataclass(frozen=True)
class ZParam:
    mean: float
    sd: float
    n: int


ZKey = tuple[str, str]  # (industry, kpi)


@dataclass(frozen=True)
class QuantV2Fit:
    model: ResidualModel
    z: dict[ZKey, ZParam | None]  # None: too few calibration rows or no spread; KPI unused


def load_features(cfg: Config, events: pl.DataFrame) -> pl.DataFrame:
    """Industry KPIs per event from the stored XBRL facts. No network."""
    facts = read_dataset(cfg.paths.data_dir, XBRL_FACTS)
    sic = read_dataset(cfg.paths.data_dir, COMPANY_SIC)
    if facts is None or sic is None:
        raise FileNotFoundError("no xbrl_facts or company_sic; run scripts/ingest_financials.py")
    codes = dict(sic.select("symbol", "sic").iter_rows())
    fin = build_financial_features(events, facts, codes, cfg.financials)
    grades = read_dataset(cfg.paths.data_dir, "analyst_grades")
    if grades is None:
        raise FileNotFoundError("no analyst_grades; run scripts/ingest_grades.py")
    revisions = rating_revisions(events, grades, cfg.analyst_grades.window_days)
    return fin.join(revisions, on=["symbol", "accession"], how="left")


def clip_kpis(df: pl.DataFrame, bound: float) -> pl.DataFrame:
    return df.with_columns(pl.col(kpi_col(k)).clip(-bound, bound) for k in KPI_NAMES)


def fit_z_params(
    calibration: pl.DataFrame, cfg: FinancialsConfig, version: Version = "v2"
) -> dict[ZKey, ZParam | None]:
    out: dict[ZKey, ZParam | None] = {}
    for ind in cfg.industries:
        part = calibration.filter(pl.col("industry") == ind.name)
        for k in cfg.kpis_for(ind, version):
            vals = part[kpi_col(k)].drop_nulls().to_list()
            ok = len(vals) >= cfg.min_z_obs and stdev(vals) > 0
            out[(ind.name, k)] = ZParam(mean(vals), stdev(vals), len(vals)) if ok else None
    return out


def score_row(
    industry: str | None, values: dict[str, float | None], z: dict[ZKey, ZParam | None],
    cfg: FinancialsConfig, version: Version = "v2",
) -> tuple[float | None, int, str]:
    """(score, usable KPI count, readable parts). Score is null below min_kpis."""
    ind = next((i for i in cfg.industries if i.name == industry), None)
    if ind is None:
        return None, 0, ""
    parts = []
    for k in cfg.kpis_for(ind, version):
        param, v = z.get((ind.name, k)), values.get(kpi_col(k))
        if param is None or v is None:
            continue
        zv = max(-cfg.z_clip, min(cfg.z_clip, (v - param.mean) / param.sd))
        parts.append((k, cfg.kpis[k].sign * zv))
    text = " ".join(f"{k}={c:+.2f}" for k, c in parts)
    if len(parts) < cfg.min_kpis:
        return None, len(parts), text
    return mean(c for _, c in parts), len(parts), text


def add_fund_score(
    df: pl.DataFrame, z: dict[ZKey, ZParam | None], cfg: FinancialsConfig,
    version: Version = "v2",
) -> pl.DataFrame:
    cols = [kpi_col(k) for k in KPI_NAMES]
    scored = [
        score_row(row["industry"], row, z, cfg, version)
        for row in df.select("industry", *cols).iter_rows(named=True)
    ]
    return df.with_columns(
        pl.Series("fund_score", [s for s, _, _ in scored], pl.Float64),
        pl.Series("fund_n", [n for _, n, _ in scored], pl.Int64),
        pl.Series("fund_parts", [t for _, _, t in scored], pl.String),
    )


def add_beat_miss(df: pl.DataFrame) -> pl.DataFrame:
    """Beat = actual strictly above consensus; in line counts as a miss. Double beat is the
    base case (no column). Null when either consensus or actual is missing."""
    eps = pl.col("eps_actual") > pl.col("eps_estimated")
    rev = pl.col("revenue_actual") > pl.col("revenue_estimated")
    known = pl.all_horizontal(
        pl.col(c).is_not_null()
        for c in ("eps_actual", "eps_estimated", "revenue_actual", "revenue_estimated")
    )

    def flag(cond: pl.Expr) -> pl.Expr:
        return pl.when(known).then(cond.cast(pl.Float64))

    return df.with_columns(
        flag(eps & ~rev).alias("bm_eps_beat_rev_miss"),
        flag(~eps & rev).alias("bm_eps_miss_rev_beat"),
        flag(~eps & ~rev).alias("bm_double_miss"),
    )


def quant_signal(
    events: pl.DataFrame, features: pl.DataFrame, cfg: Config, version: Version
) -> tuple[pl.DataFrame, QuantV2Fit]:
    """Signal per non-holdout event; null when the score or any regressor is missing.
    z-scores and the OLS both fit on calibration_window only (rule 9)."""
    fin = cfg.financials
    usable = clip_kpis(
        events.filter(~pl.col("holdout")).join(
            features.drop("fin_tags"), on=["symbol", "accession"], how="left"
        ),
        fin.feature_clip,
    )
    if version == "v3":
        usable = add_beat_miss(usable)
    z = fit_z_params(in_window(usable, cfg), fin, version)
    scored = add_fund_score(usable, z, fin, version)
    model = fit_residual_model(
        in_window(scored, cfg), score_col=BASELINE_TARGET, columns=COLUMNS[version]
    )
    return scored.with_columns(fitted_values(model).alias("signal")), QuantV2Fit(model, z)


def quant_v2_signal(
    events: pl.DataFrame, features: pl.DataFrame, cfg: Config
) -> tuple[pl.DataFrame, QuantV2Fit]:
    return quant_signal(events, features, cfg, "v2")
