"""Run an arm over its slices and write the report. The 2025 holdout cannot be reached from here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import polars as pl

from tc.backtest.book import (
    assemble_book,
    baseline_positions,
    cost_tiers,
    load_cap_histories,
    with_ungated,
)
from tc.backtest.engine import BacktestConfig, BacktestResult, cost_sensitivity
from tc.config import Config, require_set
from tc.control.gates import require_phase2_confirmed
from tc.control.pipeline import _path, load_events
from tc.control.router import load_cutoff
from tc.data.store import read_dataset

Arm = Literal["baseline", "analyst"]
NOT_APPLIED = (
    "Same-day merger and index-change exclusions: no input produces them; only splits are excluded."
)


@dataclass(frozen=True)
class Row:
    slice: str
    gate: str
    cost_multiple: float
    result: BacktestResult


def trading_days(cfg: Config) -> list[date]:
    """Benchmark sessions in the date range, stopping before the holdout year."""
    prices = read_dataset(cfg.paths.data_dir, "prices")
    if prices is None:
        raise FileNotFoundError("prices dataset is missing")
    days = prices.filter(pl.col("symbol") == cfg.universe.benchmark)["date"]
    return sorted(
        d for d in days.to_list()
        if cfg.date_range.start <= d <= cfg.date_range.end and d.year < cfg.holdout_year
    )


def slices(days: list[date], cfg: Config, cutoff: date | None) -> dict[str, list[date]]:
    """Calibration rows are in-sample for thresholds, so they are reported apart from the rest."""
    w = cfg.calibration_window
    if w is None:
        raise ValueError("calibration_window is null; set it from the pre-registration")
    out = {
        "all (ex holdout)": days,
        "calibration (in-sample)": [d for d in days if w.start <= d <= w.end],
        "outside calibration": [d for d in days if not w.start <= d <= w.end],
    }
    if cutoff is not None:
        out["pre-cutoff"] = [d for d in days if d <= cutoff]
        out["post-cutoff"] = [d for d in days if d > cutoff]
    return out


def run_slices(
    book: pl.DataFrame, named_days: dict[str, list[date]], cfg: BacktestConfig
) -> list[Row]:
    """Each slice sees only its own trades and days, with flat days counted as zero."""
    gates = {"gated": book}
    if "ungated_position" in book.columns:
        gates["no gate"] = book.with_columns(pl.col("ungated_position").alias("position"))
    rows = []
    for name, days in named_days.items():
        for gate, df in gates.items():
            part = df.filter(pl.col("decision_ts").dt.date().is_in(days))
            grid = cost_sensitivity(part, days, cfg, unsealed=False)
            rows += [Row(name, gate, m, r) for m, r in grid.items()]
    return rows


def _fmt(value: float | None, digits: int = 4) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_report(
    arm: Arm, rows: list[Row], book: pl.DataFrame, n_events: int, notes: list[str]
) -> str:
    excluded = book.filter(pl.col("exclude_reason").is_not_null())["exclude_reason"].value_counts()
    lines = [
        f"# Backtest: {arm} arm", "",
        f"Events in table (ex holdout view): {n_events}. Rows in book: {book.height}. "
        f"Non-zero positions: {book.filter(pl.col('position') != 0).height}.", "",
        "| Slice | Gate | Cost x | Sharpe | Total return | Max DD | Turnover | Trades "
        "| Missing return | Worst trade |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        r = row.result
        lines.append(
            f"| {row.slice} | {row.gate} | {row.cost_multiple:g} | {_fmt(r.sharpe, 2)} "
            f"| {_fmt(r.total_return)} | {_fmt(r.max_drawdown)} | {_fmt(r.turnover)} "
            f"| {r.n_trades} | {r.n_missing_return} | {_fmt(r.worst_trade)} |"
        )
    lines += ["", "## Excluded rows", ""]
    lines += [f"- {reason}: {n}" for reason, n in excluded.iter_rows()] or ["- none"]
    lines += ["", "## Notes", "", f"- Not applied: {NOT_APPLIED}"]
    lines += [f"- {note}" for note in notes]
    return "\n".join(lines) + "\n"


def _arm_positions(arm: Arm, events: pl.DataFrame, cfg: Config) -> tuple[pl.DataFrame, list[str]]:
    if arm == "baseline":
        positions, model = baseline_positions(events, cfg)
        notes = [
            f"Baseline columns: {', '.join(model.columns)}; fit on {model.n_fit} calibration rows.",
            f"Dropped for no data: {', '.join(model.dropped) or 'none'}.",
        ]
        return positions, notes
    path = _path(cfg, "positions")
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist; run the pipeline through SIZED first")
    positions = with_ungated(pl.read_parquet(path))
    scored = positions.height
    notes = [f"Analyst positions on {scored} of {events.height} events; the rest were not scored."]
    return positions, notes


def run_arm(arm: Arm, cfg: Config, cutoffs: Path) -> Path:
    """Gates first, then the book, then reports/backtest_<arm>.md."""
    require_phase2_confirmed(cfg.paths.reports_dir / "data_checks.md")
    settings = BacktestConfig(
        position_unit=float(require_set(cfg.backtest.position_unit, "backtest.position_unit")),
        per_name_cap=cfg.backtest.per_name_cap,
        cost_bp_large=cfg.costs_bp.large_cap,
        cost_bp_small=cfg.costs_bp.below_median_cap,
    )
    events = load_events(cfg)
    positions, notes = _arm_positions(arm, events, cfg)
    tiers = cost_tiers(events, load_cap_histories(cfg))
    book = assemble_book(positions, events, tiers)
    cutoff = None
    if arm == "analyst":
        cutoff = load_cutoff(cutoffs, str(require_set(cfg.analyst.model, "analyst.model")))
    rows = run_slices(book, slices(trading_days(cfg), cfg, cutoff), settings)
    out = cfg.paths.reports_dir / f"backtest_{arm}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_report(arm, rows, book, events.height, notes), encoding="utf-8")
    return out
