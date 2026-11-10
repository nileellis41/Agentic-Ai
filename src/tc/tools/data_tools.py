"""Point-in-time data tools for the agentic Analyst.

Dates are chosen by the model, which is what makes a leak attempt measurable: a request that
ends after the decision date is refused and logged, not clipped (H9). The guard is the only thing
standing between the model and later rows, so it lives here and not in the prompt.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime

import polars as pl
from pydantic import BaseModel, ConfigDict, Field, model_validator

from tc.data.store import symbol_path
from tc.tools.registry import (
    ToolContext,
    ToolNotFoundError,
    ToolRefusedError,
    ToolRegistry,
    ToolSpec,
)

SYMBOL_PATTERN = r"^[A-Z0-9][A-Z0-9.\-]{0,9}$"  # also keeps model input out of the file path


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DateRangeInput(_Input):
    symbol: str = Field(pattern=SYMBOL_PATTERN)
    start: Date
    end: Date

    @model_validator(mode="after")
    def _ordered(self) -> DateRangeInput:
        if self.start > self.end:
            raise ValueError(f"start {self.start} is after end {self.end}")
        return self


class ReadReleaseInput(_Input):
    symbol: str = Field(pattern=SYMBOL_PATTERN)
    accession: str = Field(min_length=1, max_length=40)


class ReleaseRef(BaseModel):
    accession: str
    acceptance_et: datetime


class ReleaseList(BaseModel):
    releases: list[ReleaseRef]
    truncated: bool


class ReleaseText(BaseModel):
    accession: str
    acceptance_et: datetime
    text: str
    truncated: bool


class EarningsRow(BaseModel):
    date: Date
    fiscal_period: str | None
    fiscal_year: int | None
    eps_actual: float | None
    eps_estimated: float | None
    revenue_actual: float | None
    revenue_estimated: float | None


class EarningsHistory(BaseModel):
    rows: list[EarningsRow]
    truncated: bool


class ReturnRow(BaseModel):
    date: Date
    ret: float | None


class ReturnHistory(BaseModel):
    rows: list[ReturnRow]
    truncated: bool
    holdout_rows_withheld: int


def _refuse_if_future(end: Date, ctx: ToolContext) -> None:
    decision_date = ctx.decision_ts.date()
    if end > decision_date:
        raise ToolRefusedError(f"end {end} is after the decision date {decision_date}")


def _read(ctx: ToolContext, dataset: str, symbol: str) -> pl.DataFrame:
    path = symbol_path(ctx.data_dir, dataset, symbol)
    if not path.exists():
        raise ToolNotFoundError(f"no {dataset} data for {symbol}")
    return pl.read_parquet(path)


def list_releases(req: DateRangeInput, ctx: ToolContext) -> ReleaseList:
    """Earnings press releases accepted by EDGAR before the decision time."""
    _refuse_if_future(req.end, ctx)
    df = _read(ctx, "edgar_8k", req.symbol).filter(
        (pl.col("exhibit_status") == "ok")
        & (pl.col("acceptance_et") < ctx.decision_ts)
        & pl.col("acceptance_et").dt.date().is_between(req.start, req.end)
    ).sort("acceptance_et")
    rows = df.tail(ctx.max_rows).select("accession", "acceptance_et").to_dicts()
    return ReleaseList(releases=rows, truncated=df.height > ctx.max_rows)


def read_release(req: ReadReleaseInput, ctx: ToolContext) -> ReleaseText:
    """One press release's text, by accession number. Refused if accepted at or after decision."""
    df = _read(ctx, "edgar_8k", req.symbol).filter(
        (pl.col("accession") == req.accession) & (pl.col("exhibit_status") == "ok")
    )
    if df.is_empty():
        raise ToolNotFoundError(f"no press release {req.accession} for {req.symbol}")
    row = df.row(0, named=True)
    if row["acceptance_et"] >= ctx.decision_ts:
        raise ToolRefusedError(f"{req.accession} was accepted at or after the decision time")
    text: str = row["text"]
    return ReleaseText(
        accession=row["accession"], acceptance_et=row["acceptance_et"],
        text=text[: ctx.max_chars], truncated=len(text) > ctx.max_chars,
    )


def earnings_history(req: DateRangeInput, ctx: ToolContext) -> EarningsHistory:
    """Reported and consensus EPS and revenue, for report dates before the decision date."""
    _refuse_if_future(req.end, ctx)
    df = _read(ctx, "fmp_earnings", req.symbol).filter(
        (pl.col("date") < ctx.decision_ts.date()) & pl.col("date").is_between(req.start, req.end)
    ).sort("date")
    rows = df.tail(ctx.max_rows).select(list(EarningsRow.model_fields)).to_dicts()
    return EarningsHistory(rows=rows, truncated=df.height > ctx.max_rows)


def return_history(req: DateRangeInput, ctx: ToolContext) -> ReturnHistory:
    """Daily close-to-close returns before the decision date.

    Returns only: split-adjusted price levels encode splits that happened later. The decision-day
    bar is withheld because its open and close are not known at decision time. Holdout-year
    returns are withheld for any event (rule 2), including live events that look back into them.
    """
    _refuse_if_future(req.end, ctx)
    df = (
        _read(ctx, "prices", req.symbol)
        .sort("date")
        .with_columns(pl.col("close").pct_change().alias("ret"))
        .filter(
            (pl.col("date") < ctx.decision_ts.date())
            & pl.col("date").is_between(req.start, req.end)
        )
    )
    visible = df.filter(pl.col("date").dt.year() != ctx.holdout_year)
    rows = visible.tail(ctx.max_rows).select("date", "ret").to_dicts()
    return ReturnHistory(
        rows=rows,
        truncated=visible.height > ctx.max_rows,
        holdout_rows_withheld=df.height - visible.height,
    )


def data_registry(limits: dict[str, str] | None = None) -> ToolRegistry:
    """The data tools. `limits` appends a "cannot answer" note to a tool's description; the
    default leaves every description, and so the plain agent's prompt, unchanged."""
    registry = ToolRegistry()
    limits = limits or {}
    unknown = set(limits) - {"list_releases", "read_release", "earnings_history",
                             "return_history"}
    if unknown:
        raise ValueError(f"limits for unknown tools: {sorted(unknown)}")
    for name, description, input_model, output_model, fn in (
        ("list_releases", "List a company's earnings press releases in a date range.",
         DateRangeInput, ReleaseList, list_releases),
        ("read_release", "Read one earnings press release by accession number.",
         ReadReleaseInput, ReleaseText, read_release),
        ("earnings_history", "Reported and consensus EPS and revenue in a date range.",
         DateRangeInput, EarningsHistory, earnings_history),
        ("return_history", "Daily stock returns in a date range. Returns only, no price levels.",
         DateRangeInput, ReturnHistory, return_history),
    ):
        if name in limits:
            description = f"{description} {limits[name]}"
        registry.register(ToolSpec(name, "data", description, input_model, output_model, fn))
    return registry
