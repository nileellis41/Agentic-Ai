"""Stage 1 -> Stage 2 payload: the spec's JSON, built only from data timestamped before the
decision (rule 1). Missing context is the word "unavailable", never a guess (rule 6). No
calendar dates enter the prompt: headline ages are relative to the decision time."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import polars as pl

from tc.screener.config import PayloadSettings

UNAVAILABLE = "unavailable"


def _r(x: float | None, nd: int = 1) -> float | None:
    return None if x is None else round(x, nd)


def quant_summary(row: dict[str, Any]) -> dict[str, Any]:
    """The normalized tags of one Stage 1 pass row (the spec's quant_summary + two extras)."""
    hi = row["high_52w"]
    return {
        "trend_template": "PASS" if row["c_trend"] else "FAIL",
        "vcp_contraction": row["vcp_tag"],
        "rs_percentile": _r(row["rs_percentile"], 0),
        "dist_from_52w_high_pct": _r((row["close_t"] / hi - 1) * 100) if hi else None,
        "up_down_vol_ratio_50d": _r(row["updown_ratio"], 2),
        "eps_yoy_growth_pct": _r(row["eps_yoy"] * 100) if row["eps_yoy"] is not None else None,
        "rev_yoy_growth_pct": _r(row["rev_yoy"] * 100) if row["rev_yoy"] is not None else None,
        "days_to_earnings": row["days_to_earnings"],
        "atr21_pct": _r(row["atr_pct"], 2),
        "extension_above_sma50_in_atr": _r(row["extension_atr"], 1),
        "sector_rs_rank": row.get("sector_rs_rank"),
    }


def _age(created: datetime, decision: datetime) -> str:
    h = (decision - created).total_seconds() / 3600
    return f"{h / 24:.0f}d ago" if h >= 48 else f"{h:.0f}h ago"


def recent_headlines(stories: pl.DataFrame, symbol: str, decision: datetime,
                     s: PayloadSettings) -> list[str]:
    """stories: symbol, created_at_et, updated_at_et, headline (already source/roundup filtered).
    Created AND updated before the decision, within the lookback; newest first."""
    lo = decision - timedelta(days=s.headline_lookback_days)
    rows = (stories.filter((pl.col("symbol") == symbol)
                           & (pl.col("created_at_et") < decision)
                           & (pl.col("updated_at_et") < decision)
                           & (pl.col("created_at_et") >= lo))
            .sort("created_at_et", descending=True)
            .unique(subset=["headline"], keep="first", maintain_order=True)
            .head(s.max_headlines))
    return [f"[{_age(c, decision)}] {' '.join(h.split())[: s.max_chars_per_story]}"
            for c, h in rows.select("created_at_et", "headline").iter_rows()]


def filings_notes(filings: pl.DataFrame, symbol: str, decision: datetime,
                  s: PayloadSettings) -> str:
    """filings: symbol, form, acceptance_et, items (comma string). Deterministic summary."""
    lo = decision - timedelta(days=s.filings_lookback_days)
    f = filings.filter((pl.col("symbol") == symbol) & (pl.col("acceptance_et") < decision)
                       & (pl.col("acceptance_et") >= lo))
    days = s.filings_lookback_days
    offers = f.filter(pl.col("form").is_in(s.offering_forms))
    parts = [f"Last {days} days: "
             + (f"{offers.height} shelf/prospectus filings ("
                + ", ".join(sorted(set(offers["form"].to_list()))) + "; equity or debt)"
                if offers.height else "no shelf or prospectus filings")]
    f4 = f.filter(pl.col("form") == "4").height
    parts.append(f"{f4} insider Form 4 filings (buys and sells not separated)")
    d13 = f.filter(pl.col("form").str.starts_with("SC 13D")).height
    if d13:
        parts.append(f"{d13} Schedule 13D (activist-type stake) filings")
    items: dict[str, int] = {}
    for raw in f.filter(pl.col("form").str.starts_with("8-K"))["items"].to_list():
        for it in (raw or "").split(","):
            it = it.strip()
            if it in s.item_names:
                items[it] = items.get(it, 0) + 1
    if items:
        parts.append("8-K events: " + "; ".join(
            f"{s.item_names[k]} x{v}" for k, v in sorted(items.items())))
    return ". ".join(parts) + "."


def analyst_actions(grades: pl.DataFrame | None, symbol: str, decision: datetime,
                    s: PayloadSettings) -> str:
    """FMP grade actions dated strictly before the decision day (dates carry no time)."""
    if grades is None or grades.filter(pl.col("symbol") == symbol).is_empty():
        return UNAVAILABLE
    d = decision.date()
    g = grades.filter((pl.col("symbol") == symbol) & (pl.col("date") < d)
                      & (pl.col("date") >= d - timedelta(days=s.grades_lookback_days)))
    if g.is_empty():
        return f"no rating actions in the last {s.grades_lookback_days} days"
    counts = g.group_by("action").len().sort("action")
    return (f"last {s.grades_lookback_days} days: "
            + ", ".join(f"{a} x{n}" for a, n in counts.iter_rows()))


def build_payload(row: dict[str, Any], sector: str, headlines: list[str],
                  release_text: str | None, filings: str, analysts: str,
                  s: PayloadSettings) -> dict[str, Any]:
    release = (" ".join(release_text.split())[: s.release_max_chars]
               if release_text else UNAVAILABLE)
    return {
        "ticker": row["symbol"],
        "sector": sector,
        "quant_summary": quant_summary(row),
        "qualitative_context": {
            "recent_headlines": headlines or [UNAVAILABLE],
            "earnings_release_highlights": release,
            "sec_filings_notes": filings,
            "analyst_rating_actions": analysts,
        },
    }
