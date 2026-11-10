from datetime import date
from pathlib import Path

import httpx
import pytest

from tc.data.fmp import FmpClient, FmpError, FmpStatus
from tc.data.ingest import earnings_frame, prices_frame
from tests.conftest import make_fetcher


def client(tmp_path: Path, status: int, body: str) -> FmpClient:
    f = make_fetcher(tmp_path, lambda r: httpx.Response(status, text=body), source="fmp")
    return FmpClient(f, "https://fmp/stable", "KEY")


def test_402_is_restricted_not_error(tmp_path: Path) -> None:
    res = client(tmp_path, 402, "Restricted Endpoint: ...").transcript_dates("AAPL")
    assert res.status is FmpStatus.RESTRICTED and res.records == []


def test_empty_list_is_empty(tmp_path: Path) -> None:
    assert client(tmp_path, 200, "[]").splits("AAPL").status is FmpStatus.EMPTY


def test_error_object_raises(tmp_path: Path) -> None:
    with pytest.raises(FmpError):
        client(tmp_path, 200, '{"Error Message": "Invalid API KEY"}').profile("AAPL")


def test_earnings_request_never_sends_limit(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, text="[]")

    FmpClient(make_fetcher(tmp_path, handler), "https://fmp/stable", "KEY").earnings("AAPL")
    assert "limit" not in seen[0].url.params and seen[0].url.params["symbol"] == "AAPL"


EARNINGS = [{
    "symbol": "AAPL", "date": "2019-01-29", "epsActual": 4.18, "epsEstimated": 4.17,
    "revenueActual": 84310000000, "revenueEstimated": 84000000000, "time": None,
    "periodEnding": "2018-12-29", "fiscalPeriod": "Q1", "fiscalYear": 2019,
    "confirmed": True, "lastUpdated": "2019-01-30",
}]


def test_earnings_frame_maps_fields() -> None:
    df = earnings_frame("AAPL", EARNINGS)
    row = df.row(0, named=True)
    assert row["date"] == date(2019, 1, 29) and row["eps_estimated"] == 4.17
    assert row["time"] is None and row["fiscal_period"] == "Q1"


def test_earnings_frame_rejects_missing_field() -> None:
    bad = [{k: v for k, v in EARNINGS[0].items() if k != "epsEstimated"}]
    with pytest.raises(KeyError, match="epsEstimated"):
        earnings_frame("AAPL", bad)


def test_unadjusted_prices_use_adj_named_fields() -> None:
    rec = [{"symbol": "AAPL", "date": "2019-02-01", "adjOpen": 166.96, "adjHigh": 169,
            "adjLow": 165.92, "adjClose": 166.52, "volume": 32668138}]
    row = prices_frame("AAPL", rec, "unadjusted").row(0, named=True)
    assert (row["open"], row["close"]) == (166.96, 166.52)
