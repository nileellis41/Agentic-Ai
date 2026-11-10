"""Analyst rating revisions before an earnings release (FMP `grades`), for quant v3.

Point-in-time (rule 1): only actions dated strictly before the release date, so a rating change
made in reaction to the release never counts, even when it lands before the decision.
`ana_net_rev` = (upgrades - downgrades) / all actions in the window, "maintain" included.
No actions in the window is a true zero, not a filled-in value. A symbol with no grades data
at all stays null and is counted.
"""

from __future__ import annotations

from datetime import timedelta

import polars as pl

ANALYST_SCHEMA = {"symbol": pl.String, "accession": pl.String, "ana_actions": pl.Int64,
                  "ana_up": pl.Int64, "ana_down": pl.Int64, "ana_net_rev": pl.Float64}


def rating_revisions(
    events: pl.DataFrame, grades: pl.DataFrame, window_days: int
) -> pl.DataFrame:
    by_symbol = {s: g for (s,), g in grades.group_by(["symbol"])}
    rows = []
    for symbol, accession, release_ts in events.select(
        "symbol", "accession", "release_ts"
    ).iter_rows():
        own = by_symbol.get(symbol)
        if own is None:
            rows.append({"symbol": symbol, "accession": accession})
            continue
        end = release_ts.date()
        window = own.filter(pl.col("date").is_between(end - timedelta(days=window_days), end,
                                                      closed="left"))
        up = int((window["action"] == "upgrade").sum())
        down = int((window["action"] == "downgrade").sum())
        n = window.height
        rows.append({"symbol": symbol, "accession": accession, "ana_actions": n, "ana_up": up,
                     "ana_down": down, "ana_net_rev": (up - down) / n if n else 0.0})
    return pl.DataFrame(rows, schema=ANALYST_SCHEMA)
