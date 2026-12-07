"""Trading sessions, release dedupe and the BMO/AMC label with its gap-date check.

The reaction session R is the first session whose open can price the release. Entry is the close
of the session before R (AMC: the announcement day; BMO: the prior session). EDGAR acceptance
times label the timing; the overnight gap then checks the label. The gap check reads prices at
and after R, so it is an ex-post data-cleaning step (spec requirement): it only fixes which
session the release fell in, never a feature value.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

OPEN = time(9, 30)
CLOSE = time(16, 0)
Timing = Literal["bmo", "amc", "intraday"]


class Sessions:
    """Weekdays minus listed NYSE full closures."""

    def __init__(self, holidays: list[date], start: date, end: date) -> None:
        hol = set(holidays)
        days, d = [], start
        while d <= end:
            if d.weekday() < 5 and d not in hol:
                days.append(d)
            d += timedelta(days=1)
        self.days = days

    def is_session(self, d: date) -> bool:
        i = bisect.bisect_left(self.days, d)
        return i < len(self.days) and self.days[i] == d

    def next_after(self, d: date) -> date:
        return self.days[bisect.bisect_right(self.days, d)]

    def on_or_after(self, d: date) -> date:
        return self.days[bisect.bisect_left(self.days, d)]

    def prev_before(self, d: date) -> date:
        return self.days[bisect.bisect_left(self.days, d) - 1]

    def count_between(self, a: date, b: date) -> int:
        """Sessions s with a < s <= b."""
        return bisect.bisect_right(self.days, b) - bisect.bisect_right(self.days, a)

    def back(self, d: date, n: int) -> date:
        """The session n sessions before d (d itself need not be a session)."""
        return self.days[bisect.bisect_left(self.days, d) - n]


def dedupe_releases(times: list[datetime], amend_days: int, cluster_days: int
                    ) -> list[datetime]:
    """One filing per earnings release.

    1. A filing within `amend_days` of the previous kept one is a refiling (8-K/A): dropped,
       the first time stamp is kept.
    2. Within `cluster_days`, the LATER filing is kept: item 2.02 also carries pre-release items
       (Tesla deliveries, preliminary results, operating updates) about 2-4 weeks before the
       earnings release itself."""
    first: list[datetime] = []
    for t in sorted(times):
        if not first or (t - first[-1]).days > amend_days:
            first.append(t)
    out: list[datetime] = []
    for t in first:
        if out and (t - out[-1]).days <= cluster_days:
            out[-1] = t
        else:
            out.append(t)
    return out


def classify(ts: datetime) -> Timing:
    if ts.time() < OPEN:
        return "bmo"
    return "amc" if ts.time() >= CLOSE else "intraday"


@dataclass(frozen=True)
class Placement:
    reaction: date | None  # R
    entry: date | None  # session before R
    timing_edgar: Timing
    timing_final: str | None  # bmo | amc | None (excluded)
    gap_bmo: float | None
    gap_amc: float | None
    flag: str  # ok | mismatch_override | gap_unverified | non_session | ambiguous


def _gap(open_: float | None, prev_close: float | None) -> float | None:
    if open_ is None or prev_close is None or open_ <= 0 or prev_close <= 0:
        return None
    return abs(math.log(open_ / prev_close))


def place(ts: datetime, s: Sessions, daily: dict[date, tuple[float, float]],
          ratio: float, min_abs_gap: float) -> Placement:
    """`daily` maps session -> (open, close).

    A filing accepted before the open proves the release was pre-open, so BMO labels are never
    overridden. An AMC filing can follow an earlier release, so AMC flips to BMO (and intraday
    filings resolve) only when the other session's gap is `ratio` times larger and at least
    `min_abs_gap`. Weaker disagreement keeps the EDGAR label and is flagged."""
    label = classify(ts)
    a = ts.date()
    if not s.is_session(a):  # weekend/holiday filing: first session after it reacts
        r = s.on_or_after(a)
        return Placement(r, s.prev_before(r), label, "bmo", None, None, "non_session")

    def oc(d: date, k: int) -> float | None:
        v = daily.get(d)
        return None if v is None else v[k]

    prev, nxt = s.prev_before(a), s.next_after(a)
    g = {"bmo": _gap(oc(a, 0), oc(prev, 1)), "amc": _gap(oc(nxt, 0), oc(a, 1))}
    r_of = {"bmo": a, "amc": nxt}

    def done(t: str, flag: str) -> Placement:
        r = r_of[t]
        return Placement(r, s.prev_before(r), label, t, g["bmo"], g["amc"], flag)

    def beats(x: str, y: str) -> bool:
        gx, gy = g[x], g[y]
        return gx is not None and gy is not None and gx >= min_abs_gap and gx > ratio * gy

    if label == "intraday":
        for cand, other in (("bmo", "amc"), ("amc", "bmo")):
            if beats(cand, other):
                return done(cand, "intraday_resolved")
        return Placement(None, None, label, None, g["bmo"], g["amc"], "ambiguous")
    if g["bmo"] is None or g["amc"] is None:
        return done(label, "gap_unverified")
    other = "amc" if label == "bmo" else "bmo"
    if label == "amc" and beats("bmo", "amc"):
        return done("bmo", "mismatch_override")
    if g[other] > ratio * g[label]:
        return done(label, "gap_disagrees_kept")
    return done(label, "ok")
