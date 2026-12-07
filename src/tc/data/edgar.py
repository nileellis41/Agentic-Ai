"""SEC EDGAR client: ticker -> CIK, 8-K Item 2.02 filings, press-release exhibit text.

acceptanceDateTime in the submissions JSON is UTC, as its trailing "Z" says. Verified 2026-11-02
on live MSFT and JPM filings: read as UTC, all 52 MSFT releases land at 16:xx ET and JPM's at
06:30 to 07:xx ET. We convert and store naive `acceptance_et`; data check 3 reports the hours.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from typing import Any

import polars as pl
from pydantic import BaseModel

from tc.data.fetch import Fetcher
from tc.data.text import html_to_text
from tc.data.xbrl import CONCEPT_URL, parse_concept, parse_sic

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVES_ROOT = "https://www.sec.gov"
INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{acc}-index.htm"
SHARES_CONCEPT_URL = (
    "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/dei/"
    "EntityCommonStockSharesOutstanding.json"
)
EASTERN = "America/New_York"

_ACCEPTANCE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?Z?$")


class Filing(BaseModel):
    cik: int
    accession: str
    form: str
    filing_date: date
    acceptance_et: datetime
    items: list[str]
    primary_document: str


class IndexDoc(BaseModel):
    seq: str
    description: str
    document: str
    doc_type: str
    url: str | None


class EdgarError(RuntimeError):
    pass


def _acceptance_utc(value: str) -> datetime:
    m = _ACCEPTANCE_RE.match(value.strip())
    if not m:
        raise EdgarError(f"unrecognized acceptanceDateTime: {value!r}")
    return datetime.fromisoformat(m.group(1))


def _utc_to_eastern(values: list[datetime]) -> list[datetime]:
    """Polars carries its own tz database; stdlib zoneinfo has none on Windows."""
    return (
        pl.Series(values, dtype=pl.Datetime("us"))
        .dt.replace_time_zone("UTC")
        .dt.convert_time_zone(EASTERN)
        .dt.replace_time_zone(None)
        .to_list()
    )


def utc_to_eastern(value: datetime) -> datetime:
    """Naive UTC (or aware, any zone) -> naive US Eastern wall-clock."""
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return _utc_to_eastern([value])[0]


def parse_acceptance(value: str) -> datetime:
    return _utc_to_eastern([_acceptance_utc(value)])[0]


def parse_ticker_map(body: str) -> dict[str, int]:
    data = json.loads(body)
    return {row["ticker"].upper(): int(row["cik_str"]) for row in data.values()}


def parse_filings_block(block: dict[str, list[Any]], cik: int) -> list[Filing]:
    """Parse one columnar block (filings.recent, or a filings.files[] page)."""
    n = len(block["accessionNumber"])
    accepted = _utc_to_eastern([_acceptance_utc(v) for v in block["acceptanceDateTime"]])
    out = []
    for i in range(n):
        items_raw = block["items"][i] or ""
        out.append(
            Filing(
                cik=cik,
                accession=block["accessionNumber"][i],
                form=block["form"][i],
                filing_date=date.fromisoformat(block["filingDate"][i]),
                acceptance_et=accepted[i],
                items=[s.strip() for s in items_raw.split(",") if s.strip()],
                primary_document=block["primaryDocument"][i],
            )
        )
    return out


def select_earnings_filings(
    filings: list[Filing], item: str, forms: list[str], start: date, end: date
) -> list[Filing]:
    keep = [
        f
        for f in filings
        if f.form in forms and item in f.items and start <= f.acceptance_et.date() <= end
    ]
    return sorted(keep, key=lambda f: f.acceptance_et)


class _IndexParser(HTMLParser):
    """Collect every table row as [(text, href)] cells."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[tuple[str, str | None]]]] = []
        self._cell: list[str] | None = None
        self._href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables:
            self._cell, self._href = [], None
        elif tag == "a" and self._cell is not None and self._href is None:
            self._href = dict(attrs).get("href")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self.tables and self.tables[-1]:
            self.tables[-1][-1].append((" ".join("".join(self._cell).split()), self._href))
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _absolute(href: str | None) -> str | None:
    if not href:
        return None
    href = href.removeprefix("/ix?doc=")
    return href if href.startswith("http") else ARCHIVES_ROOT + href


def parse_filing_index(html: str) -> list[IndexDoc]:
    """Rows of the "Document Format Files" table (first table whose header has a Type column)."""
    parser = _IndexParser()
    parser.feed(html)
    for table in parser.tables:
        if not table:
            continue
        header = [text.lower() for text, _ in table[0]]
        if "type" not in header or "document" not in header:
            continue
        col = {name: header.index(name) for name in ("seq", "description", "document", "type")}
        docs = []
        for row in table[1:]:
            if len(row) < len(header):
                continue
            docs.append(
                IndexDoc(
                    seq=row[col["seq"]][0],
                    description=row[col["description"]][0],
                    document=row[col["document"]][0],
                    doc_type=row[col["type"]][0].upper(),
                    url=_absolute(row[col["document"]][1]),
                )
            )
        return docs
    raise EdgarError("filing index has no document table")


def select_press_release(docs: list[IndexDoc], accepted_types: list[str]) -> IndexDoc | None:
    """First document whose type is in accepted_types, in config priority order.

    Returns None when nothing matches; the caller records that as missing.
    """
    for wanted in accepted_types:
        for doc in docs:
            if doc.doc_type == wanted.upper() and doc.url:
                return doc
    return None


def parse_shares_outstanding(body: str) -> list[dict[str, Any]]:
    """dei cover-page share counts with the date each was filed, so reads can be point-in-time.

    Filers that report by share class have no undimensioned fact, so the concept is absent.
    """
    return [
        {"filed": date.fromisoformat(r["filed"]), "end": date.fromisoformat(r["end"]),
         "shares": float(r["val"])}
        for r in json.loads(body).get("units", {}).get("shares", [])
    ]


class EdgarClient:
    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher

    def _body(self, endpoint: str, url: str) -> tuple[int, str]:
        resp = self._fetcher.get(endpoint, url, {})
        return resp.status, resp.body

    def ticker_map(self) -> dict[str, int]:
        status, body = self._body("company_tickers", TICKERS_URL)
        if status != 200:
            raise EdgarError(f"company_tickers.json: HTTP {status}")
        return parse_ticker_map(body)

    def filings(self, cik: int) -> list[Filing]:
        """All filings: filings.recent plus every older page in filings.files[]."""
        name = f"CIK{cik:010d}.json"
        status, body = self._body("submissions", SUBMISSIONS_URL.format(name=name))
        if status != 200:
            raise EdgarError(f"submissions {name}: HTTP {status}")
        data = json.loads(body)
        out = parse_filings_block(data["filings"]["recent"], cik)
        for page in data["filings"].get("files", []):
            pstatus, pbody = self._body("submissions", SUBMISSIONS_URL.format(name=page["name"]))
            if pstatus != 200:
                raise EdgarError(f"submissions page {page['name']}: HTTP {pstatus}")
            out.extend(parse_filings_block(json.loads(pbody), cik))
        return out

    def recent_filings(self, cik: int) -> list[Filing]:
        """filings.recent only, under its own endpoint name, so a live poll can refresh it
        without overwriting the cached full history that ingest reads."""
        name = f"CIK{cik:010d}.json"
        status, body = self._body("submissions_live", SUBMISSIONS_URL.format(name=name))
        if status != 200:
            raise EdgarError(f"submissions {name}: HTTP {status}")
        return parse_filings_block(json.loads(body)["filings"]["recent"], cik)

    def press_release(
        self, filing: Filing, accepted_types: list[str]
    ) -> tuple[str, IndexDoc | None, str | None]:
        """(exhibit_status, document, text). Status is ok, missing_index, no_press_release or
        missing_document; only ok carries text."""
        docs = self.filing_index(filing)
        if docs is None:
            return "missing_index", None, None
        doc = select_press_release(docs, accepted_types)
        if doc is None:
            return "no_press_release", None, None
        text = self.document_text(doc.url or "")
        return ("missing_document" if text is None else "ok"), doc, text

    def shares_outstanding(self, cik: int) -> list[dict[str, Any]] | None:
        """None if the concept is 404 (recorded by the caller as missing)."""
        status, body = self._body("companyconcept", SHARES_CONCEPT_URL.format(cik=cik))
        if status == 404:
            return None
        if status != 200:
            raise EdgarError(f"companyconcept {cik}: HTTP {status}")
        return parse_shares_outstanding(body)

    def concept_facts(
        self, cik: int, tag: str, symbol: str, taxonomy: str = "us-gaap"
    ) -> list[dict[str, Any]] | None:
        """All as-filed facts for one XBRL tag. None if the company never used the tag (404)."""
        url = CONCEPT_URL.format(cik=cik, taxonomy=taxonomy, tag=tag)
        status, body = self._body("companyconcept", url)
        if status == 404:
            return None
        if status != 200:
            raise EdgarError(f"companyconcept {cik} {tag}: HTTP {status}")
        return parse_concept(body, symbol, cik)

    def sic(self, cik: int) -> tuple[int | None, str | None]:
        """SIC from the same cached submissions JSON that `filings` reads."""
        name = f"CIK{cik:010d}.json"
        status, body = self._body("submissions", SUBMISSIONS_URL.format(name=name))
        if status != 200:
            raise EdgarError(f"submissions {name}: HTTP {status}")
        return parse_sic(body)

    def filing_index(self, filing: Filing) -> list[IndexDoc] | None:
        """None if the index page is 404 (recorded by the caller as missing)."""
        url = INDEX_URL.format(
            cik=filing.cik, acc_nodash=filing.accession.replace("-", ""), acc=filing.accession
        )
        status, body = self._body("filing_index", url)
        if status == 404:
            return None
        if status != 200:
            raise EdgarError(f"index {filing.accession}: HTTP {status}")
        return parse_filing_index(body)

    def document_text(self, url: str) -> str | None:
        status, body = self._body("document", url)
        if status == 404:
            return None
        if status != 200:
            raise EdgarError(f"document {url}: HTTP {status}")
        return html_to_text(body) if "<" in body[:2000] else body
