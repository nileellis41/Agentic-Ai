"""Settle live scores: reaction, tradable-day and 5-day drift returns minus SPY.

    uv run --env-file .env python scripts/live_settle.py

Reads the scores in reports/live/scores.jsonl and appends one settlement line per (release,
window) once every bar the window needs is final. Run it after each close: reaction and
tradable settle after the decision day's close, drift five sessions later. Prices are Nasdaq
daily bars (FMP prices only 13 symbols on this plan). Safe to re-run.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import httpx

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import HttpError, RateLimiter
from tc.events.build import DRIFT_DAYS, Bar
from tc.live import nasdaq
from tc.live.log import log_settlement, logged_scores, settled_windows
from tc.live.score import LiveCalendar
from tc.live.settle import WINDOWS, settle_windows

BENCHMARK = "SPY"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, _ = startup(args.config)
    cal = LiveCalendar.from_config(cfg.live)
    scores_path = cfg.paths.reports_dir / "live" / "scores.jsonl"

    fetcher = Fetcher(
        source="nasdaq", version=nasdaq.API_VERSION, cache=DiskCache(cfg.paths.cache_dir),
        client=httpx.Client(timeout=60, headers=nasdaq.HEADERS), limiter=RateLimiter(2),
        max_retries=3, refresh=True,  # bars are added each session
    )
    bars_memo: dict[tuple[str, date, date], dict[date, Bar]] = {}

    def bars(symbol: str, start: date, end: date) -> dict[date, Bar]:
        key = (symbol, start, end)
        if key not in bars_memo:
            resp = fetcher.get(nasdaq.HISTORY_ENDPOINT, nasdaq.history_url(symbol),
                               nasdaq.history_params(symbol, start, end))
            bars_memo[key] = nasdaq.history_bars(resp.body) if resp.status == 200 else {}
        return bars_memo[key]

    done = settled_windows(scores_path)
    counts: Counter[str] = Counter()
    for s in logged_scores(scores_path):
        acc, symbol = s["accession"], s["symbol"]
        skip = done.get(acc, set())
        if skip >= set(WINDOWS):
            counts["fully_settled"] += 1
            continue
        d0 = datetime.fromisoformat(s["decision_ts"]).date()
        start, end = cal.prev_session(d0), cal.add_sessions(d0, DRIFT_DAYS)
        try:
            stock, spy = bars(symbol, start, end), bars(BENCHMARK, start, end)
        except (HttpError, httpx.HTTPError, nasdaq.NasdaqShapeError) as exc:
            counts["price_error"] += 1
            print(f"  {symbol} {acc}: prices failed: {str(exc)[:200]}")
            continue
        new = settle_windows(d0, cal, stock, spy, skip)
        for rec in new:
            log_settlement(scores_path, symbol=symbol, accession=acc, benchmark=BENCHMARK,
                           price_source="nasdaq daily bars", **rec)
            counts[f"settled_{rec['window']}"] += 1
            print(f"  {symbol} {rec['window']}: {rec['value']:+.4f}")
        pending = set(WINDOWS) - skip - {r["window"] for r in new}
        counts["windows_pending"] += len(pending)
    print(dict(counts))


if __name__ == "__main__":
    main()
