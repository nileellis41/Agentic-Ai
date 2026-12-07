"""Events for the text_features node, one per in-scope 10-K/10-Q of the filing table
(data/parquet/text_features/periodic_filings.parquet).

Each event carries the filing and its comparable as Docs (sections and the prior pointer from
the table) and a decision time after the filing's release, set by
llm_roles.text_features.decision_time (pending: this raises until it is set).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time
from typing import Any

import polars as pl

import decisions
from tc.agents.llm_nodes import Doc

CLOSE, OPEN = time(16, 0), time(9, 30)
DECISION_TIMES = {"first market close after acceptance": CLOSE,
                  "next market open after acceptance": OPEN}


def decision_ts(accepted: datetime, trading_days: Sequence[date], at: time, sealed: int
                ) -> datetime | None:
    """The first trading day's `at` strictly after `accepted`. None past the calendar's end, or
    when that day would be in the sealed year (the calendar has no sealed-year days, so a filing
    late in the year before would otherwise jump past it)."""
    for d in trading_days:
        t = datetime.combine(d, at)
        if t > accepted:
            return None if accepted.year < sealed < t.year else t
    return None


def to_doc(r: dict[str, Any]) -> Doc:
    return Doc(doc_id=r["accession"], kind=r["form"], ticker=r["symbol"],
               release_ts=r["acceptance_et"], text="",
               sections={k: r[k] for k in ("risk_factors", "mdna") if r.get(k)},
               prior_doc_id=r["prior_accession"], pair_gap=r["pair_gap"])


def text_events(table: pl.DataFrame, trading_days: Sequence[date]) -> list[dict[str, Any]]:
    """One event per in-scope filing: ticker, decision_ts, docs (the filing and its comparable).
    A filing whose decision time falls past the calendar is left out and counted by the caller."""
    at = DECISION_TIMES[decisions.get("llm_roles.text_features.decision_time")]
    sealed = int(decisions.get("evaluation.sealed_year"))
    days = sorted(trading_days)
    by_acc = {r["accession"]: r for r in table.iter_rows(named=True)}
    out = []
    for r in table.filter(pl.col("in_scope")).iter_rows(named=True):
        ts = decision_ts(r["acceptance_et"], days, at, sealed)
        if ts is None:
            continue
        prior = by_acc.get(r["prior_accession"]) if r["prior_accession"] else None
        docs = (to_doc(r),) + ((to_doc(prior),) if prior else ())
        out.append({"event_id": r["accession"], "ticker": r["symbol"], "decision_ts": ts,
                    "docs": docs})
    return out
