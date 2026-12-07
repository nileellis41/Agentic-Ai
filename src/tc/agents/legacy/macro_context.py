"""LEGACY (retired 2026-12-07 with the LLM Risk Manager; its register keys llm_risk.macro_inputs.*
are status: retired, so `MacroInputsCfg.from_register` refuses).

Point-in-time macro inputs for the LLM Risk Manager (docs/agents_v2.md section 8).

Reads the macro dashboard export (`data/reference/macro_overlay/`): Fed statements, minutes,
press conferences and speeches; the weekly regime; daily VIX. Everything shown is released
before the decision time (rule 1). Nothing dated 2025 is read (rule 2).

Fixes found in the v1 overlay audit (2026-12-07):
- FOMC minutes open with the attendee list, so v1's first 3,000-6,000 characters were mostly
  names. Here the excerpt starts at the first policy section heading.
- Press-conference transcripts were in the export but never shown; they are included here.
Not available yet (stated in every prompt, never filled): Treasury yields and other rate
series, and macro news headlines. They need their own export before any run.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
from pydantic import BaseModel, ConfigDict

import decisions

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
# Where the substance of FOMC minutes starts (checked on all 31 minutes in the export: the
# first marker is present in 30, the second in all 31).
MINUTES_MARKERS = ("Developments in Financial Markets", "Staff Review of the Economic Situation")
NOT_YET = "not available yet (no point-in-time export)"


class MacroInputsCfg(BaseModel):
    """Lengths and windows. The register values (llm_risk.macro_inputs) are copied from the frozen
    v1 overlay (config/overlay.yaml `inputs`), not chosen anew."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fed_doc_max_days: int
    fed_doc_chars: int
    fed_speech_days: int
    fed_speech_chars: int
    fed_speech_max: int
    vix_change_weeks: int

    @classmethod
    def from_register(cls) -> MacroInputsCfg:
        return cls(**{k: decisions.get(f"llm_risk.macro_inputs.{k}") for k in cls.model_fields})


@dataclass(frozen=True)
class MacroSources:
    fed: pl.DataFrame  # doc_type, release_ts_utc, speaker, title, text
    regime: pl.DataFrame  # date, label, growth, inflation, core_pce_6m, breakeven
    vix: pl.DataFrame  # date, vix

    @classmethod
    def load(cls, folder: Path) -> MacroSources:
        fed = pl.read_parquet(folder / "fed_docs.parquet")
        regime = pl.read_parquet(folder / "regime_weekly.parquet")
        vix = pl.read_parquet(folder / "vix_daily.parquet")
        return cls.from_frames(fed, regime, vix)

    @classmethod
    def from_frames(cls, fed: pl.DataFrame, regime: pl.DataFrame, vix: pl.DataFrame
                    ) -> MacroSources:
        sealed = int(decisions.get("evaluation.sealed_year"))
        return cls(
            fed=fed.filter(pl.col("release_ts_utc").dt.year() != sealed)
                   .sort("release_ts_utc", descending=True),
            regime=regime.filter(pl.col("date").dt.year() != sealed).sort("date"),
            vix=vix.filter(pl.col("date").dt.year() != sealed).sort("date"),
        )


def to_utc_naive(ts_et: datetime) -> datetime:
    return ts_et.replace(tzinfo=ET).astimezone(UTC).replace(tzinfo=None)


def minutes_body(text: str) -> str:
    """Drop the attendee list: start at the first policy section heading, if one is found."""
    hits = [i for i in (text.find(m) for m in MINUTES_MARKERS) if i >= 0]
    return text[min(hits):] if hits else text


def fed_text(src: MacroSources, cut_et: datetime, c: MacroInputsCfg) -> str:
    cut = to_utc_naive(cut_et)
    docs = src.fed.filter(pl.col("release_ts_utc") < cut)
    parts = []
    for kind in ("statement", "minutes", "presconf"):
        d = docs.filter((pl.col("doc_type") == kind)
                        & (pl.col("release_ts_utc") >= cut - timedelta(days=c.fed_doc_max_days))
                        ).head(1)
        for r in d.iter_rows(named=True):
            body = r["text"] or ""
            if kind == "minutes":
                body = minutes_body(body)
            label = {"statement": "FOMC statement", "minutes": "FOMC minutes",
                     "presconf": "FOMC press conference"}[kind]
            parts.append(f"[{label}, released {r['release_ts_utc']:%Y-%m-%d} UTC]\n"
                         f"{body[: c.fed_doc_chars]}")
    sp = docs.filter((pl.col("doc_type") == "speech")
                     & (pl.col("release_ts_utc") >= cut - timedelta(days=c.fed_speech_days))
                     ).head(c.fed_speech_max)
    for r in sp.iter_rows(named=True):
        parts.append(f"[Speech by {r['speaker']}, {r['release_ts_utc']:%Y-%m-%d}: {r['title']}]\n"
                     f"{(r['text'] or '')[: c.fed_speech_chars]}")
    return "\n\n".join(parts) if parts else "(no Federal Reserve documents in the window)"


def regime_line(src: MacroSources, d: date) -> str:
    rows = src.regime.filter(pl.col("date") <= d)
    if rows.is_empty() or rows.row(-1, named=True)["label"] is None:
        return "unavailable"
    r = rows.row(-1, named=True)
    return (f"quadrant {r['label']}; growth score {r['growth']:+.2f}, inflation score "
            f"{r['inflation']:+.2f}; core PCE 6-month annualized {r['core_pce_6m']:.1f}%, "
            f"5-year breakeven {r['breakeven']:.2f}%")


def vix_line(src: MacroSources, d: date, weeks_back: int) -> str:
    def at(day: date) -> float | None:
        rows = src.vix.filter((pl.col("date") <= day) & (pl.col("date") > day - timedelta(days=7)))
        return None if rows.is_empty() else float(rows["vix"][-1])
    now, past = at(d), at(d - timedelta(weeks=weeks_back))
    if now is None:
        return "unavailable"
    return f"{now:.1f} ({weeks_back} weeks ago: {'n/a' if past is None else f'{past:.1f}'})"


def macro_fields(src: MacroSources, decision_et: datetime, c: MacroInputsCfg) -> dict[str, str]:
    """The macro block of the Risk Manager's prompt, as of the decision close."""
    d = decision_et.date()
    return {
        "fed_documents": fed_text(src, decision_et, c),
        "regime": regime_line(src, d),
        "vix": vix_line(src, d, c.vix_change_weeks),
        "rates": NOT_YET,
        "macro_news": NOT_YET,
    }
