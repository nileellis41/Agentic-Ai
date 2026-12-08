"""Stock-picking v2, enhanced index (tc.portfolio.legacy.enhanced): point-in-time, weights, buffer."""

from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl
import pytest

from tc.portfolio.legacy import enhanced as en


def _facts(rows: list[dict]) -> pl.DataFrame:
    base = {"symbol": "X", "cik": 1, "taxonomy": "us-gaap", "unit": "USD", "start": None,
            "form": "10-Q", "accn": "a"}
    return pl.DataFrame([{**base, **r} for r in rows]).with_columns(
        pl.col("start").cast(pl.Date), pl.col("end").cast(pl.Date), pl.col("filed").cast(pl.Date))


def test_fact_usable_only_after_filing_day() -> None:
    f = _facts([{"tag": "Assets", "end": date(2020, 3, 31), "filed": date(2020, 5, 1),
                 "val": 10.0}])
    assert en.known(f, date(2020, 5, 1), "USD").height == 0   # filed today: not yet
    assert en.known(f, date(2020, 5, 2), "USD").height == 1   # usable the next day


def test_latest_filing_wins_for_a_restated_period() -> None:
    f = _facts([
        {"tag": "Assets", "end": date(2020, 3, 31), "filed": date(2020, 5, 1), "val": 10.0,
         "accn": "a"},
        {"tag": "Assets", "end": date(2020, 3, 31), "filed": date(2021, 2, 1), "val": 12.0,
         "accn": "b", "form": "10-K"},
    ])
    assert en.known(f, date(2020, 6, 1), "USD")["val"].to_list() == [10.0]
    assert en.known(f, date(2021, 3, 1), "USD")["val"].to_list() == [12.0]


def test_sealed_year_facts_are_dropped(tmp_path) -> None:  # noqa: ANN001
    d = tmp_path / "facts"
    d.mkdir()
    _facts([
        {"tag": "Assets", "end": date(2024, 12, 31), "filed": date(2025, 2, 1), "val": 1.0},
        {"tag": "Assets", "end": date(2025, 6, 30), "filed": date(2026, 2, 1), "val": 2.0},
        {"tag": "Assets", "end": date(2024, 9, 30), "filed": date(2024, 11, 1), "val": 3.0},
    ]).write_parquet(d / "X.parquet")

    class _Cfg:
        facts = "facts"
    ctx = en.Ctx(root=tmp_path, cfg=_Cfg())  # type: ignore[arg-type]
    assert en.load_facts(ctx)["val"].to_list() == [3.0]


def test_tilt_clip_and_sector_totals() -> None:
    cap = np.array([50.0, 30.0, 20.0, 60.0, 40.0])
    sector = ["a", "a", "a", "b", "b"]
    z = np.array([3.0, 0.0, -3.0, 10.0, -1.0])
    w = en.tilt_weights(cap, z, sector, en.TiltCfg(strength=0.5, max_multiple=3.0))
    capw = cap / cap.sum()
    assert w.sum() == pytest.approx(1.0)
    assert w[:3].sum() == pytest.approx(capw[:3].sum())   # sector totals held at cap weight
    assert w[2] == 0.0                                     # 1 + 0.5*(-3) < 0 -> clipped to 0
    assert w[0] > capw[0] and w[1] < w[0]


def test_concentrated_buffer_keeps_held_names_until_exit_rank() -> None:
    sector = ["s"] * 10
    cap = np.ones(10)
    cc = en.ConcCfg(total_names=2, exit_multiple=1.5)  # k = 2 per sector here, exit beyond 3
    z = np.arange(10, 0, -1).astype(float)              # name 0 best ... name 9 worst
    first = en.concentrated_pick(z, cap, sector, set(), cc)
    assert first == {0, 1}
    z2 = z.copy()
    z2[1] = 7.5   # name 1 drops to rank 3: still inside the 1.5x buffer, kept
    assert en.concentrated_pick(z2, cap, sector, first, cc) == {0, 1}
    z3 = z.copy()
    z3[1] = 0.0   # name 1 drops to last: out, replaced by the best non-held name
    assert en.concentrated_pick(z3, cap, sector, first, cc) == {0, 2}


def test_sue_seasonal_random_walk() -> None:
    q = [date(2018, 3, 31), date(2018, 6, 30), date(2018, 9, 30), date(2018, 12, 31),
         date(2019, 3, 31), date(2019, 6, 30), date(2019, 9, 30), date(2019, 12, 31),
         date(2020, 3, 31), date(2020, 6, 30)]
    eps = dict(zip(q, [1.0, 1.0, 1.0, 1.0, 1.1, 1.2, 1.0, 1.3, 1.1, 2.0], strict=True))
    v = en.sue(eps, n=8, min_n=4)
    hist = [0.1, 0.2, 0.0, 0.3, 0.0]
    assert v == pytest.approx(0.8 / np.std(hist, ddof=1))
    assert en.sue(dict(list(eps.items())[:5]), n=8, min_n=4) is None


def test_market_cap_survives_a_split() -> None:
    """Shares counted before a 2:1 split, priced at that date; cap rolls with split-only prices."""
    dates = np.array([np.datetime64("2020-01-02") + np.timedelta64(i, "D") for i in range(3)])
    split_px = np.array([[50.0], [50.0], [52.0]])  # split-adjusted: pre-split 100 shows as 50
    data = en.Data(dates=dates, names=["X"], ret=np.zeros((3, 1)), split_px=split_px,
                   spy=np.zeros(3), cash=np.zeros(3), sector=["s"])
    sig = en.Signals(t=0, z={}, shares=np.array([1000.0]), share_px=np.array([100.0]),
                     share_split_px=np.array([50.0]), missing={})
    assert en.caps(data, sig, 0)[0] == pytest.approx(100_000.0)  # 1000 pre-split shares x $100
    assert en.caps(data, sig, 2)[0] == pytest.approx(104_000.0)  # +4% since, split ignored


def test_band_is_relative_to_active_share() -> None:
    dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(30)])
    rng = np.random.default_rng(0)
    data = en.Data(dates=dates, names=["a", "b"], ret=rng.normal(0, 0.01, (30, 2)),
                   split_px=np.ones((30, 2)), spy=np.zeros(30), cash=np.zeros(30),
                   sector=["s", "s"])
    tgt = np.array([0.6, 0.4])
    never = en.simulate(data, lambda t: tgt, 5, 25, 0.001, lambda t, x: 1.0)
    always = en.simulate(data, lambda t: tgt, 5, 25, 0.001, lambda t, x: 0.0)
    assert never.rebalances == 0 and always.rebalances >= 10  # spotted at t, traded at t+1


def test_ttm_steps_back_over_the_sealed_gap() -> None:
    from pathlib import Path

    from tc.config import load_config
    fc = load_config(Path(__file__).resolve().parents[1] / "config" / "config.yaml").financials
    q24 = {date(2024, 3, 31): 1.0, date(2024, 6, 30): 2.0, date(2024, 9, 30): 3.0,
           date(2024, 12, 31): 4.0}
    series = {**q24, date(2026, 3, 31): 100.0}  # 2025 quarters removed by the seal
    assert en.ttm(series, fc) == (10.0, date(2024, 12, 31))
    assert en.ttm({date(2024, 3, 31): 1.0}, fc) is None
