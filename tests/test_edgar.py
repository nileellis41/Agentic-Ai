import json
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest

from tc.data.edgar import (
    EdgarClient,
    EdgarError,
    parse_acceptance,
    parse_filing_index,
    parse_filings_block,
    select_earnings_filings,
    select_press_release,
)
from tests.conftest import make_fetcher


def block(rows: list[tuple[str, str, str, str, str]]) -> dict:
    return {
        "accessionNumber": [r[0] for r in rows],
        "form": [r[1] for r in rows],
        "filingDate": [r[2] for r in rows],
        "acceptanceDateTime": [r[3] for r in rows],
        "items": [r[4] for r in rows],
        "primaryDocument": ["d.htm"] * len(rows),
    }


RECENT = block([
    ("0000320193-19-000010", "8-K", "2019-01-29", "2019-01-29T16:30:52.000Z", "2.02,9.01"),
    ("0000320193-19-000011", "8-K", "2019-02-05", "2019-02-05T08:00:00.000Z", "5.02"),
    ("0000320193-19-000012", "10-Q", "2019-01-30", "2019-01-30T18:01:00.000Z", ""),
])
OLD = block([
    ("0000320193-12-000001", "8-K", "2012-10-25", "2012-10-25T16:31:00.000Z", "2.02,9.01"),
    ("0000320193-14-000001", "8-K/A", "2014-01-28", "2014-01-28T16:31:00.000Z", "2.02"),
    ("0000320193-14-000002", "8-K", "2014-01-27", "2014-01-27T16:31:00.000Z", "2.02,9.01"),
])

INDEX_HTML = """
<table class="tableFile" summary="Document Format Files">
<tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr>
<tr><td>1</td><td>8-K</td><td><a href="/ix?doc=/Archives/edgar/data/320193/x/a8-k.htm">a8-k.htm</a></td><td>8-K</td><td>30</td></tr>
<tr><td>2</td><td>EX-99.2</td><td><a href="/Archives/edgar/data/320193/x/ex992.htm">ex992.htm</a></td><td>EX-99.2</td><td>10</td></tr>
<tr><td>3</td><td>PRESS RELEASE</td><td><a href="/Archives/edgar/data/320193/x/ex991.htm">ex991.htm</a></td><td>EX-99.1</td><td>20</td></tr>
</table>
<table summary="Data Files"><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr></table>
"""


def test_acceptance_is_parsed_as_wall_clock() -> None:
    # UTC to Eastern, across daylight saving: standard is -5h, daylight is -4h.
    assert parse_acceptance("2019-01-29T21:08:52.000Z") == datetime(2019, 1, 29, 16, 8, 52)
    assert parse_acceptance("2019-07-15T10:30:58.000Z") == datetime(2019, 7, 15, 6, 30, 58)
    with pytest.raises(EdgarError):
        parse_acceptance("29/01/2019")


def test_select_earnings_filings_filters_item_form_and_range() -> None:
    filings = parse_filings_block(RECENT, 320193) + parse_filings_block(OLD, 320193)
    got = select_earnings_filings(filings, "2.02", ["8-K"], date(2013, 1, 1), date(2025, 12, 31))
    assert [f.accession for f in got] == ["0000320193-14-000002", "0000320193-19-000010"]
    assert got[1].items == ["2.02", "9.01"]


def test_index_parse_and_press_release_priority() -> None:
    docs = parse_filing_index(INDEX_HTML)
    assert [d.doc_type for d in docs] == ["8-K", "EX-99.2", "EX-99.1"]
    assert docs[0].url == "https://www.sec.gov/Archives/edgar/data/320193/x/a8-k.htm"
    pick = select_press_release(docs, ["EX-99.1", "EX-99"])
    assert pick is not None and pick.document == "ex991.htm"
    assert select_press_release(docs, ["EX-99"]) is None


def test_client_pages_through_older_filing_files(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        name = req.url.path.rsplit("/", 1)[-1]
        if name == "CIK0000320193.json":
            return httpx.Response(200, json={"filings": {
                "recent": RECENT, "files": [{"name": "CIK0000320193-submissions-001.json"}],
            }})
        if name == "CIK0000320193-submissions-001.json":
            return httpx.Response(200, text=json.dumps(OLD))
        return httpx.Response(404)

    client = EdgarClient(make_fetcher(tmp_path, handler, source="edgar"))
    assert len(client.filings(320193)) == 6
