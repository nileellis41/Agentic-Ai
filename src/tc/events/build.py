"""Phase 3 event table: one row per (symbol, fiscal period) with timestamps, returns, baseline.

Every derived value uses bars strictly before the decision day, except the outcome returns.
Holdout rows keep price-derived fields null unless `unseal_holdout` is passed (rule 2).
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import polars as pl

from tc.checks.data_checks import TradingCalendar
from tc.config import Config
from tc.data.store import read_dataset, write_parquet

OPEN_TIME = time(9, 30)
CLOSE_TIME = time(16, 0)
EVENTS_DATASET = "events"
DRIFT_DAYS = 5
PRIOR_RET_DAYS = 20
TRAILING_QUARTERS = 8
MIN_TRAILING_QUARTERS = 4
TRADING_DAYS_PER_YEAR = 252

# Baseline regressors for the Auditor. coverage_30d is outcome-side and must never appear (rule 8).
FEATURE_COLUMNS = ("sue", "rev_surprise", "trailing_abs_reaction", "implied_move", "prior_20d_ret")
RETURN_COLUMNS = ("ret_reaction", "ret_tradable", "ret_drift")

EVENT_SCHEMA = {
    "symbol": pl.String, "accession": pl.String, "release_ts": pl.Datetime("us"),
    "release_ts_source": pl.String, "timing": pl.String, "decision_ts": pl.Datetime("us"),
    "fiscal_period": pl.String, "fiscal_year": pl.Int64,
    "eps_actual": pl.Float64, "eps_estimated": pl.Float64,
    "revenue_actual": pl.Float64, "revenue_estimated": pl.Float64,
    "sue": pl.Float64, "rev_surprise": pl.Float64, "trailing_abs_reaction": pl.Float64,
    "implied_move": pl.Float64, "prior_20d_ret": pl.Float64, "ewma_vol": pl.Float64,
    "ret_reaction": pl.Float64, "ret_tradable": pl.Float64, "ret_drift": pl.Float64,
    "coverage_30d": pl.Int64, "transcript_usable": pl.Boolean, "holdout": pl.Boolean,
    "exclude_reason": pl.String,
}


@dataclass(frozen=True)
class Bar:
    open: float | None
    close: float | None


@dataclass
class BuildStats:
    counts: Counter[str] = field(default_factory=Counter)


def classify_timing(ts: datetime) -> str:
    """bmo, amc or intraday. Intraday releases have no clean reaction window and are excluded."""
    if ts.time() < OPEN_TIME:
        return "bmo"
    return "amc" if ts.time() >= CLOSE_TIME else "intraday"


def decision_index(ts: datetime, cal: TradingCalendar) -> int | None:
    """Calendar index of the first open after the release; None for intraday or past the data."""
    i = cal.index_on_or_after(ts.date())
    if i is None:
        return None
    if cal.day(i) != ts.date():
        return i  # weekend or holiday filing: the next session's open is the first one after it
    timing = classify_timing(ts)
    if timing == "intraday":
        return None
    next_i = i if timing == "bmo" else i + 1
    return next_i if cal.day(next_i) is not None else None


def _ret(end: float | None, start: float | None) -> float | None:
    if end is None or start is None or start == 0:
        return None
    return end / start - 1


def _excess(stock: float | None, bench: float | None) -> float | None:
    return None if stock is None or bench is None else stock - bench


def event_returns(
    i: int, cal: TradingCalendar, bars: dict[date, Bar], spy: dict[date, Bar]
) -> dict[str, float | None]:
    """Reaction, tradable and drift returns minus SPY over the same windows. Gaps stay null."""
    empty = Bar(None, None)

    def pair(field_a: str, day_a: date | None, field_b: str, day_b: date | None) -> float | None:
        if day_a is None or day_b is None:
            return None
        return _excess(
            _ret(getattr(bars.get(day_a, empty), field_a),
                 getattr(bars.get(day_b, empty), field_b)),
            _ret(getattr(spy.get(day_a, empty), field_a),
                 getattr(spy.get(day_b, empty), field_b)),
        )

    d0, prev, d5 = cal.day(i), cal.day(i - 1), cal.day(i + DRIFT_DAYS)
    return {
        "ret_reaction": pair("open", d0, "close", prev),
        "ret_tradable": pair("close", d0, "open", d0),
        "ret_drift": pair("close", d5, "close", d0),
    }


def prior_closes(
    i: int, cal: TradingCalendar, bars: dict[date, Bar], n: int, sealed_year: int | None = None
) -> list[float]:
    """Up to n closes strictly before the decision day, oldest first, stopping at the first gap
    or at the sealed holdout year (rule 2: a later event's lookback never reads it)."""
    out: list[float] = []
    for j in range(i - 1, max(i - 1 - n, -1), -1):
        day = cal.day(j)
        bar = bars.get(day) if day is not None else None
        if bar is None or bar.close is None or (day is not None and day.year == sealed_year):
            break
        out.append(bar.close)
    return out[::-1]


def ewma_vol(closes: list[float], lam: float, window_days: int) -> float | None:
    """Annualized EWMA vol from a full window of returns, seeded on the first squared return."""
    if len(closes) < window_days + 1:
        return None
    window = closes[-(window_days + 1):]
    rets = [b / a - 1 for a, b in zip(window, window[1:], strict=False)]
    var = rets[0] ** 2
    for r in rets[1:]:
        var = lam * var + (1 - lam) * r**2
    return math.sqrt(var * TRADING_DAYS_PER_YEAR)


def sue(history: list[float], surprise: float | None) -> float | None:
    """Surprise over the std of up to 8 earlier surprises, requiring at least 4."""
    recent = history[-TRAILING_QUARTERS:]
    if surprise is None or len(recent) < MIN_TRAILING_QUARTERS:
        return None
    mean = sum(recent) / len(recent)
    std = math.sqrt(sum((x - mean) ** 2 for x in recent) / (len(recent) - 1))
    return None if std == 0 else surprise / std


def _surprise(actual: float | None, estimate: float | None) -> float | None:
    return None if actual is None or estimate is None else actual - estimate


def _rel_surprise(actual: float | None, estimate: float | None) -> float | None:
    return None if actual is None or not estimate else (actual - estimate) / abs(estimate)


def match_earnings(
    filing_date: date, rows: list[dict], used: set[int], cal: TradingCalendar, max_days: int
) -> dict | None:
    """Nearest unused FMP row within max_days trading days of the filing date."""
    anchor = cal.index_on_or_after(filing_date)
    if anchor is None:
        return None
    window = {cal.day(anchor + k) for k in range(-max_days, max_days + 1)}
    candidates = [r for k, r in enumerate(rows) if k not in used and r["date"] in window]
    if not candidates:
        return None
    best = min(candidates, key=lambda r: abs((r["date"] - filing_date).days))
    used.add(next(k for k, r in enumerate(rows) if r is best))
    return best


def _bars(prices: pl.DataFrame, symbol: str) -> dict[date, Bar]:
    rows = prices.filter(pl.col("symbol") == symbol).select("date", "open", "close").iter_rows()
    return {d: Bar(o, c) for d, o, c in rows}


def _releases(filings: pl.DataFrame | None, symbol: str, cfg: Config) -> list[dict]:
    if filings is None:
        return []
    return (
        filings.filter(
            (pl.col("symbol") == symbol)
            & (pl.col("exhibit_status") == "ok")
            & pl.col("acceptance_et").dt.date().is_between(
                cfg.date_range.start, cfg.date_range.end
            )
        )
        .sort("acceptance_et")
        .select("accession", "acceptance_et")
        .to_dicts()
    )


def coverage_count(rows: list[tuple[date, int]], release: date, window: int) -> int | None:
    """Articles in the window after the event. H8 only; null when no coverage dataset exists."""
    if not rows:
        return None
    end = release + timedelta(days=window)
    return sum(n for d, n in rows if release < d <= end)


def build_symbol(
    symbol: str,
    cfg: Config,
    cal: TradingCalendar,
    spy: dict[date, Bar],
    earnings: list[dict],
    releases: list[dict],
    bars: dict[date, Bar],
    split_days: set[date],
    coverage: list[tuple[date, int]],
    unseal_holdout: bool,
    stats: BuildStats,
) -> list[dict]:
    used: set[int] = set()
    rows: list[dict] = []
    reactions: list[float] = []
    for rel in releases:
        ts: datetime = rel["acceptance_et"]
        i = decision_index(ts, cal)
        if i is None:
            stats.counts["excluded_intraday_or_no_session"] += 1
            continue
        match = match_earnings(
            ts.date(), earnings, used, cal, cfg.checks.edgar_match_max_trading_days
        )
        if match is None:
            stats.counts["no_matching_earnings_row"] += 1
            continue
        d0 = cal.day(i)
        assert d0 is not None
        holdout = d0.year == cfg.holdout_year
        visible = not holdout or unseal_holdout
        sealed = None if unseal_holdout else cfg.holdout_year
        closes = (prior_closes(i, cal, bars, cfg.ewma.window_days + 1, sealed)
                  if visible else [])
        rets = event_returns(i, cal, bars, spy) if visible else dict.fromkeys(("ret_reaction",
                                                                              "ret_tradable",
                                                                              "ret_drift"))
        if visible and sealed is not None:
            # A window that touches the sealed year stays null (rule 2), counted not imputed.
            windows = {"ret_reaction": (cal.day(i - 1), cal.day(i)),
                       "ret_tradable": (cal.day(i), cal.day(i)),
                       "ret_drift": (cal.day(i), cal.day(i + DRIFT_DAYS))}
            for name, days in windows.items():
                if any(d is not None and d.year == sealed for d in days) and rets[name] is not None:
                    rets[name] = None
                    stats.counts[f"{name}_touches_holdout"] += 1
        prior = prior_closes(i, cal, bars, PRIOR_RET_DAYS + 1, sealed) if visible else []
        history = [
            s for r in earnings
            if r["date"] < match["date"]
            and (s := _surprise(r["eps_actual"], r["eps_estimated"])) is not None
        ]
        recent = reactions[-TRAILING_QUARTERS:]
        prev_day = cal.day(i - 1)
        row = {
            "symbol": symbol, "accession": rel["accession"], "release_ts": ts,
            "release_ts_source": "edgar", "timing": classify_timing(ts),
            "decision_ts": datetime.combine(d0, OPEN_TIME),
            "fiscal_period": match["fiscal_period"], "fiscal_year": match["fiscal_year"],
            "eps_actual": match["eps_actual"], "eps_estimated": match["eps_estimated"],
            "revenue_actual": match["revenue_actual"],
            "revenue_estimated": match["revenue_estimated"],
            "sue": sue(history, _surprise(match["eps_actual"], match["eps_estimated"])),
            "rev_surprise": _rel_surprise(match["revenue_actual"], match["revenue_estimated"]),
            "trailing_abs_reaction": (
                sum(recent) / len(recent) if len(recent) >= MIN_TRAILING_QUARTERS else None
            ),
            "implied_move": None,  # no options source yet; recorded null, never imputed
            "prior_20d_ret": (
                _ret(prior[-1], prior[0]) if len(prior) == PRIOR_RET_DAYS + 1 else None
            ),
            "ewma_vol": ewma_vol(closes, cfg.ewma.lambda_, cfg.ewma.window_days),
            **rets,
            "coverage_30d": coverage_count(coverage, ts.date(), cfg.coverage_window_days),
            "transcript_usable": False,  # transcripts are restricted on the FMP plan
            "holdout": holdout,
            "exclude_reason": (
                "same_day_split" if {d0, prev_day} & split_days else None
            ),
        }
        rows.append(row)
        if rets["ret_reaction"] is not None:
            reactions.append(abs(rets["ret_reaction"]))
    stats.counts["unmatched_earnings_rows"] += sum(
        1 for k, r in enumerate(earnings)
        if k not in used and cfg.date_range.start <= r["date"] <= cfg.date_range.end
    )
    return rows


def build_events(cfg: Config, *, unseal_holdout: bool) -> tuple[pl.DataFrame, BuildStats]:
    """Build the table from parquet. Reads no network; the caller enforces the Phase 2 gate."""
    data_dir = cfg.paths.data_dir
    prices = read_dataset(data_dir, "prices")
    earnings = read_dataset(data_dir, "fmp_earnings")
    if prices is None or earnings is None:
        raise FileNotFoundError("event table needs the prices and fmp_earnings datasets")
    filings = read_dataset(data_dir, "edgar_8k")
    splits = read_dataset(data_dir, "splits")
    coverage = read_dataset(data_dir, "coverage")
    spy = _bars(prices, cfg.universe.benchmark)
    cal = TradingCalendar(list(spy))
    stats = BuildStats()
    rows: list[dict] = []
    for symbol in cfg.universe.symbols:
        split_days = (
            set() if splits is None
            else set(splits.filter(pl.col("symbol") == symbol)["date"].to_list())
        )
        cov = (
            [] if coverage is None
            else list(coverage.filter(pl.col("symbol") == symbol).select("date", "articles")
                      .iter_rows())
        )
        rows += build_symbol(
            symbol, cfg, cal, spy,
            earnings.filter(pl.col("symbol") == symbol).sort("date").to_dicts(),
            _releases(filings, symbol, cfg), _bars(prices, symbol), split_days, cov,
            unseal_holdout, stats,
        )
    return pl.DataFrame(rows, schema=EVENT_SCHEMA), stats


def events_path(data_dir: Path) -> Path:
    return data_dir / "parquet" / EVENTS_DATASET / "all.parquet"


def write_events(df: pl.DataFrame, data_dir: Path) -> Path:
    path = events_path(data_dir)
    write_parquet(df, path)
    return path


def in_window(df: pl.DataFrame, cfg: Config) -> pl.DataFrame:
    """Rows inside calibration_window. Raises while it is unset, so nothing can fit without it."""
    w = cfg.calibration_window
    if w is None:
        raise ValueError("calibration_window is null; set it from the pre-registration")
    return df.filter(pl.col("decision_ts").dt.date().is_between(w.start, w.end))
