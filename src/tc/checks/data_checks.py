"""Phase 2 data checks -> reports/data_checks.md. Reads parquet only; makes no network calls.

No returns are computed here, so the 2025 holdout is untouched (bar presence only).
"""

from __future__ import annotations

import bisect
import json
import random
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

import polars as pl

from tc.config import Config, IndexChange
from tc.data.ingest import INGEST_LOG
from tc.data.store import read_dataset

Status = Literal["PASS", "FAIL"]


@dataclass(frozen=True)
class CheckResult:
    number: int
    title: str
    status: Status
    summary: str
    body_md: str


# ---- helpers ---------------------------------------------------------------------------------


class TradingCalendar:
    """Trading days = dates with a benchmark bar."""

    def __init__(self, days: list[date]) -> None:
        if not days:
            raise ValueError("empty trading calendar")
        self.days = sorted(set(days))

    def index_on_or_after(self, d: date) -> int | None:
        i = bisect.bisect_left(self.days, d)
        return i if i < len(self.days) else None

    def day(self, i: int) -> date | None:
        return self.days[i] if 0 <= i < len(self.days) else None


def md_table(df: pl.DataFrame) -> str:
    if df.is_empty():
        return "_(no rows)_"
    head = "| " + " | ".join(df.columns) + " |"
    sep = "|" + "---|" * len(df.columns)
    rows = ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in df.iter_rows()]
    return "\n".join([head, sep, *rows])


def _fmt(v: object) -> str:
    if isinstance(v, float):
        return f"{v:.3f}"
    return "" if v is None else str(v)


def reported_events(earnings: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    """FMP earnings rows inside the study range that have a reported EPS."""
    return earnings.filter(
        pl.col("date").is_between(start, end) & pl.col("eps_actual").is_not_null()
    ).sort(["symbol", "date"])


def latest_log(log: pl.DataFrame) -> pl.DataFrame:
    return log.filter(pl.col("run_ts") == log["run_ts"].max())


# ---- check 1 ---------------------------------------------------------------------------------


def check_consensus(events: pl.DataFrame, min_share: float) -> CheckResult:
    title = "Consensus EPS coverage by year"
    if events.is_empty():
        return CheckResult(1, title, "FAIL", "no reported events ingested", "")
    by_year = (
        events.group_by(pl.col("date").dt.year().alias("year"))
        .agg(
            pl.len().alias("events"),
            pl.col("eps_estimated").is_not_null().sum().alias("with_estimate"),
            pl.col("revenue_estimated").is_not_null().sum().alias("with_rev_estimate"),
        )
        .with_columns((pl.col("with_estimate") / pl.col("events")).alias("share"))
        .sort("year")
    )
    worst = by_year["share"].min()
    status: Status = "PASS" if worst is not None and worst >= min_share else "FAIL"
    summary = f"lowest yearly share {worst:.1%} (threshold {min_share:.0%})"
    return CheckResult(1, title, status, summary, md_table(by_year))


# ---- check 2 ---------------------------------------------------------------------------------


def check_transcripts(log: pl.DataFrame) -> CheckResult:
    title = "Transcript coverage and call times"
    rows = log.filter(pl.col("dataset") == "transcripts")
    counts = rows.group_by("status").agg(pl.len().alias("symbols")).sort("status")
    if rows.is_empty():
        return CheckResult(2, title, "FAIL", "transcripts not ingested", "")
    if (rows["status"] == "restricted").all():
        return CheckResult(
            2, title, "FAIL",
            "FMP plan restricts transcript endpoints (HTTP 402); coverage and call times unknown",
            md_table(counts),
        )
    return CheckResult(
        2, title, "FAIL",
        "transcript dates available but bodies and call-time fields are not yet parsed; "
        "verify the response shape, then extend this check",
        md_table(counts),
    )


# ---- check 3 ---------------------------------------------------------------------------------


def _hour_bucket(ts: datetime) -> str:
    t = ts.time()
    if t < datetime.strptime("06:00", "%H:%M").time():
        return "a. 00:00-06:00"
    if t < datetime.strptime("09:30", "%H:%M").time():
        return "b. 06:00-09:30 (pre-open)"
    if t < datetime.strptime("16:00", "%H:%M").time():
        return "c. 09:30-16:00 (session)"
    if t < datetime.strptime("17:30", "%H:%M").time():
        return "d. 16:00-17:30 (post-close)"
    return "e. 17:30-24:00"


def match_event(
    symbol: str, fmp_date: date, filings: pl.DataFrame, cal: TradingCalendar, search_days: int
) -> tuple[str, int | None, datetime | None]:
    """Nearest 8-K 2.02 by calendar days; distance in trading days (first session on/after)."""
    lo, hi = fmp_date - timedelta(days=search_days), fmp_date + timedelta(days=search_days)
    cands = filings.filter(
        (pl.col("symbol") == symbol)
        & pl.col("acceptance_et").dt.date().is_between(lo, hi)
    )
    if cands.is_empty():
        return "no_filing", None, None
    acc = min(cands["acceptance_et"].to_list(), key=lambda ts: abs((ts.date() - fmp_date).days))
    i_acc, i_fmp = cal.index_on_or_after(acc.date()), cal.index_on_or_after(fmp_date)
    if i_acc is None or i_fmp is None:
        return "outside_calendar", None, acc
    return "matched", i_acc - i_fmp, acc


def check_edgar_match(
    events: pl.DataFrame, filings: pl.DataFrame | None, cal: TradingCalendar, cfg: Config
) -> CheckResult:
    title = "EDGAR 8-K Item 2.02 vs FMP earnings dates"
    c = cfg.checks
    if filings is None or filings.is_empty():
        return CheckResult(3, title, "FAIL", "no EDGAR 8-K data ingested", "")
    rng = random.Random(c.seed)
    idx = sorted(rng.sample(range(events.height), min(c.edgar_match_sample, events.height)))
    sample = events[idx]
    outcomes, mismatches = Counter(), []
    for sym, d in sample.select("symbol", "date").iter_rows():
        kind, dist, acc = match_event(sym, d, filings, cal, c.edgar_match_search_days)
        ok = kind == "matched" and dist is not None and abs(dist) <= c.edgar_match_max_trading_days
        outcomes["within" if ok else kind if kind != "matched" else "too_far"] += 1
        if not ok:
            mismatches.append({"symbol": sym, "fmp_date": d, "outcome": kind,
                               "trading_days": dist, "acceptance_et": acc})
    n = sample.height
    share = outcomes["within"] / n
    status: Status = "PASS" if share >= c.edgar_match_min_share else "FAIL"

    hours = Counter(_hour_bucket(ts) for ts in filings["acceptance_et"].to_list())
    hours_df = pl.DataFrame(
        {"acceptance_time_et": list(hours), "filings": list(hours.values())}
    ).sort("acceptance_time_et")
    exhibit_df = filings.group_by("exhibit_status").agg(pl.len().alias("filings")).sort(
        "exhibit_status"
    )
    body = "\n\n".join([
        f"Sample: {n} of {events.height} reported events (seed {c.seed}). "
        f"Within {c.edgar_match_max_trading_days} trading day: {outcomes['within']} "
        f"({share:.1%}); threshold {c.edgar_match_min_share:.0%}.",
        md_table(pl.DataFrame({"outcome": list(outcomes), "events": list(outcomes.values())})),
        "**Mismatches**",
        md_table(pl.DataFrame(mismatches)) if mismatches else "_(none)_",
        "**Acceptance time of day, Eastern (all 8-K 2.02 filings).** `acceptanceDateTime` is read "
        "as UTC and converted, so nearly all filings should fall pre-open or post-close; a large "
        "share in 09:30-16:00 would mean the conversion is wrong.",
        md_table(hours_df),
        "**Press-release exhibit status**",
        md_table(exhibit_df),
    ])
    return CheckResult(3, title, status, f"{share:.1%} within tolerance on {n} events", body)


# ---- check 4 ---------------------------------------------------------------------------------


def _constituent_hit(rows: list[dict], ch: IndexChange, tol: int) -> bool:
    field = "symbol" if ch.change == "added" else "removedTicker"
    for r in rows:
        if "date" not in r or field not in r:
            raise KeyError(f"constituent record lacks {field!r} or 'date': {sorted(r)}")
        days_off = abs((date.fromisoformat(r["date"][:10]) - ch.date).days)
        if r[field] == ch.symbol and days_off <= tol:
            return True
    return False


def check_constituents(constituents: pl.DataFrame | None, cfg: Config) -> CheckResult:
    title = "Constituent history vs known index changes"
    c = cfg.checks
    known = pl.DataFrame([k.model_dump() for k in c.known_index_changes])
    note = "" if c.known_index_changes_verified else (
        "\n\n_The known-change list in config is unverified (from memory); confirm it._"
    )
    if constituents is None:
        return CheckResult(
            4, title, "FAIL",
            "FMP plan restricts historical constituents (HTTP 402); no point-in-time universe",
            md_table(known) + note,
        )
    rows = [json.loads(s) for s in constituents["raw_json"].to_list()]
    tol = c.index_change_tolerance_days
    found = [_constituent_hit(rows, ch, tol) for ch in c.known_index_changes]
    table = known.with_columns(pl.Series("found", found))
    status: Status = "PASS" if all(found) else "FAIL"
    summary = f"{sum(found)}/{len(found)} reproduced"
    return CheckResult(4, title, status, summary, md_table(table) + note)


# ---- check 5 ---------------------------------------------------------------------------------


def event_days(fmp_date: date, cal: TradingCalendar) -> list[date] | None:
    """Prior session, event session, next session: covers both BMO and AMC timing."""
    i = cal.index_on_or_after(fmp_date)
    if i is None:
        return None
    days = [cal.day(i - 1), cal.day(i), cal.day(i + 1)]
    return None if any(d is None for d in days) else days  # type: ignore[return-value]


def check_bars(
    events: pl.DataFrame, prices: pl.DataFrame | None, benchmark: str, cal: TradingCalendar
) -> CheckResult:
    title = "Open and close present around every event"
    if prices is None:
        return CheckResult(5, title, "FAIL", "no prices ingested", "")
    have = {
        (s, d)
        for s, d, o, c in prices.select("symbol", "date", "open", "close").iter_rows()
        if o is not None and c is not None
    }
    gaps, outside = [], 0
    for sym, d in events.select("symbol", "date").iter_rows():
        days = event_days(d, cal)
        if days is None:
            outside += 1
            continue
        missing = [f"{s}:{day}" for s in (sym, benchmark) for day in days if (s, day) not in have]
        if missing:
            gaps.append({"symbol": sym, "fmp_date": d, "missing": ", ".join(missing)})
    status: Status = "PASS" if not gaps and not outside else "FAIL"
    summary = f"{len(gaps)} events with gaps, {outside} outside the price range, of {events.height}"
    body = md_table(pl.DataFrame(gaps)) if gaps else "_(no gaps)_"
    return CheckResult(5, title, status, summary, body)


# ---- report ----------------------------------------------------------------------------------


def run_checks(cfg: Config) -> list[CheckResult]:
    data = cfg.paths.data_dir
    log = read_dataset(data, INGEST_LOG)
    earnings = read_dataset(data, "fmp_earnings")
    prices = read_dataset(data, "prices")
    if log is None or earnings is None or prices is None:
        raise FileNotFoundError("ingest output missing; run scripts/ingest.py first")
    log = latest_log(log)
    bench = prices.filter(pl.col("symbol") == cfg.universe.benchmark)
    cal = TradingCalendar(bench["date"].to_list())
    events = reported_events(
        earnings.filter(pl.col("symbol").is_in(cfg.universe.symbols)),
        cfg.date_range.start, cfg.date_range.end,
    )
    return [
        check_consensus(events, cfg.checks.consensus_min_share),
        check_transcripts(log),
        check_edgar_match(events, read_dataset(data, "edgar_8k"), cal, cfg),
        check_constituents(read_dataset(data, "constituents"), cfg),
        check_bars(events, prices, cfg.universe.benchmark, cal),
    ]


def render_report(cfg: Config, results: list[CheckResult], log: pl.DataFrame) -> str:
    log = latest_log(log)
    ingest_summary = (
        log.group_by("dataset", "status").agg(pl.len().alias("symbols"), pl.col("n_rows").sum())
        .sort("dataset", "status")
    )
    lines = [
        "---",
        "confirmed: false",
        f"generated_at: {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"ingest_run_ts: {log['run_ts'][0]}",
        f"universe: [{', '.join(cfg.universe.symbols)}]",
        "---",
        "",
        "# Phase 2 data checks",
        "",
        "Set `confirmed: true` above only after review; Phase 3 waits for it.",
        "",
        "Universe is the configured target list, not point-in-time S&P 500 membership "
        "(see check 4).",
        "",
        "| # | Check | Status | Summary |",
        "|---|---|---|---|",
        *[f"| {r.number} | {r.title} | {r.status} | {r.summary} |" for r in results],
        "",
        "## Ingest summary (latest run)",
        "",
        md_table(ingest_summary),
    ]
    for r in results:
        lines += ["", f"## {r.number}. {r.title}: {r.status}", "", r.summary, "", r.body_md]
    return "\n".join(lines).rstrip() + "\n"


def write_report(cfg: Config, results: list[CheckResult]) -> Path:
    log = read_dataset(cfg.paths.data_dir, INGEST_LOG)
    assert log is not None
    path = cfg.paths.reports_dir / "data_checks.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(cfg, results, log), encoding="utf-8")
    return path
