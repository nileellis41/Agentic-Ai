"""Phase 3 event table on synthetic parquet: timing, point-in-time, holdout, coverage."""

from datetime import date, datetime, timedelta

import polars as pl
import pytest

from tc.checks.data_checks import TradingCalendar
from tc.config import Config
from tc.data.store import symbol_path, write_parquet
from tc.events.build import (
    FEATURE_COLUMNS,
    build_events,
    classify_timing,
    decision_index,
    ewma_vol,
    in_window,
    sue,
)


def weekdays(start: date, end: date) -> list[date]:
    n = (end - start).days + 1
    return [d for d in (start + timedelta(i) for i in range(n)) if d.weekday() < 5]


def setup_data(cfg: Config, *, acceptance: list[datetime], earn: list[date]) -> None:
    root = cfg.paths.data_dir
    days = weekdays(date(2013, 1, 1), date(2025, 12, 31))
    for sym, drift in (("SPY", 0.0), ("ACME", 0.001)):
        closes = [100 * (1 + drift) ** i for i in range(len(days))]
        write_parquet(
            pl.DataFrame({"symbol": sym, "date": days, "open": [c * 1.01 for c in closes],
                          "close": closes}),
            symbol_path(root, "prices", sym),
        )
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME", "date": earn,
            "fiscal_period": ["Q1"] * len(earn), "fiscal_year": [d.year for d in earn],
            "eps_actual": [1.0 + i * 0.1 for i in range(len(earn))],
            "eps_estimated": [1.0] * len(earn),
            "revenue_actual": [110.0] * len(earn), "revenue_estimated": [100.0] * len(earn),
        }),
        symbol_path(root, "fmp_earnings", "ACME"),
    )
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME", "accession": [f"a{i}" for i in range(len(acceptance))],
            "acceptance_et": acceptance, "exhibit_status": ["ok"] * len(acceptance),
            "text": ["release"] * len(acceptance),
        }),
        symbol_path(root, "edgar_8k", "ACME"),
    )


@pytest.fixture
def one_symbol(cfg: Config) -> Config:
    universe = cfg.universe.model_copy(update={"symbols": ["ACME"]})
    return cfg.model_copy(update={"universe": universe})


@pytest.mark.parametrize(
    ("ts", "expected"),
    [(datetime(2019, 7, 23, 8, 0), "bmo"), (datetime(2019, 7, 23, 16, 5), "amc"),
     (datetime(2019, 7, 23, 11, 0), "intraday")],
)
def test_timing(ts: datetime, expected: str) -> None:
    assert classify_timing(ts) == expected


def test_decision_day_by_timing() -> None:
    cal = TradingCalendar(weekdays(date(2019, 7, 1), date(2019, 7, 31)))
    assert cal.day(decision_index(datetime(2019, 7, 23, 8, 0), cal)) == date(2019, 7, 23)
    assert cal.day(decision_index(datetime(2019, 7, 23, 16, 5), cal)) == date(2019, 7, 24)
    assert decision_index(datetime(2019, 7, 23, 11, 0), cal) is None
    assert cal.day(decision_index(datetime(2019, 7, 20, 10, 0), cal)) == date(2019, 7, 22)


def test_sue_needs_four_quarters() -> None:
    assert sue([0.1, 0.2, 0.3], 0.1) is None
    assert sue([0.1, 0.2, 0.3, 0.4], 0.2) == pytest.approx(0.2 / 0.12909944, rel=1e-5)


def test_ewma_needs_a_full_window() -> None:
    assert ewma_vol([100.0, 101.0], 0.94, 60) is None
    closes = [100 * 1.01**i for i in range(61)]
    assert ewma_vol(closes, 0.94, 60) == pytest.approx(0.01 * 252**0.5)


def test_returns_and_decision_ts(one_symbol: Config) -> None:
    setup_data(one_symbol, acceptance=[datetime(2019, 7, 23, 16, 5)], earn=[date(2019, 7, 23)])
    df, _ = build_events(one_symbol, unseal_holdout=False)
    row = df.row(0, named=True)
    assert row["decision_ts"] == datetime(2019, 7, 24, 9, 30)
    assert row["timing"] == "amc" and row["rev_surprise"] == pytest.approx(0.1)
    # open is close * 1.01 for both, so the reaction is 1.01 * 1.001 - 1 minus SPY's 0.01
    assert row["ret_reaction"] == pytest.approx(1.01 * 1.001 - 1 - 0.01)
    assert row["ret_tradable"] == pytest.approx(0.0, abs=1e-12)
    assert row["ret_drift"] == pytest.approx(1.001**5 - 1)


def test_features_ignore_later_prices(one_symbol: Config) -> None:
    """Point in time: changing every bar on or after the decision day leaves features unchanged."""
    setup_data(one_symbol, acceptance=[datetime(2019, 7, 23, 16, 5)], earn=[date(2019, 7, 23)])
    before, _ = build_events(one_symbol, unseal_holdout=False)
    path = symbol_path(one_symbol.paths.data_dir, "prices", "ACME")
    shocked = pl.read_parquet(path).with_columns(
        pl.when(pl.col("date") >= date(2019, 7, 24)).then(pl.col("close") * 5)
        .otherwise(pl.col("close")).alias("close")
    )
    write_parquet(shocked, path)
    after, _ = build_events(one_symbol, unseal_holdout=False)
    for col in ("ewma_vol", "prior_20d_ret"):
        assert before[col][0] == after[col][0]
    assert before["ret_tradable"][0] != after["ret_tradable"][0]


def test_holdout_is_sealed_unless_flagged(one_symbol: Config) -> None:
    setup_data(one_symbol, acceptance=[datetime(2025, 7, 22, 16, 5)], earn=[date(2025, 7, 22)])
    sealed, _ = build_events(one_symbol, unseal_holdout=False)
    row = sealed.row(0, named=True)
    assert row["holdout"] is True
    for col in ("ret_reaction", "ret_tradable", "ret_drift", "ewma_vol", "prior_20d_ret"):
        assert row[col] is None
    unsealed, _ = build_events(one_symbol, unseal_holdout=True)
    assert unsealed["ret_reaction"][0] is not None


def test_intraday_and_unmatched_are_counted(one_symbol: Config) -> None:
    setup_data(
        one_symbol,
        acceptance=[datetime(2019, 7, 23, 11, 0), datetime(2019, 10, 22, 16, 5)],
        earn=[date(2019, 1, 22)],
    )
    df, stats = build_events(one_symbol, unseal_holdout=False)
    assert df.is_empty()
    assert stats.counts["excluded_intraday_or_no_session"] == 1
    assert stats.counts["no_matching_earnings_row"] == 1
    assert stats.counts["unmatched_earnings_rows"] == 1


def test_trailing_reaction_uses_earlier_events_only(one_symbol: Config) -> None:
    quarters = [date(2018, 1, 23), date(2018, 4, 24), date(2018, 7, 24),
                date(2018, 10, 23), date(2019, 1, 22)]
    setup_data(
        one_symbol, acceptance=[datetime.combine(d, datetime(2000, 1, 1, 16, 5).time())
                                for d in quarters], earn=quarters,
    )
    df, _ = build_events(one_symbol, unseal_holdout=False)
    trailing = df.sort("decision_ts")["trailing_abs_reaction"].to_list()
    assert trailing[:4] == [None] * 4 and trailing[4] is not None


def test_coverage_is_not_a_feature() -> None:
    assert "coverage_30d" not in FEATURE_COLUMNS


def test_calibration_window_must_be_set(cfg: Config) -> None:
    unset = cfg.model_copy(update={"calibration_window": None})
    with pytest.raises(ValueError, match="calibration_window"):
        in_window(pl.DataFrame({"decision_ts": [datetime(2019, 1, 1)]}), unset)


def test_prior_closes_stop_at_the_sealed_year() -> None:
    from datetime import date

    from tc.events.build import Bar, TradingCalendar, prior_closes

    days = [date(2025, 12, 30), date(2025, 12, 31), date(2026, 1, 2), date(2026, 1, 5)]
    cal = TradingCalendar(days)
    bars = {d: Bar(1.0, float(k + 1)) for k, d in enumerate(days)}
    assert prior_closes(3, cal, bars, 3) == [1.0, 2.0, 3.0]
    assert prior_closes(3, cal, bars, 3, sealed_year=2025) == [3.0]
