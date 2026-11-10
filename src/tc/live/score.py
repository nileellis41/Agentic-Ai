"""Live scoring: find new Item 2.02 8-Ks, set each one's decision time, and match consensus.

Timing mirrors the backtest's `decision_index`: a release before the open is decided at that
day's open, one after the close at the next session's open, and an intraday one is excluded.
Unlike the backtest, the close is 13:00 on early-close days.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from tc.config import LiveConfig
from tc.data.edgar import Filing
from tc.events.build import CLOSE_TIME, OPEN_TIME

EARLY_CLOSE_TIME = time(13, 0)


@dataclass(frozen=True)
class LiveCalendar:
    holidays: frozenset[date]
    early_closes: frozenset[date]

    @classmethod
    def from_config(cls, cfg: LiveConfig) -> LiveCalendar:
        return cls(frozenset(cfg.holidays), frozenset(cfg.early_closes))

    def is_session(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def next_session(self, d: date) -> date:
        """First session strictly after d."""
        d += timedelta(days=1)
        while not self.is_session(d):
            d += timedelta(days=1)
        return d

    def prev_session(self, d: date) -> date:
        """Last session strictly before d."""
        d -= timedelta(days=1)
        while not self.is_session(d):
            d -= timedelta(days=1)
        return d

    def add_sessions(self, d: date, n: int) -> date:
        """The n-th session after d (n >= 1)."""
        for _ in range(n):
            d = self.next_session(d)
        return d

    def close_time(self, d: date) -> time:
        return EARLY_CLOSE_TIME if d in self.early_closes else CLOSE_TIME


def live_timing(accepted: datetime, cal: LiveCalendar) -> tuple[str, datetime | None]:
    """(timing, decision_ts). Intraday releases have no decision time."""
    d = accepted.date()
    if not cal.is_session(d):
        return "non_session", datetime.combine(cal.next_session(d), OPEN_TIME)
    if accepted.time() < OPEN_TIME:
        return "bmo", datetime.combine(d, OPEN_TIME)
    if accepted.time() >= cal.close_time(d):
        return "amc", datetime.combine(cal.next_session(d), OPEN_TIME)
    return "intraday", None


def latest_members(path: Path) -> tuple[date, list[str]]:
    """Last row of the fja05680/sp500 file: (snapshot date, tickers)."""
    last = ""
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                last = line
    day, _, tickers = last.strip().partition(",")
    return date.fromisoformat(day), sorted(t.strip() for t in tickers.strip('"').split(","))


def edgar_ticker(symbol: str) -> str:
    """BRK.B in the members file is BRK-B in SEC's company_tickers.json."""
    return symbol.replace(".", "-")


@dataclass(frozen=True)
class Candidate:
    symbol: str
    filing: Filing
    prior: Filing | None  # the latest earlier Item 2.02 8-K, for the prior-quarter section
    timing: str
    decision_ts: datetime | None
    # Accession of the first Item 2.02 8-K with the same decision time. A later one (e.g. a
    # conference-call deck filed minutes after the release) is not a second event.
    followup_of: str | None = None


def find_candidates(
    symbol: str, filings: list[Filing], *, item: str, forms: list[str], since: date,
    cal: LiveCalendar,
) -> list[Candidate]:
    """Earnings 8-Ks accepted on or after `since`, each with its decision time.

    Filings sharing a decision time form one event: the first is the release, the rest are
    marked `followup_of`. `prior` is the first filing of the previous event, so a prior
    quarter's slide deck never stands in for its press release."""
    earnings = sorted(
        (f for f in filings if f.form in forms and item in f.items), key=lambda f: f.acceptance_et
    )
    out = []
    head: Filing | None = None  # first filing of the current event
    prior: Filing | None = None  # first filing of the previous event
    head_decision: datetime | None = None
    for f in earnings:
        timing, decision = live_timing(f.acceptance_et, cal)
        followup = head is not None and decision is not None and decision == head_decision
        if not followup:
            prior, head, head_decision = head, f, decision
        if f.acceptance_et.date() < since:
            continue
        out.append(Candidate(symbol, f, prior, timing, decision,
                             followup_of=head.accession if followup else None))
    return out


def match_consensus(
    records: list[dict[str, Any]], release: date, decision: date
) -> dict[str, Any] | None:
    """The FMP earnings row dated between the day before the release and the decision day,
    closest to the release. None if there is no such row."""
    lo = release - timedelta(days=1)
    rows = [r for r in records if r.get("date") and lo <= date.fromisoformat(r["date"]) <= decision]
    if not rows:
        return None
    return min(rows, key=lambda r: abs((date.fromisoformat(r["date"]) - release).days))
