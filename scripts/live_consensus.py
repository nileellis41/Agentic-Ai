"""Capture pre-release consensus EPS for S&P 500 members reporting on a date.

    uv run --env-file .env python scripts/live_consensus.py --next-session
    uv run --env-file .env python scripts/live_consensus.py --date 2026-11-05

Run it the evening before: every release on that date (before the open or after the close) is
still in the future, so the consensus is pre-release. Writes config/live_consensus_<date>.csv
and keeps the raw response in data/reference/live/. An existing file is never overwritten: the
first snapshot is the pre-release one.
"""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import utc_to_eastern
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.live import nasdaq
from tc.live.score import LiveCalendar, latest_members

FIELDS = ["symbol", "report_date", "eps_estimated", "revenue_estimated", "source",
          "retrieved_at_et", "time", "no_of_ests"]


def consensus_path(day: date) -> Path:
    return Path("config") / f"live_consensus_{day.isoformat()}.csv"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--date", type=date.fromisoformat, nargs="+")
    g.add_argument("--next-session", action="store_true", help="The next NYSE session after today.")
    args = p.parse_args()

    cfg, _ = startup(args.config)
    cal = LiveCalendar.from_config(cfg.live)
    today = utc_to_eastern(datetime.now(UTC)).date()
    days = [cal.next_session(today)] if args.next_session else args.date
    snapshot, members = latest_members(cfg.live.members_file)
    member_set = set(members)

    fetcher = Fetcher(
        source="nasdaq", version=nasdaq.API_VERSION, cache=DiskCache(cfg.paths.cache_dir),
        client=httpx.Client(timeout=60, headers=nasdaq.HEADERS), limiter=RateLimiter(2),
        max_retries=3, refresh=True,  # each run is a new snapshot
    )
    raw_dir = Path("data/reference/live")
    raw_dir.mkdir(parents=True, exist_ok=True)
    for day in days:
        out = consensus_path(day)
        if out.exists():
            print(f"{day}: {out} exists, kept (first snapshot wins)")
            continue
        resp = fetcher.get(nasdaq.CALENDAR_ENDPOINT, nasdaq.CALENDAR_URL, {"date": day.isoformat()})
        if resp.status != 200:
            raise SystemExit(f"{day}: Nasdaq calendar HTTP {resp.status}")
        retrieved = utc_to_eastern(datetime.now(UTC)).replace(microsecond=0)
        rows = nasdaq.calendar_rows(resp.body)
        sp = [r for r in rows if r["symbol"] in member_set]
        raw = raw_dir / f"nasdaq_earnings_{day.isoformat()}.json"
        if not raw.exists():
            raw.write_text(resp.body, encoding="utf-8")
        source = (f"nasdaq earnings calendar {nasdaq.CALENDAR_URL}?date={day} retrieved "
                  f"{retrieved:%Y-%m-%d %H:%M} ET (raw: {raw.as_posix()})")
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            for r in sorted(sp, key=lambda r: r["symbol"]):
                w.writerow({"symbol": r["symbol"], "report_date": day.isoformat(),
                            "eps_estimated": "" if r["eps_forecast"] is None else r["eps_forecast"],
                            "revenue_estimated": "", "source": source,
                            "retrieved_at_et": retrieved.isoformat(), "time": r["time"],
                            "no_of_ests": r["no_of_ests"]})
        blank = sum(r["eps_forecast"] is None for r in sp)
        print(f"{day}: {len(rows)} reporters, {len(sp)} S&P members (snapshot {snapshot}), "
              f"{blank} without an EPS forecast -> {out}")


if __name__ == "__main__":
    main()
