"""`company_fundamentals`: the quant arm v2's industry KPIs as a tool the agent can choose to call.

Point-in-time (rule 1): only 10-Q/10-K facts filed strictly before the decision date. That can
include the reported quarter's own 10-Q when it was filed between the release and the decision,
which was public by then. Raw year-over-year values with their fixed direction and reason; no
z-scores, because those are fit on calibration_window and would mean nothing to the model.
Unmasked runs only: SIC code and industry identify the company.
"""

from __future__ import annotations

from datetime import date

import polars as pl
from pydantic import BaseModel, Field

from tc.config import FinancialsConfig
from tc.data.ingest import COMPANY_SIC, XBRL_FACTS
from tc.data.store import symbol_path
from tc.features.financials import event_features, known_facts, kpi_col
from tc.tools.data_tools import SYMBOL_PATTERN, _Input
from tc.tools.registry import ToolContext, ToolNotFoundError, ToolRegistry, ToolSpec


class FundamentalsInput(_Input):
    symbol: str = Field(pattern=SYMBOL_PATTERN)


class KpiValue(BaseModel):
    name: str
    value: float | None  # year-over-year, as a decimal; null when not reported
    direction: str  # "higher is better" or "higher is worse"
    why: str


class Fundamentals(BaseModel):
    symbol: str
    industry: str
    quarter_end: date | None  # latest quarter filed before the decision date
    filed_before: date
    kpis: list[KpiValue]
    note: str


def _read(ctx: ToolContext, dataset: str, symbol: str) -> pl.DataFrame:
    path = symbol_path(ctx.data_dir, dataset, symbol)
    if not path.exists():
        raise ToolNotFoundError(f"no {dataset} data for {symbol}")
    return pl.read_parquet(path)


def company_fundamentals(
    req: FundamentalsInput, ctx: ToolContext, cfg: FinancialsConfig
) -> Fundamentals:
    sic = _read(ctx, COMPANY_SIC, req.symbol)["sic"][0]
    industry = None if sic is None else cfg.industry_for(int(sic))
    if industry is None:
        raise ToolNotFoundError(f"no industry for {req.symbol} (SIC {sic})")
    cutoff = ctx.decision_ts.date()
    known = known_facts(_read(ctx, XBRL_FACTS, req.symbol), cutoff, cfg.forms)
    row = event_features(known, cutoff, industry, cfg)
    kpis = [
        KpiValue(
            name=k, value=row.get(kpi_col(k)),
            direction="higher is better" if cfg.kpis[k].sign > 0 else "higher is worse",
            why=cfg.kpis[k].why,
        )
        for k in industry.kpis
    ]
    return Fundamentals(
        symbol=req.symbol, industry=industry.name, quarter_end=row["fin_period_end"],
        filed_before=cutoff, kpis=kpis,
        note="Each KPI compares the latest filed quarter with the same quarter a year earlier."
        + (f" Missing: {row['fin_missing']}." if row.get("fin_missing") else ""),
    )


def register_fundamentals(registry: ToolRegistry, cfg: FinancialsConfig) -> ToolRegistry:
    registry.register(ToolSpec(
        "company_fundamentals", "data",
        "Industry-specific fundamentals from the company's 10-Q/10-K filings: the KPIs that "
        "matter for its industry, latest filed quarter vs a year earlier. No valuation, "
        "debt ratios, segment or operating metrics (e.g. ARR, yields) or guidance.",
        FundamentalsInput, Fundamentals,
        lambda req, ctx: company_fundamentals(req, ctx, cfg),
    ))
    return registry
