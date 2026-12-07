"""10-K / 10-Q table for the text_features node: the 95 names, filed 2016-2024 and 2026.

    uv run --env-file=.env python scripts/ingest_periodic_filings.py

Mechanical only (tc.data.periodic): filing timestamp, form, period of report, the comparable
filing (prior-year; for 2026 filings the one filed in 2024, pair_gap = 2y), and the raw text of
Item 1A (Risk Factors) and MD&A. No change or diff is computed here. Missing values are counted
with a status, never filled. Filings dated in the sealed year are dropped before anything else
and never requested. APA maps to Apache Corp's CIK before 2021-03-01 (register data.cik_map).
2015 filings that are the prior of a 2016 filing are extracted too (in_scope = false).
Sections extracted by an earlier run are reused (same documents, same rules).

Writes data/parquet/text_features/periodic_filings.parquet and
reports/text_features/periodic_coverage.md. Responses are cached on disk (rule 3).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx
import polars as pl

import decisions
from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import ARCHIVES_ROOT, SUBMISSIONS_URL, EdgarClient
from tc.data.fetch import Fetcher
from tc.data.filing_index import index_rows, names
from tc.data.http import RateLimiter
from tc.data.periodic import (
    PERIODIC_FORMS,
    extract_section,
    pair_prior,
    parse_report_date,
    report_dates,
    sections_for,
)
from tc.data.store import write_parquet

YEARS = (*range(2016, 2025), 2026)
OUT = ("parquet", "text_features", "periodic_filings.parquet")
REPORT = Path("reports/text_features/periodic_coverage.md")


EXTRACTED = ("doc_status", "risk_factors", "risk_factors_status", "mdna", "mdna_status")


def previous(root: Path) -> dict[str, dict]:
    """Sections already extracted by an earlier run, by accession (the rules have not changed)."""
    path = root.joinpath(*OUT)
    if not path.exists():
        return {}
    df = pl.read_parquet(path, columns=["accession", *EXTRACTED])
    return {r["accession"]: {k: r[k] for k in EXTRACTED} for r in df.iter_rows(named=True)}


def add_report_dates(fetcher: Fetcher, idx: pl.DataFrame) -> pl.DataFrame:
    """Period of report per accession, from the (cached) submissions JSON of each CIK."""
    want = set(idx["accession"].to_list())
    rep: dict[str, str] = {}
    for cik in idx["cik"].unique().to_list():
        name = f"CIK{cik:010d}.json"
        data = json.loads(fetcher.get("submissions", SUBMISSIONS_URL.format(name=name), {}).body)
        blocks = [data["filings"]["recent"]]
        for page in data["filings"].get("files", []):
            blocks.append(json.loads(fetcher.get(
                "submissions", SUBMISSIONS_URL.format(name=page["name"]), {}).body))
        for b in blocks:
            rep.update({a: r for a, r in report_dates(b).items() if a in want})
    return idx.with_columns(pl.col("accession").replace_strict(
        rep, default=None, return_dtype=pl.Utf8).alias("report_date_s"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--symbols", nargs="*", help="a subset, for a smoke run (no report written)")
    args = p.parse_args()
    cfg, secrets = startup(args.config)
    sealed = int(decisions.get("evaluation.sealed_year"))
    root = cfg.paths.data_dir
    syms = args.symbols or names(root)
    with httpx.Client(timeout=cfg.edgar.timeout_s, follow_redirects=True, headers={
            "User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"}) as http:
        fetcher = Fetcher(source="edgar", version=cfg.edgar.api_version,
                          cache=DiskCache(cfg.paths.cache_dir), client=http,
                          limiter=RateLimiter(cfg.edgar.max_rps),
                          max_retries=cfg.edgar.max_retries, refresh=False)
        edgar = EdgarClient(fetcher)
        cik_map = decisions.get("data.cik_map")
        idx = add_report_dates(fetcher, index_rows(root, edgar, syms, sealed, PERIODIC_FORMS,
                                                   cik_map).drop("items"))
        rows = []
        for sym in syms:
            g = [{**r, "report_date": parse_report_date(r.pop("report_date_s"))}
                 for r in idx.filter(pl.col("symbol") == sym).to_dicts()]
            rows += pair_prior(g, sealed)
        tbl = pl.DataFrame(rows, infer_schema_length=None).with_columns(
            pl.col("filing_date").dt.year().is_in(YEARS).alias("in_scope"))
        priors = set(tbl.filter(pl.col("in_scope"))["prior_accession"].drop_nulls().to_list())
        tbl = tbl.filter(pl.col("in_scope") | pl.col("accession").is_in(list(priors)))
        print(f"filings to extract: {tbl.height} ({tbl['in_scope'].sum()} in scope)", flush=True)
        done = previous(root)
        out = []
        for i, r in enumerate(tbl.iter_rows(named=True), 1):
            if r["accession"] in done:  # extracted by an earlier run: same document, same rules
                out.append({**r, **done[r["accession"]]})
                continue
            url = (f"{ARCHIVES_ROOT}/Archives/edgar/data/{r['cik']}/"
                   f"{r['accession'].replace('-', '')}/{r['primary_document']}")
            try:
                text = edgar.document_text(url)
                doc = "ok" if text else "missing_document"
            except Exception as exc:  # noqa: BLE001  counted, never filled
                text, doc = None, f"error: {type(exc).__name__}"
            rec = {**r, "doc_status": doc, "risk_factors": None, "risk_factors_status": None,
                   "mdna": None, "mdna_status": None}
            for sec in sections_for(r["form"]):
                body, st = extract_section(text, sec) if text else (None, "no_document")
                rec[sec.name], rec[f"{sec.name}_status"] = body, st
            out.append(rec)
            if i % 200 == 0:
                print(f"[{i}/{tbl.height}] {fetcher.stats}", flush=True)
        print(f"EDGAR {fetcher.stats}")
    res = (pl.DataFrame(out, infer_schema_length=None).drop("fy", "q")
           .sort("symbol", "acceptance_et"))
    assert not (res["filing_date"].dt.year() == sealed).any()
    if args.symbols:
        print(res.group_by("form", "pair_status", "risk_factors_status", "mdna_status").len()
              .sort("form").rows())
        print(res.select("accession", "form", "report_date", "prior_accession",
                         pl.col("risk_factors").str.len_chars().alias("rf"),
                         pl.col("mdna").str.len_chars().alias("md")).head(12).rows())
        return
    write_parquet(res, root.joinpath(*OUT))
    write_report(res, syms)


def write_report(res: pl.DataFrame, syms: list[str]) -> None:
    s = res.filter(pl.col("in_scope")).with_columns(pl.col("filing_date").dt.year().alias("year"))
    cov = (s.group_by("year").agg(
        pl.len().alias("filings"),
        (pl.col("form") == "10-K").sum().alias("10-K"),
        (pl.col("form") == "10-Q").sum().alias("10-Q"),
        (pl.col("pair_status") == "paired").sum().alias("with_pair"),
        (pl.col("pair_gap") == "2y").sum().alias("of_which_2y_gap"),
        (pl.col("doc_status") != "ok").sum().alias("document_failed"),
        (pl.col("risk_factors_status") != "ok").sum().alias("risk_factors_failed"),
        (pl.col("mdna_status") != "ok").sum().alias("mdna_failed"),
    ).sort("year"))
    status = s.group_by("pair_status").len().sort("pair_status")
    failed = (s.unpivot(on=["risk_factors_status", "mdna_status"], index="form")
              .group_by("form", "variable", "value").len().sort("form", "variable", "value"))
    lens = (s.unpivot(on=["risk_factors", "mdna"], index="form")
            .filter(pl.col("value").is_not_null())
            .with_columns(pl.col("value").str.len_chars().alias("chars"))
            .group_by("form", "variable").agg(
                pl.len().alias("extracted"),
                pl.col("chars").quantile(0.1).alias("chars_p10"),
                pl.col("chars").median().alias("chars_median"),
                (pl.col("chars") < 1000).sum().alias("under_1000_chars"))
            .sort("form", "variable"))
    lines = ["# text_features filings: coverage", "",
             f"Names: {len(syms)} asked, {s['symbol'].n_unique()} with filings in scope. "
             "Years: 2016-2024 and 2026 (2025 sealed, never requested).", "",
             "## Per year", "", _md(cov), "", "## Pair status", "", _md(status), "",
             "## Section status by form", "", _md(failed), "",
             "## Extracted section lengths", "",
             "Descriptive only: a very short section is often a table-of-contents line or an "
             "'incorporated by reference' note. Nothing is dropped or filled on this basis.", "",
             _md(lens), ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def _md(df: pl.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns)
    return head + "\n" + "\n".join("| " + " | ".join(str(v) for v in r) + " |" for r in df.rows())


if __name__ == "__main__":
    main()
