"""Phase 7 inputs: point-in-time cost tiers, the trade book, and the no-LLM baseline arm."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from statistics import median

import polars as pl

from tc.audit.residual import ResidualModel, fit_residual_model, fitted_values
from tc.audit.score import quantile
from tc.config import Config, require_set
from tc.data.store import read_dataset
from tc.events.build import RETURN_COLUMNS, in_window

# The proposal's baseline: SUE plus revenue surprise plus implied move. A column with no data in
# the fit sample is dropped and reported, as implied_move is until an options source exists.
BASELINE_SIGNAL_COLUMNS = ("sue", "rev_surprise", "implied_move")
BASELINE_TARGET = "ret_tradable"
MISSING_COST_TIER = "missing_cost_tier"


def _last_before(rows: list[tuple[date, float]], day: date) -> tuple[date, float] | None:
    i = bisect_left(rows, (day,))
    return rows[i - 1] if i else None


@dataclass(frozen=True)
class CapHistory:
    """Sorted by date. Reads use only data dated strictly before the decision day (rule 1)."""

    closes: list[tuple[date, float]]  # unadjusted
    shares: list[tuple[date, float]]  # by filing date, not period end
    splits: list[tuple[date, float]]  # date, numerator / denominator

    def market_cap(self, day: date) -> float | None:
        close, filed = _last_before(self.closes, day), _last_before(self.shares, day)
        if close is None or filed is None:
            return None
        count = filed[1]
        for split_day, ratio in self.splits:
            # The count predates this split, but the unadjusted close already reflects it.
            if filed[0] < split_day <= close[0]:
                count *= ratio
        return close[1] * count


def load_cap_histories(cfg: Config) -> dict[str, CapHistory]:
    root = cfg.paths.data_dir
    prices = read_dataset(root, "prices_unadjusted")
    shares = read_dataset(root, "shares_outstanding")
    splits = read_dataset(root, "splits")
    if prices is None or shares is None:
        raise FileNotFoundError("cost tiers need prices_unadjusted and shares_outstanding; ingest")

    def of(df: pl.DataFrame | None, symbol: str) -> pl.DataFrame | None:
        return None if df is None else df.filter(pl.col("symbol") == symbol)

    out = {}
    for symbol in cfg.universe.symbols:
        closes = of(prices, symbol).drop_nulls("close").sort("date").select("date", "close")
        counts = of(shares, symbol).sort("filed", "end").select("filed", "shares")
        ratios = of(splits, symbol)
        out[symbol] = CapHistory(
            closes=list(closes.iter_rows()), shares=list(counts.iter_rows()),
            splits=[] if ratios is None else [
                (d, n / m) for d, n, m in ratios.select("date", "numerator", "denominator")
                .iter_rows()
            ],
        )
    return out


def cost_tiers(events: pl.DataFrame, histories: dict[str, CapHistory]) -> pl.DataFrame:
    """below_median_cap against the universe median that day. An unknown cap stays null."""
    rows = []
    days = events["decision_ts"].dt.date()
    for (day,), group in events.with_columns(days.alias("_day")).group_by(["_day"]):
        caps = {s: h.market_cap(day) for s, h in histories.items()}
        known = [c for c in caps.values() if c is not None]
        mid = median(known) if known else None
        for symbol, accession in group.select("symbol", "accession").iter_rows():
            cap = caps.get(symbol)
            rows.append({
                "symbol": symbol, "accession": accession, "market_cap": cap,
                "below_median_cap": None if cap is None or mid is None else cap < mid,
            })
    return pl.DataFrame(rows, schema={
        "symbol": pl.String, "accession": pl.String, "market_cap": pl.Float64,
        "below_median_cap": pl.Boolean,
    })


def assemble_book(
    positions: pl.DataFrame, events: pl.DataFrame, tiers: pl.DataFrame
) -> pl.DataFrame:
    """Positions with returns, tiers and exclusions. Holdout rows never enter the book.

    A trade with no cost tier is excluded and counted by reason: the tier is not assumed.
    """
    keys = ["symbol", "accession"]
    extra = [c for c in ("ungated_position",) if c in positions.columns]
    return (
        positions.select(*keys, "position", *extra)
        .join(
            events.select(*keys, "decision_ts", *RETURN_COLUMNS, "holdout", "exclude_reason"),
            on=keys, how="inner",
        )
        .join(tiers.select(*keys, "below_median_cap"), on=keys, how="left")
        .filter(~pl.col("holdout"))
        .with_columns(
            pl.when(pl.col("exclude_reason").is_null() & pl.col("below_median_cap").is_null())
            .then(pl.lit(MISSING_COST_TIER))
            .otherwise(pl.col("exclude_reason"))
            .alias("exclude_reason")
        )
    )


def with_ungated(positions: pl.DataFrame) -> pl.DataFrame:
    """The position with m_contam removed, for H4's gap with and without the gate."""
    s, vol_adj, m_scen = (pl.col(c).cast(pl.Float64) for c in ("s", "vol_adj", "m_scen"))
    return positions.with_columns(
        pl.when(s.abs() >= pl.col("band"))
        .then(s * vol_adj * m_scen)
        .otherwise(0.0)
        .fill_null(0.0)
        .alias("ungated_position")
    )


def baseline_signal(events: pl.DataFrame, cfg: Config) -> tuple[pl.DataFrame, ResidualModel]:
    """The quant sleeve's raw prediction per non-holdout event, fit on calibration_window only."""
    usable = events.filter(~pl.col("holdout"))
    model = fit_residual_model(
        in_window(usable, cfg), score_col=BASELINE_TARGET, columns=BASELINE_SIGNAL_COLUMNS,
    )
    return usable.with_columns(fitted_values(model).alias("signal")), model


def baseline_positions(events: pl.DataFrame, cfg: Config) -> tuple[pl.DataFrame, ResidualModel]:
    """No LLM: OLS fit of the traded return on the baseline, sized like the Analyst's signal.

    Fit, scale and band come from calibration_window rows only (rule 9). No scenario or
    contamination multiplier applies, because those depend on the Analyst and the Auditor.
    """
    target_vol = float(require_set(cfg.risk.target_vol, "risk.target_vol"))
    scale_q = float(require_set(cfg.risk.scale_quantile, "risk.scale_quantile"))
    band_q = float(require_set(cfg.risk.band_quantile, "risk.band_quantile"))
    fitted, model = baseline_signal(events, cfg)
    calibration = in_window(fitted, cfg)["signal"].drop_nulls().abs().to_list()
    scale = quantile(calibration, scale_q)
    if scale == 0:
        raise ValueError("baseline signal scale is zero on the calibration window")
    band = quantile([min(1.0, v / scale) for v in calibration], band_q)
    s = (pl.col("signal") / scale).clip(-1.0, 1.0)
    vol_adj = pl.when(pl.col("ewma_vol") > 0).then(target_vol / pl.col("ewma_vol"))
    positions = fitted.with_columns(s=s, vol_adj=vol_adj).with_columns(
        pl.when(pl.col("s").is_null() | pl.col("vol_adj").is_null())
        .then(pl.lit("missing_input"))
        .when(pl.col("s").abs() < band)
        .then(pl.lit("below_band"))
        .alias("no_trade"),
    ).with_columns(
        pl.when(pl.col("no_trade").is_null())
        .then(pl.col("s") * pl.col("vol_adj"))
        .otherwise(0.0)
        .alias("position"),
    )
    return positions.select("symbol", "accession", "position", "no_trade"), model
