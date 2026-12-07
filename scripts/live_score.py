"""Live scoring: score every new S&P 500 earnings release before its decision-time open.

    uv run --env-file .env python scripts/live_score.py --dry-run
    uv run --env-file .env python scripts/live_score.py

Polls EDGAR for Item 2.02 8-Ks from current members, builds the same document the backtest uses
(this release, the prior one, FMP consensus), runs the agentic agent unmasked, and appends one
line per release to reports/live/scores.jsonl: a score, logged only before the open, or an
`unscored` record with the reason. Safe to re-run: logged accessions are skipped. Run it after the
close (for amc releases) and again before the open (for bmo releases).
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from tc.agents.agentic_analyst import AgentEvent, run_agentic_analyst
from tc.agents.analyst import build_document
from tc.config import load_config, startup
from tc.control.gates import SchemaBreaker
from tc.control.pipeline import _charge, meter_from
from tc.control.steps import build_backend
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient, utc_to_eastern
from tc.data.fetch import Fetcher
from tc.data.fmp import FmpClient, FmpError, FmpStatus
from tc.data.http import HttpError, RateLimiter
from tc.live.log import log_score, log_unscored, logged_accessions, logged_cost
from tc.live.score import (
    Candidate,
    LiveCalendar,
    edgar_ticker,
    find_candidates,
    latest_members,
    match_consensus,
)
from tc.tools.data_tools import data_registry


def now_et() -> datetime:
    return utc_to_eastern(datetime.now(UTC))


def load_manual_consensus(paths: list[Path]) -> dict[tuple[str, date], dict]:
    """Rows keyed by (symbol, report date), in FMP's field names. A release matches the row for
    the day it was accepted. A blank estimate stays None, never filled."""
    def num(v: str) -> float | None:
        return float(v) if v.strip() else None

    out: dict[tuple[str, date], dict] = {}
    for path in paths:
        with path.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                key = (r["symbol"].strip(), date.fromisoformat(r["report_date"]))
                if not r["source"].strip() or not r["retrieved_at_et"].strip():
                    raise SystemExit(f"{path}: source and retrieved_at_et are required ({key})")
                if key in out:
                    raise SystemExit(f"{path}: duplicate consensus row {key}")
                out[key] = {"epsEstimated": num(r["eps_estimated"]),
                            "revenueEstimated": num(r["revenue_estimated"]),
                            "date": r["report_date"], "source": r["source"].strip(),
                            "retrieved_at_et": datetime.fromisoformat(r["retrieved_at_et"])}
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--dry-run", action="store_true", help="Discover and build documents only.")
    p.add_argument("--max-events", type=int, help="Score at most this many releases this run.")
    p.add_argument("--symbols", nargs="+", help="Poll only these members (for testing).")
    p.add_argument("--consensus-file", type=Path, nargs="+", default=[],
                   help="Pre-release consensus CSVs (scripts/live_consensus.py). Used in place "
                   "of FMP for the releases they cover.")
    p.add_argument("--consensus-dir", type=Path,
                   help="Read every live_consensus_*.csv in this directory.")
    p.add_argument("--consensus-only", action="store_true",
                   help="Score only releases with a pre-release consensus row; log the rest as "
                   "unscored (no_prerelease_consensus).")
    args = p.parse_args()
    files = list(args.consensus_file)
    if args.consensus_dir:
        files += sorted(args.consensus_dir.glob("live_consensus_*.csv"))
    manual = load_manual_consensus(files)
    if args.consensus_only and not manual:
        raise SystemExit("--consensus-only needs at least one consensus file")

    # The agent's key follows its config (Anthropic, or OpenRouter since 2026-11-12), so a
    # missing key still fails here, before any EDGAR poll.
    key_env = load_config(args.config).agentic_analyst.api_key_env or "ANTHROPIC_API_KEY"
    cfg, secrets = startup(args.config, "FMP_API_KEY", key_env)
    live = cfg.live
    cal = LiveCalendar.from_config(live)
    out_dir = cfg.paths.reports_dir / "live"
    out_dir.mkdir(parents=True, exist_ok=True)
    scores_path, runs_path = out_dir / "scores.jsonl", out_dir / "runs.jsonl"
    done = logged_accessions(scores_path)

    snapshot, members = latest_members(live.members_file)
    if args.symbols:
        members = [s for s in members if s in set(args.symbols)]
    start = now_et()
    since = start.date() - timedelta(days=live.lookback_days)
    print(f"{start:%Y-%m-%d %H:%M} ET; {len(members)} members (snapshot {snapshot}); since {since}")

    cache = DiskCache(cfg.paths.cache_dir)
    edgar_http = httpx.Client(
        timeout=cfg.edgar.timeout_s,
        headers={"User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"},
        follow_redirects=True,
    )
    limiter = RateLimiter(cfg.edgar.max_rps)  # shared: both clients count against one 9 req/s

    def edgar_fetcher(refresh: bool) -> Fetcher:
        return Fetcher(
            source="edgar", version=cfg.edgar.api_version, cache=cache, client=edgar_http,
            limiter=limiter, max_retries=cfg.edgar.max_retries, refresh=refresh,
        )

    poll = EdgarClient(edgar_fetcher(refresh=True))  # submissions change: always fetch
    edgar = EdgarClient(edgar_fetcher(refresh=False))  # filed documents don't: cache-first
    fmp = FmpClient(
        Fetcher(
            source="fmp", version=cfg.fmp.api_version, cache=cache,
            client=httpx.Client(timeout=cfg.fmp.timeout_s), limiter=RateLimiter(cfg.fmp.max_rps),
            max_retries=cfg.fmp.max_retries, refresh=True,  # today's row gains its actuals
            secret_values=(secrets["FMP_API_KEY"],),
        ),
        cfg.fmp.base_url, secrets["FMP_API_KEY"],
    )

    tickers = edgar.ticker_map()
    counts: Counter[str] = Counter()
    found: dict[str, Candidate] = {}  # by accession: share classes share one filing
    for symbol in members:
        cik = tickers.get(edgar_ticker(symbol))
        if cik is None:
            counts["member_without_cik"] += 1
            print(f"  no CIK for {symbol}")
            continue
        for c in find_candidates(
            symbol, poll.recent_filings(cik), item=cfg.edgar.earnings_item,
            forms=cfg.edgar.forms, since=since, cal=cal,
        ):
            if c.filing.accession in found:
                counts["duplicate_share_class"] += 1
                continue
            found[c.filing.accession] = c

    todo: list[Candidate] = []
    for acc, c in sorted(found.items(), key=lambda kv: kv[1].filing.acceptance_et):
        if acc in done:
            counts["already_logged"] += 1
        elif c.followup_of is not None:
            counts["same_event_followup"] += 1
            if not args.dry_run:
                log_unscored(scores_path, symbol=c.symbol, accession=acc,
                             reason="same_event_followup", followup_of=c.followup_of,
                             acceptance_et=c.filing.acceptance_et.isoformat())
        elif c.decision_ts is None:
            counts["intraday"] += 1
            if not args.dry_run:
                log_unscored(scores_path, symbol=c.symbol, accession=acc, reason="intraday",
                             acceptance_et=c.filing.acceptance_et.isoformat())
        elif not live.start <= c.decision_ts.date() <= live.end:
            counts["decision_outside_window"] += 1
        elif c.decision_ts <= now_et():
            counts["missed_open"] += 1
            if not args.dry_run:
                log_unscored(scores_path, symbol=c.symbol, accession=acc, reason="missed_open",
                             acceptance_et=c.filing.acceptance_et.isoformat(),
                             decision_ts=c.decision_ts.isoformat())
        elif args.consensus_only and (c.symbol, c.filing.acceptance_et.date()) not in manual:
            counts["no_prerelease_consensus"] += 1
            if not args.dry_run:
                log_unscored(scores_path, symbol=c.symbol, accession=acc,
                             reason="no_prerelease_consensus",
                             acceptance_et=c.filing.acceptance_et.isoformat(),
                             decision_ts=c.decision_ts.isoformat())
        else:
            todo.append(c)
    print(f"discovery: {len(found)} earnings 8-Ks since {since}; to score {len(todo)}; "
          f"{dict(counts)}")
    if args.max_events is not None:
        todo = todo[: args.max_events]

    backend = None if args.dry_run else build_backend(cfg.agentic_analyst, cfg)
    meter, charged = meter_from(cfg), [0, 0]
    meter.spent_usd = logged_cost(scores_path)  # the cap counts every earlier live run
    breaker = SchemaBreaker(
        cfg.control.schema_failure_threshold, cfg.control.schema_failure_min_events,
    )
    for c in todo:
        acc, f = c.filing.accession, c.filing
        assert c.decision_ts is not None
        status, doc, text = edgar.press_release(f, cfg.edgar.press_release_types)
        base = {"acceptance_et": f.acceptance_et.isoformat(), "timing": c.timing,
                "decision_ts": c.decision_ts.isoformat(), "exhibit_status": status}
        if text is None:
            print(f"  {c.symbol} {acc}: {status}")
            if not args.dry_run:
                log_unscored(scores_path, symbol=c.symbol, accession=acc, reason=status, **base)
            continue
        prior_text = None
        if c.prior is not None:
            prior_text = edgar.press_release(c.prior, cfg.edgar.press_release_types)[2]
        manual_key = (c.symbol, f.acceptance_et.date())
        if manual_key in manual:
            row = manual[manual_key]
            consensus = f"manual: {row['source']}"
            base["consensus_retrieved_at_et"] = row["retrieved_at_et"].isoformat()
            base["consensus_before_release"] = row["retrieved_at_et"] < f.acceptance_et
        else:
            try:
                result = fmp.earnings(c.symbol)
                row = None if result.status != FmpStatus.OK else match_consensus(
                    result.records, f.acceptance_et.date(), c.decision_ts.date())
                consensus = result.status.value if row is None else "ok"
            except (FmpError, HttpError, httpx.HTTPError) as exc:  # recorded, never imputed
                row, consensus = None, f"error: {exc}"[:200]
        event = {"eps_estimated": row and row.get("epsEstimated"),
                 "revenue_estimated": row and row.get("revenueEstimated")}
        document = build_document(event, text, prior_text, cfg.analyst.max_document_chars)
        base |= {"exhibit_url": doc.url if doc else None, "prior_accession":
                 c.prior.accession if c.prior else None, "prior_text": prior_text is not None,
                 "consensus": consensus, "consensus_date": row and row.get("date"),
                 "document_chars": len(document.text), "document_truncated": document.truncated}
        if args.dry_run or backend is None:
            print(f"  {c.symbol} {c.timing} accepted {f.acceptance_et:%m-%d %H:%M} -> "
                  f"decide {c.decision_ts:%m-%d %H:%M}; consensus {consensus}; "
                  f"prior {'yes' if prior_text else 'no'}; {len(document.text)} chars")
            continue

        spent_before = meter.spent_usd
        run = run_agentic_analyst(
            AgentEvent(symbol=c.symbol, decision_ts=c.decision_ts, document=document.text),
            backend=backend, registry=data_registry(), cfg=cfg.agentic_analyst,
            holdout_year=cfg.holdout_year, data_dir=cfg.paths.data_dir,
        )
        _charge(meter, backend, charged)
        breaker.record(run.output is not None)
        with runs_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"accession": acc, **run.model_dump(mode="json")}) + "\n")
        base |= {"cost_usd": meter.spent_usd - spent_before, "model_version": run.model_version,
                 "model_revision": cfg.agentic_analyst.model_revision,
                 "api_version": cfg.agentic_analyst.api_version, "steps": run.steps,
                 "tool_calls": [f"{t.tool}:{t.status}" for t in run.tool_calls],
                 "input_tokens": run.input_tokens, "output_tokens": run.output_tokens}
        now = now_et()
        if run.output is None:
            log_unscored(scores_path, symbol=c.symbol, accession=acc,
                         reason=f"run_{run.failure}", **base)
            print(f"  {c.symbol}: FAILED {run.failure}")
        elif now >= c.decision_ts:
            log_unscored(scores_path, symbol=c.symbol, accession=acc, reason="missed_open", **base)
            print(f"  {c.symbol}: finished after the open, not logged as a score")
        else:
            log_score(scores_path, symbol=c.symbol, accession=acc, decision_ts=c.decision_ts,
                      output=run.output, model=run.model, prompt_hash=run.prompt_hash, now=now,
                      extra={"logged_at_utc": datetime.now(UTC).isoformat(), **base})
            print(f"  {c.symbol}: score {run.output.score:+.2f} conf {run.output.confidence:.2f} "
                  f"({len(run.tool_calls)} tools, ${base['cost_usd']:.3f})")
    print(f"live spend to date ${meter.spent_usd:.2f} of ${meter.cap_usd:.0f} cap")


if __name__ == "__main__":
    main()
