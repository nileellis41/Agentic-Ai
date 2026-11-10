"""Ingest -> checks -> report on mocked FMP and EDGAR, including plan-restricted endpoints."""

from datetime import date, timedelta
from pathlib import Path

import httpx
import polars as pl

from tc.checks.data_checks import run_checks, write_report
from tc.config import Config
from tc.data.edgar import EdgarClient
from tc.data.fmp import FmpClient
from tc.data.ingest import resolve_cik, run_ingest
from tc.data.store import connect, read_dataset
from tests.conftest import make_fetcher

RESTRICTED = {"historical-sp500-constituent", "earning-call-transcript-dates", "news/stock"}


def trading_days(start: date, end: date) -> list[date]:
    n = (end - start).days + 1
    return [start + timedelta(i) for i in range(n) if (start + timedelta(i)).weekday() < 5]


def fmp_handler(req: httpx.Request) -> httpx.Response:
    endpoint = req.url.path.removeprefix("/stable/")
    sym = req.url.params.get("symbol", "")
    if endpoint in RESTRICTED:
        return httpx.Response(402, text="Restricted Endpoint")
    if endpoint == "earnings":
        return httpx.Response(200, json=[{
            "symbol": sym, "date": "2019-01-29", "epsActual": 4.18, "epsEstimated": 4.17,
            "revenueActual": 8.4e10, "revenueEstimated": 8.4e10, "time": None,
            "periodEnding": "2018-12-29", "fiscalPeriod": "Q1", "fiscalYear": 2019,
            "confirmed": True, "lastUpdated": "2019-01-30",
        }])
    if endpoint.startswith("historical-price-eod/"):
        days = trading_days(date(2019, 1, 1), date(2019, 3, 1))
        if endpoint.endswith("full"):
            return httpx.Response(200, json=[
                {"symbol": sym, "date": d.isoformat(), "open": 1, "high": 1, "low": 1,
                 "close": 1, "volume": 10} for d in reversed(days)])
        return httpx.Response(200, json=[
            {"symbol": sym, "date": d.isoformat(), "adjOpen": 4, "adjHigh": 4, "adjLow": 4,
             "adjClose": 4, "volume": 10} for d in reversed(days)])
    if endpoint == "profile":
        return httpx.Response(200, json=[{"symbol": sym, "companyName": "Apple Inc.",
                                          "cik": "0000320193", "ipoDate": "1980-12-12"}])
    if endpoint == "splits":
        return httpx.Response(200, json=[])
    return httpx.Response(404)


def edgar_handler(req: httpx.Request) -> httpx.Response:
    path = req.url.path
    if path.endswith("company_tickers.json"):
        return httpx.Response(200, json={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "x"}})
    if path.endswith("CIK0000320193.json"):
        return httpx.Response(200, json={"filings": {"files": [], "recent": {
            "accessionNumber": ["0000320193-19-000010"], "form": ["8-K"],
            "filingDate": ["2019-01-29"], "acceptanceDateTime": ["2019-01-29T16:30:52.000Z"],
            "items": ["2.02,9.01"], "primaryDocument": ["a8-k.htm"]}}})
    if path.endswith("-index.htm"):
        return httpx.Response(200, text=(
            "<table><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th></tr>"
            '<tr><td>2</td><td>PR</td><td><a href="/Archives/x/ex991.htm">ex991.htm</a></td>'
            "<td>EX-99.1</td></tr></table>"))
    if path.endswith("ex991.htm"):
        return httpx.Response(200, text="<p>Apple reports record revenue</p>")
    return httpx.Response(404)


def small_cfg(cfg: Config) -> Config:
    universe = cfg.universe.model_copy(update={"symbols": ["AAPL"]})
    return cfg.model_copy(update={
        "universe": universe, "lookback_start": date(2019, 1, 1),
        "date_range": cfg.date_range.model_copy(update={"end": date(2019, 3, 1)}),
    })


def run(cfg: Config, tmp: Path) -> tuple[pl.DataFrame, int, int]:
    fmp_f = make_fetcher(tmp, fmp_handler, source="fmp", secret_values=("KEY",))
    ed_f = make_fetcher(tmp, edgar_handler, source="edgar")
    fmp = FmpClient(fmp_f, "https://fmp/stable", "KEY")
    log = run_ingest(cfg, fmp, EdgarClient(ed_f), ["AAPL"])
    return log, fmp_f.stats.network + ed_f.stats.network, fmp_f.stats.cache_hits


def test_ingest_then_checks(cfg: Config, tmp_path: Path) -> None:
    cfg = small_cfg(cfg)
    log, network, _ = run(cfg, tmp_path)
    status = {(r["dataset"], r["status"]) for r in log.iter_rows(named=True)}
    assert ("transcripts", "restricted") in status and ("news", "restricted") in status
    assert ("constituents", "restricted") in status and ("edgar_8k", "ok") in status

    edgar = read_dataset(cfg.paths.data_dir, "edgar_8k")
    assert edgar is not None and edgar["text"][0] == "Apple reports record revenue"
    con = connect(cfg.paths.data_dir)
    assert con.execute("select count(*) from prices where symbol = 'SPY'").fetchone()[0] > 0

    # Second run is served entirely from cache.
    _, network2, hits = run(cfg, tmp_path)
    assert network > 0 and network2 == 0 and hits > 0

    results = {r.number: r.status for r in run_checks(cfg)}
    assert results == {1: "PASS", 2: "FAIL", 3: "PASS", 4: "FAIL", 5: "PASS"}
    report = write_report(cfg, run_checks(cfg)).read_text(encoding="utf-8")
    assert report.startswith("---\nconfirmed: false\n")
    assert "KEY" not in "".join(p.read_text() for p in (tmp_path / "cache").rglob("*.json"))


def test_resolve_cik_prefers_edgar_then_fmp() -> None:
    assert resolve_cik("AAPL", {"AAPL": 1}, 2) == (1, "edgar_company_tickers")
    assert resolve_cik("OLD", {}, 2) == (2, "fmp_profile")
    try:
        resolve_cik("OLD", {}, None)
    except LookupError:
        pass
    else:
        raise AssertionError("expected LookupError")


def test_report_lists_restriction(cfg: Config, tmp_path: Path) -> None:
    cfg = small_cfg(cfg)
    run(cfg, tmp_path)
    text = write_report(cfg, run_checks(cfg)).read_text(encoding="utf-8")
    assert "HTTP 402" in text and "universe: [AAPL]" in text
