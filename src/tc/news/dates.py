"""Fetch windows for the news-arm ingest."""

from __future__ import annotations

from datetime import date


def month_windows(start: date, end: date, months: int) -> list[tuple[date, date]]:
    """[a, b) windows of `months` calendar months covering [start, end]."""
    out, a = [], date(start.year, start.month, 1)
    while a <= end:
        m = a.month - 1 + months
        b = date(a.year + m // 12, m % 12 + 1, 1)
        out.append((a, b))
        a = b
    return out


def bar_ranges(start: date, end: date, holdout_year: int) -> list[tuple[date, date]]:
    """[start, end] split around the sealed year, which is never requested."""
    ranges = [(start, min(end, date(holdout_year - 1, 12, 31)))]
    if end >= date(holdout_year + 1, 1, 1):
        ranges.append((date(holdout_year + 1, 1, 1), end))
    return [(a, b) for a, b in ranges if a <= b]
