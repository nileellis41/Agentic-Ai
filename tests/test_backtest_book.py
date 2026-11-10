"""Cost tiers, book assembly, the baseline arm and the report, on synthetic data."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest

from tc.backtest.book import (
    MISSING_COST_TIER,
    CapHistory,
    assemble_book,
    baseline_positions,
    cost_tiers,
    with_ungated,
)
from tc.backtest.engine import BacktestConfig
from tc.backtest.run import run_arm, run_slices, slices, trading_days
from tc.config import Config, DateRange, UnsetConfigError
from tc.control.gates import GateError
from tc.data.edgar import EdgarClient, parse_shares_outstanding
from tc.data.store import symbol_path, write_parquet
from tc.events.build import EVENT_SCHEMA, write_events
from tests.conftest import make_fetcher

BT = BacktestConfig(position_unit=0.1, per_name_cap=0.05, cost_bp_large=5, cost_bp_small=10)


def history(close: float = 10.0, shares: float = 100.0) -> CapHistory:
    return CapHistory(
        closes=[(date(2019, 1, 2), close), (date(2019, 1, 3), close * 2)],
        shares=[(date(2018, 11, 1), shares), (date(2019, 2, 1), shares * 3)],
        splits=[],
    )


def test_market_cap_uses_only_data_before_the_day() -> None:
    h = history()
    assert h.market_cap(date(2019, 1, 2)) is None  # no close before the first bar
    assert h.market_cap(date(2019, 1, 3)) == 1000.0  # the 3rd's own close is not visible yet
    assert h.market_cap(date(2019, 1, 10)) == 2000.0
    assert h.market_cap(date(2019, 2, 1)) == 2000.0  # filed that day: not visible yet
    assert h.market_cap(date(2019, 2, 2)) == 6000.0


def test_market_cap_restates_a_stale_share_count_for_a_later_split() -> None:
    h = CapHistory(
        closes=[(date(2020, 9, 1), 130.0)], shares=[(date(2020, 7, 31), 100.0)],
        splits=[(date(2020, 8, 31), 4.0), (date(2010, 1, 1), 7.0)],
    )
    assert h.market_cap(date(2020, 9, 2)) == 130.0 * 400.0


def _events(rows: list[tuple[str, str, date]]) -> pl.DataFrame:
    return pl.DataFrame(
        [{"symbol": s, "accession": a, "decision_ts": datetime.combine(d, datetime.min.time())}
         for s, a, d in rows]
    )


def test_tier_compares_to_that_days_universe_median_and_unknown_stays_null() -> None:
    day = date(2019, 1, 10)
    events = _events([("BIG", "b", day), ("SMALL", "s", day), ("NOCAP", "n", day)])
    histories = {
        "BIG": history(shares=1000.0), "MID": history(shares=100.0), "SMALL": history(shares=1.0),
        "NOCAP": CapHistory([], [], []),
    }
    tiers = {r["symbol"]: r["below_median_cap"] for r in cost_tiers(events, histories).to_dicts()}
    assert tiers == {"BIG": False, "SMALL": True, "NOCAP": None}


def _book_events() -> pl.DataFrame:
    return _events([("A", "1", date(2019, 1, 2)), ("B", "2", date(2019, 1, 3)),
                    ("C", "3", date(2025, 1, 2))]).with_columns(
        pl.Series("ret_tradable", [0.1, 0.1, None], dtype=pl.Float64),
        pl.lit(None, dtype=pl.Float64).alias("ret_reaction"),
        pl.lit(None, dtype=pl.Float64).alias("ret_drift"),
        pl.Series("holdout", [False, False, True]),
        pl.lit(None, dtype=pl.String).alias("exclude_reason"),
    )


def test_book_drops_holdout_and_excludes_an_unknown_tier_by_reason() -> None:
    positions = pl.DataFrame({"symbol": ["A", "B", "C"], "accession": ["1", "2", "3"],
                              "position": [0.2, 0.2, 0.2]})
    tiers = pl.DataFrame({"symbol": ["A"], "accession": ["1"], "below_median_cap": [False]})
    book = assemble_book(positions, _book_events(), tiers)
    assert book["symbol"].to_list() == ["A", "B"]
    assert book["exclude_reason"].to_list() == [None, MISSING_COST_TIER]


def test_ungated_position_removes_only_the_contamination_multiplier() -> None:
    positions = pl.DataFrame({
        "s": [0.5, 0.5, 0.1, None], "band": [0.2] * 4, "vol_adj": [2.0, 2.0, 2.0, 2.0],
        "m_scen": [1.0, 0.5, 1.0, 1.0], "m_contam": [0.0, 0.5, 1.0, 1.0],
        "position": [0.0, 0.25, 0.0, 0.0],
    })
    assert with_ungated(positions)["ungated_position"].to_list() == [1.0, 0.5, 0.0, 0.0]


def test_slices_keep_each_trade_with_its_own_days(cfg: Config) -> None:
    days = [date(2019, 1, 1) + timedelta(i) for i in range(6)]
    cfg = cfg.model_copy(update={
        "calibration_window": DateRange(start=date(2019, 1, 1), end=date(2019, 1, 2)),
    })
    named = slices(days, cfg, date(2019, 1, 2))
    positions = pl.DataFrame({"symbol": ["A", "B"], "accession": ["1", "2"],
                              "position": [0.2, 0.2], "ungated_position": [0.4, 0.4]})
    tiers = pl.DataFrame({"symbol": ["A", "B"], "accession": ["1", "2"],
                          "below_median_cap": [False, False]})
    book = assemble_book(positions, _book_events(), tiers)
    rows = run_slices(book, named, BT)
    got = {(r.slice, r.gate, r.cost_multiple): r.result for r in rows}
    assert got[("pre-cutoff", "gated", 0.0)].n_trades == 1
    assert got[("post-cutoff", "gated", 0.0)].n_trades == 1
    assert got[("all (ex holdout)", "gated", 0.0)].n_trades == 2
    assert got[("all (ex holdout)", "gated", 0.0)].total_return == pytest.approx(0.004)
    assert got[("all (ex holdout)", "no gate", 0.0)].total_return == pytest.approx(0.008)


# ---- baseline arm, end to end on synthetic parquet -----------------------------------------------


def _ready(cfg: Config) -> Config:
    """Twelve quarters where a positive surprise is followed by a positive traded return."""
    cfg = cfg.model_copy(update={
        "universe": cfg.universe.model_copy(update={"symbols": ["ACME"]}),
        "calibration_window": DateRange(start=date(2018, 1, 1), end=date(2019, 12, 31)),
        "risk": cfg.risk.model_copy(update={
            "target_vol": 0.2, "band_quantile": 0.25, "scale_quantile": 0.9,
            "mixed_band_multiplier": 2.0,
        }),
        "backtest": cfg.backtest.model_copy(update={"position_unit": 0.1}),
    })
    quarters = [date(y, m, 15) for y in (2018, 2019, 2020) for m in (1, 4, 7, 10)]
    quarters = [d + timedelta(days=2) if d.weekday() >= 5 else d for d in quarters]
    sue = [(-1.0) ** i * (1 + i % 3) for i in range(len(quarters))]
    rows = [
        {"symbol": "ACME", "accession": f"a{i}",
         "decision_ts": datetime(d.year, d.month, d.day, 9, 30), "sue": sue[i],
         "rev_surprise": sue[i] / 100 + (i % 5) / 1000, "ewma_vol": 0.25,
         "ret_tradable": sue[i] / 100, "holdout": False}
        for i, d in enumerate(quarters)
    ] + [{"symbol": "ACME", "accession": "sealed", "decision_ts": datetime(2025, 1, 15, 9, 30),
          "sue": 2.0, "rev_surprise": 0.01, "ewma_vol": None, "ret_tradable": None,
          "holdout": True}]
    write_events(pl.DataFrame(rows, schema_overrides=EVENT_SCHEMA).with_columns(
        *(pl.lit(None, dtype=EVENT_SCHEMA[c]).alias(c)
          for c in ("implied_move", "ret_reaction", "ret_drift", "exclude_reason")),
    ), cfg.paths.data_dir)
    root = cfg.paths.data_dir
    days = [date(2017, 12, 1) + timedelta(i) for i in range(365 * 4)]
    days = [d for d in days if d.weekday() < 5]
    write_parquet(pl.DataFrame({"symbol": "SPY", "date": days, "close": 100.0}),
                  symbol_path(root, "prices", "SPY"))
    write_parquet(pl.DataFrame({"symbol": "ACME", "date": days, "close": 50.0}),
                  symbol_path(root, "prices_unadjusted", "ACME"))
    write_parquet(
        pl.DataFrame({"symbol": ["ACME"], "filed": [date(2017, 11, 1)], "end": [date(2017, 9, 30)],
                      "shares": [1e6]}),
        symbol_path(root, "shares_outstanding", "ACME"),
    )
    cfg.paths.reports_dir.mkdir(parents=True)
    (cfg.paths.reports_dir / "data_checks.md").write_text("---\nconfirmed: true\n---\n", "utf-8")
    return cfg


def test_baseline_arm_writes_a_report_and_never_trades_the_holdout(
    cfg: Config, tmp_path: Path
) -> None:
    cfg = _ready(cfg)
    report = run_arm("baseline", cfg, tmp_path / "unused.yaml").read_text(encoding="utf-8")
    assert "# Backtest: baseline arm" in report and "calibration (in-sample)" in report
    assert "Dropped for no data: implied_move" in report and "merger" in report
    assert max(trading_days(cfg)).year < cfg.holdout_year


def test_baseline_thresholds_ignore_rows_outside_calibration(cfg: Config) -> None:
    from tc.control.pipeline import load_events

    cfg = _ready(cfg)
    events = load_events(cfg)
    first, _ = baseline_positions(events, cfg)
    changed = events.with_columns(
        pl.when(pl.col("decision_ts").dt.year() == 2020).then(pl.col("ret_tradable") * 100)
        .otherwise(pl.col("ret_tradable")).alias("ret_tradable"),
    )
    second, _ = baseline_positions(changed, cfg)
    assert first.equals(second)
    assert "sealed" not in first["accession"].to_list()


def test_arm_stops_on_phase2_gate_and_on_a_null_setting(cfg: Config, tmp_path: Path) -> None:
    cfg = _ready(cfg)
    unset = cfg.model_copy(update={"backtest": cfg.backtest.model_copy(
        update={"position_unit": None})})
    with pytest.raises(UnsetConfigError, match="position_unit"):
        run_arm("baseline", unset, tmp_path / "unused.yaml")
    (cfg.paths.reports_dir / "data_checks.md").write_text("---\nconfirmed: false\n---\n", "utf-8")
    with pytest.raises(GateError, match="not confirmed"):
        run_arm("baseline", cfg, tmp_path / "unused.yaml")


# ---- shares ingest -------------------------------------------------------------------------------


FACTS = {"units": {"shares": [
    {"end": "2019-01-18", "val": 4745398000, "accn": "x", "form": "10-Q", "filed": "2019-01-30"},
]}}


def test_parse_shares_and_absent_fact() -> None:
    assert parse_shares_outstanding(json.dumps(FACTS)) == [
        {"filed": date(2019, 1, 30), "end": date(2019, 1, 18), "shares": 4745398000.0}
    ]
    assert parse_shares_outstanding('{"units": {}}') == []


def test_shares_client_reads_the_concept_and_404_is_none(tmp_path: Path) -> None:
    urls: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        urls.append(str(r.url))
        return httpx.Response(200, json=FACTS) if "320193" in str(r.url) else httpx.Response(404)

    client = EdgarClient(make_fetcher(tmp_path, handler, source="edgar"))
    assert client.shares_outstanding(320193)[0]["shares"] == 4745398000.0
    assert client.shares_outstanding(1) is None
    assert urls[0] == (
        "https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/dei/"
        "EntityCommonStockSharesOutstanding.json"
    )
