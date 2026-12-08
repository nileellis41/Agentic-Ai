"""Outcome for text_features IC scoring (Nile 2026-12-07): the forward return over
llm_roles.text_features.horizon_days (60) trading days relative to SPY, entered at the event's
decision time (next market open after EDGAR acceptance). Written, not run on any result until
Nile says so.

Entry: the open of the decision day. Exit: the close of the 60th trading day after entry
(llm_roles.text_features.outcome_exit). Prices (llm_roles.text_features.outcome_prices):
data/parquet/core_bars_open, daily opens and closes for all 95 names + SPY, split- and
dividend-adjusted as core_bars (Alpaca adjustment=all; scripts/ingest_core_bars.py --opens).
A subset of names is refused. The trading calendar is SPY's dates. A window that would reach
into the sealed year has no outcome (status window_in_sealed_year;
llm_roles.text_features.outcome_sealed_overlap, Nile 2026-12-08); price rows in the sealed year
are refused. A window past the end of the price data has no outcome now (status
window_past_data_end; llm_roles.text_features.outcome_incomplete: scored in a later separate
pass after a price refresh). A missing price is counted with a status, never filled.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

import decisions
from tc.analysis.text_ic import outcome_column

SEALED_OVERLAP = ("no outcome for a filing whose 60-day window reaches into 2025: status "
                  "window_in_sealed_year, counted; 2025 stays fully sealed")
INCOMPLETE = ("no outcome now for a filing without a full 60-day window in the price data: "
              "status window_past_data_end, counted; scored in a later separate pass after a "
              "price refresh")
EXITS = {"close of the 60th trading day after entry": "close"}
PRICES = {"fetch daily opens for all 95 names, adjusted as core_bars": "core_bars_open"}
BENCH = "SPY"
TABLES = Path(__file__).resolve().parents[3] / "data" / "parquet"


class SealedYearError(RuntimeError):
    pass


def _settings() -> tuple[int, str]:
    if decisions.get("llm_roles.text_features.ic_outcome") != "excess_vs_spy":
        raise ValueError("only ic_outcome = excess_vs_spy is built")
    if decisions.get("llm_roles.text_features.horizon_unit") != "trading days":
        raise ValueError("only horizon_unit = trading days is built")
    if decisions.get("llm_roles.text_features.decision_time") != \
            "next market open after acceptance":
        raise ValueError("only decision_time = next market open after acceptance is built")
    exit_rule = decisions.get("llm_roles.text_features.outcome_exit")
    if exit_rule not in EXITS:
        raise ValueError(f"llm_roles.text_features.outcome_exit: {exit_rule!r} not built")
    exit_col = EXITS[exit_rule]
    for key, built in (("outcome_sealed_overlap", SEALED_OVERLAP),
                       ("outcome_incomplete", INCOMPLETE)):
        if decisions.get(f"llm_roles.text_features.{key}") != built:
            raise ValueError(f"llm_roles.text_features.{key}: only the approved rule is built")
    return int(decisions.get("llm_roles.text_features.horizon_days")), exit_col


def forward_excess(events: pl.DataFrame, prices: pl.DataFrame) -> pl.DataFrame:
    """events: event_id, ticker, decision_ts. prices: symbol, date, open, close (SPY included).
    -> event_id, date (decision day), ticker, fwd_ret_<h>d (stock minus SPY), status."""
    h, exit_col = _settings()
    sealed = int(decisions.get("evaluation.sealed_year"))
    if prices.height and (prices["date"].dt.year() == sealed).any():
        raise SealedYearError(f"price rows in the sealed year {sealed} were passed in")
    cal = sorted(prices.filter(pl.col("symbol") == BENCH)["date"].to_list())
    pos = {d: i for i, d in enumerate(cal)}
    px = {(r["symbol"], r["date"]): r for r in prices.iter_rows(named=True)}
    col = outcome_column()
    out: list[dict[str, Any]] = []
    for e in events.iter_rows(named=True):
        d: date = e["decision_ts"].date()
        rec = {"event_id": e["event_id"], "date": d, "ticker": e["ticker"], col: None}
        i = pos.get(d)
        if i is None:
            out.append({**rec, "status": "decision_day_not_in_calendar"})
            continue
        if i + h >= len(cal):
            out.append({**rec, "status": "window_past_data_end"})
            continue
        x = cal[i + h]
        if d.year < sealed < x.year or x.year == sealed:
            out.append({**rec, "status": "window_in_sealed_year"})
            continue
        legs = []
        for sym in (e["ticker"], BENCH):
            a, b = px.get((sym, d)), px.get((sym, x))
            if a is None or b is None or a["open"] is None or b[exit_col] is None:
                legs.append(None)
            else:
                legs.append(b[exit_col] / a["open"] - 1.0)
        if legs[0] is None or legs[1] is None:
            out.append({**rec, "status": "missing_price"})
            continue
        out.append({**rec, col: legs[0] - legs[1], "status": "ok"})
    return pl.DataFrame(out, infer_schema_length=None)


def load_prices(tables: Path = TABLES) -> pl.DataFrame:
    """symbol, date, open, close from the outcome_prices dataset. Every core_bars symbol (the 95
    names + SPY) must be present with opens: a subset is refused (Nile 2026-12-07)."""
    rule = decisions.get("llm_roles.text_features.outcome_prices")
    if rule not in PRICES:
        raise ValueError(f"llm_roles.text_features.outcome_prices: {rule!r} not built")
    px = pl.read_parquet(tables / PRICES[rule] / "*.parquet").select(
        "symbol", "date", "open", "close")
    want = set(pl.read_parquet(tables / "core_bars" / "*.parquet")["symbol"].unique())
    have = set(px.drop_nulls("open")["symbol"].unique())
    if want - have:
        raise ValueError(f"no open prices for {sorted(want - have)}: a subset is not scored")
    return px
