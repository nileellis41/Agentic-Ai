"""Forecast cutoff: the close of the session N trading sessions before the release day.

User's design (2026-11-30): the forecast is made N sessions before the release, and the
actual EDGAR acceptance date stands in for the company's pre-announced date (flagged). One
rule for every timing: count sessions strictly before the release's calendar date, so an
after-close and a pre-open release on the same day get the same cutoff. The cutoff is always
strictly before the release (asserted). Events are skipped, with a reason, when the session
calendar has too few sessions, has a gap longer than allowed (the sealed 2025), or the event
or its cutoff falls in the holdout year without the unseal flag (rule 2)."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime

from tc.forecast.config import CutoffSettings


@dataclass(frozen=True)
class Cutoff:
    ts: datetime | None
    skip: str | None  # too_few_sessions | calendar_gap | holdout


def _gapped(days: list[date], max_gap: int) -> bool:
    return any((b - a).days > max_gap for a, b in zip(days, days[1:], strict=False))


def forecast_cutoff(release_ts: datetime, sessions: list[date], c: CutoffSettings,
                    holdout_year: int, *, unseal_holdout: bool) -> Cutoff:
    """sessions: sorted trading dates (from the benchmark's bars)."""
    if release_ts.year == holdout_year and not unseal_holdout:
        return Cutoff(None, "holdout")
    k = bisect_left(sessions, release_ts.date())  # sessions strictly before the release date
    if k < c.lead_sessions:
        return Cutoff(None, "too_few_sessions")
    day = sessions[k - c.lead_sessions]
    if _gapped([*sessions[k - c.lead_sessions:k], release_ts.date()], c.max_calendar_gap_days):
        return Cutoff(None, "calendar_gap")
    if day.year == holdout_year and not unseal_holdout:
        return Cutoff(None, "holdout")
    ts = datetime.combine(day, c.time_et)
    assert ts < release_ts, f"cutoff {ts} not before release {release_ts}"
    return Cutoff(ts, None)
