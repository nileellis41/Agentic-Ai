"""Every node's output of every graph pass, as one parquet row (read by the Streamlit app).

Evidence is stored as JSON so the app can show exactly which items drove Bull and Bear.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

from tc.agents.messages import Case
from tc.control.event_graph import EventState, Rules


def _case_json(case: Case | None) -> str | None:
    return None if case is None else case.model_dump_json()


def trace_row(
    state: EventState, *, book: str, event_id: str, decision_ts: datetime, run_id: str,
    rules: Rules,
) -> dict[str, Any]:
    bull, bear, d = state.get("bull"), state.get("bear"), state.get("decision")
    return {
        "run_id": run_id, "book": book, "event_id": event_id, "decision_ts": decision_ts,
        "rules_off": ",".join(rules.off()),
        "path": ">".join(state.get("trace", [])),
        "gate_passed": state.get("gate_passed"), "gate_reason": state.get("gate_reason"),
        "bull_score": None if bull is None else bull.score,
        "bear_score": None if bear is None else bear.score,
        "bull_json": _case_json(bull), "bear_json": _case_json(bear),
        "net": None if d is None else d.net,
        "direction": None if d is None else d.direction,
        "requested_size": None if d is None else d.requested_size,
        "pm_reason": None if d is None else d.reason,
        "risk_size": state.get("risk_size"), "m_contam": state.get("m_contam"),
        "final_size": state.get("final_size"), "no_trade": state.get("no_trade"),
    }


SCHEMA = {
    "run_id": pl.Utf8, "book": pl.Utf8, "event_id": pl.Utf8, "decision_ts": pl.Datetime("us"),
    "rules_off": pl.Utf8, "path": pl.Utf8, "gate_passed": pl.Boolean, "gate_reason": pl.Utf8,
    "bull_score": pl.Float64, "bear_score": pl.Float64, "bull_json": pl.Utf8,
    "bear_json": pl.Utf8, "net": pl.Float64, "direction": pl.Utf8,
    "requested_size": pl.Float64, "pm_reason": pl.Utf8, "risk_size": pl.Float64,
    "m_contam": pl.Float64, "final_size": pl.Float64, "no_trade": pl.Utf8,
}


def write_traces(rows: list[dict[str, Any]], path: Path) -> pl.DataFrame:
    df = pl.DataFrame(rows, schema=SCHEMA)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(path)
    return df


def evidence_table(case_json: str | None) -> pl.DataFrame:
    """One row per evidence item, for display."""
    if case_json is None:
        return pl.DataFrame()
    case = json.loads(case_json)
    return pl.DataFrame(case["evidence"]) if case["evidence"] else pl.DataFrame()
