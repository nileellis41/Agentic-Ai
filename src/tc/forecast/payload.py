"""Pre-release payload for the 8-K forecast: only data timestamped strictly before the cutoff.

Rule 1 is enforced twice: every component filters on `< cutoff`, and every item that enters
the payload records its source timestamp in `sources`, which `assert_point_in_time` checks.
Timestamps per source:
- press releases, SEC filings: EDGAR acceptance time;
- headlines: the later of created and updated (both must be before the cutoff);
- XBRL facts: filing DATE only, so a fact counts only if filed on a day before the cutoff's day;
- daily bars: the bar's close (date at the cutoff time of day), so the cutoff session's own bar
  is excluded when the cutoff is at the close.
Missing data is the word "unavailable" and its name goes in `missing` (rule 6). Structured
fields carry no calendar dates (ages and quarter offsets only); press-release text is quoted
as filed and does contain dates: masking is a separate step."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

import polars as pl

from tc.config import FinancialsConfig
from tc.events.build import classify_timing
from tc.features.financials import quarter_series
from tc.forecast.config import ForecastConfig
from tc.screener.payload import UNAVAILABLE, filings_notes

TIMING_WORDS = {"amc": "after the close", "bmo": "before the open",
                "intraday": "during market hours"}
ASSUMPTION = ("The release date used is the actual EDGAR filing date, standing in for the "
              "company's pre-announced earnings date.")


@dataclass(frozen=True)
class ForecastInputs:
    """All frames are pre-loaded and may hold any dates; the builder does the filtering.
    releases: symbol, accession, acceptance_et, text (null when not fetched)
    stories: symbol, created_at_et, updated_at_et, headline (source/roundup filtered)
    filings: symbol, form, acceptance_et, items
    facts: symbol, tag, unit, start, end, val, form, filed (xbrl_facts + EPS facts)
    bars: symbol, date, close (stock and benchmark)."""
    releases: pl.DataFrame
    stories: pl.DataFrame
    filings: pl.DataFrame
    facts: pl.DataFrame
    bars: pl.DataFrame


@dataclass
class Built:
    payload: dict[str, Any]
    sources: list[tuple[str, datetime]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def _age(ts: datetime, cutoff: datetime) -> str:
    h = (cutoff - ts).total_seconds() / 3600
    return f"{h / 24:.0f}d before cutoff" if h >= 48 else f"{h:.0f}h before cutoff"


def prior_releases(inp: ForecastInputs, symbol: str, accession: str, cutoff: datetime,
                   fc: ForecastConfig, out: Built) -> list[dict[str, Any]]:
    rows = (inp.releases.filter((pl.col("symbol") == symbol)
                                & (pl.col("acceptance_et") < cutoff)
                                & (pl.col("accession") != accession))
            .sort("acceptance_et", descending=True).head(fc.prior_releases.count))
    if rows.is_empty():
        out.missing.append("prior_releases")
    items = []
    for i, (ts, text) in enumerate(rows.select("acceptance_et", "text").iter_rows(), start=1):
        if text is None:
            out.missing.append(f"prior_release_text_{i}")
        else:
            out.sources.append(("release", ts))
        items.append({"releases_back": i, "age": _age(ts, cutoff),
                      "text": " ".join(text.split())[: fc.prior_releases.max_chars]
                      if text else UNAVAILABLE})
    return items


def headlines(inp: ForecastInputs, symbol: str, cutoff: datetime, fc: ForecastConfig,
              out: Built) -> list[str]:
    s = fc.context
    rows = (inp.stories.filter((pl.col("symbol") == symbol)
                               & (pl.col("created_at_et") < cutoff)
                               & (pl.col("updated_at_et") < cutoff)
                               & (pl.col("created_at_et")
                                  >= cutoff - timedelta(days=s.headline_lookback_days)))
            .sort("created_at_et", descending=True)
            .unique(subset=["headline"], keep="first", maintain_order=True)
            .head(s.max_headlines))
    if rows.is_empty():
        out.missing.append("headlines")
        return [UNAVAILABLE]
    res = []
    for c, u, h in rows.select("created_at_et", "updated_at_et", "headline").iter_rows():
        out.sources.append(("headline", max(c, u)))
        res.append(f"[{_age(c, cutoff)}] {' '.join(h.split())[: s.max_chars_per_story]}")
    return res


def sec_notes(inp: ForecastInputs, symbol: str, cutoff: datetime, fc: ForecastConfig,
              out: Built) -> str:
    lo = cutoff - timedelta(days=fc.context.filings_lookback_days)
    used = inp.filings.filter((pl.col("symbol") == symbol) & (pl.col("acceptance_et") < cutoff)
                              & (pl.col("acceptance_et") >= lo))
    out.sources.extend(("filing", ts) for ts in used["acceptance_et"].to_list())
    return filings_notes(inp.filings, symbol, cutoff, fc.context)


def _pct(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b == 0 else round((a / b - 1) * 100, 1)


def _year_ago(series: dict, end, tol: int):
    want = end - timedelta(days=364)
    near = [d for d in series if abs((d - want).days) <= tol + 7]
    return min(near, key=lambda d: abs((d - want).days)) if near else None


def fundamentals(inp: ForecastInputs, symbol: str, cutoff: datetime, fc: ForecastConfig,
                 fin: FinancialsConfig, out: Built) -> dict[str, Any]:
    """Last Q quarters per metric, from 10-Q/10-K facts filed on a day before the cutoff's day.
    First tag in config order with any quarter wins (no mixing inside one series)."""
    day = cutoff.date()
    f = (inp.facts.filter((pl.col("symbol") == symbol) & pl.col("form").is_in(fin.forms)
                          & (pl.col("filed") < day))
         .sort("filed", "accn").unique(subset=["tag", "unit", "start", "end"], keep="last",
                                       maintain_order=True))
    metrics: dict[str, list[str]] = {m: getattr(fin.tags, m) for m in fc.fundamentals.metrics}
    metrics["eps_diluted"] = fc.fundamentals.eps_tags
    res: dict[str, Any] = {}
    for name, tags in metrics.items():
        unit_ok = pl.col("unit") == ("USD/shares" if name == "eps_diluted" else "USD")
        series, used = {}, None
        for tag in tags:
            series = quarter_series(f.filter(unit_ok), tag, fin)
            if series:
                used = tag
                break
        if not series:
            out.missing.append(f"fundamentals_{name}")
            res[name] = UNAVAILABLE
            continue
        ends = sorted(series, reverse=True)[: fc.fundamentals.quarters]
        filed = f.filter((pl.col("tag") == used) & pl.col("end").is_in(ends))["filed"].max()
        out.sources.append(("fact", datetime.combine(filed, time(0))))
        res[name] = [{"quarters_back": i, "value": series[e],
                      "yoy_pct": _pct(series[e], series.get(_year_ago(series, e,
                                                                      fin.yoy_tolerance_days)))}
                     for i, e in enumerate(ends, start=1)]
    return res


def price_context(inp: ForecastInputs, symbol: str, cutoff: datetime, fc: ForecastConfig,
                  max_gap_days: int, holdout_year: int, out: Built) -> dict[str, Any]:
    """Returns over the last W sessions whose close is before the cutoff. A window that spans a
    calendar gap (the sealed year) or reaches into the holdout year is unavailable."""
    p = fc.price_context
    closes_at = pl.col("date").dt.combine(fc.cutoff.time_et)
    res: dict[str, Any] = {}
    series: dict[str, list[tuple]] = {}
    for who in (symbol, p.benchmark):
        b = (inp.bars.filter((pl.col("symbol") == who) & (closes_at < cutoff)
                             & (pl.col("date").dt.year() != holdout_year))
             .sort("date").select("date", "close"))
        series[who] = list(b.iter_rows())
    need = max([*p.windows_sessions, p.vol_sessions]) + 1
    for who, rows in series.items():
        tail = rows[-need:]
        if len(tail) < need or any((b[0] - a[0]).days > max_gap_days
                                   for a, b in zip(tail, tail[1:], strict=False)):
            out.missing.append(f"price_context_{who}")
            return {"status": UNAVAILABLE}
        out.sources.append(("bar", datetime.combine(tail[-1][0], fc.cutoff.time_et)))
    stock, bench = series[symbol], series[p.benchmark]
    for w in p.windows_sessions:
        r = _pct(stock[-1][1], stock[-1 - w][1])
        rb = _pct(bench[-1][1], bench[-1 - w][1])
        res[f"ret_{w}s_pct"] = r
        res[f"excess_{w}s_pct"] = None if r is None or rb is None else round(r - rb, 1)
    n = p.vol_sessions
    rets = [b[1] / a[1] - 1 for a, b in zip(stock[-n - 1:-1], stock[-n:], strict=True)]
    mean = sum(rets) / len(rets)
    res[f"daily_vol_{p.vol_sessions}s_pct"] = round(
        (sum((x - mean) ** 2 for x in rets) / (len(rets) - 1)) ** 0.5 * 100, 2)
    return res


def build_forecast_payload(event: dict[str, Any], sector: str | None, cutoff: datetime,
                           inp: ForecastInputs, fc: ForecastConfig, fin: FinancialsConfig,
                           holdout_year: int) -> Built:
    """event: symbol, accession, release_ts. The cutoff comes from `forecast_cutoff`."""
    sym, acc = event["symbol"], event["accession"]
    out = Built(payload={})
    if sector is None:
        out.missing.append("sector")
    out.payload = {
        "ticker": sym,
        "sector": sector or UNAVAILABLE,
        "target": fc.target,
        "schedule": {
            "sessions_until_release": fc.cutoff.lead_sessions,
            "release_timing": TIMING_WORDS[classify_timing(event["release_ts"])],
            "assumption": ASSUMPTION,
        },
        "prior_releases": prior_releases(inp, sym, acc, cutoff, fc, out),
        "fundamentals": fundamentals(inp, sym, cutoff, fc, fin, out),
        "price_context": price_context(inp, sym, cutoff, fc, fc.cutoff.max_calendar_gap_days,
                                       holdout_year, out),
        "recent_headlines": headlines(inp, sym, cutoff, fc, out),
        "sec_filings_notes": sec_notes(inp, sym, cutoff, fc, out),
        "macro": fc.macro,
        "consensus": fc.consensus,
    }
    assert_point_in_time(out, cutoff)
    return out


class PointInTimeError(AssertionError):
    pass


def assert_point_in_time(built: Built, cutoff: datetime) -> None:
    late = [(k, ts) for k, ts in built.sources if ts >= cutoff]
    if late:
        raise PointInTimeError(f"{len(late)} payload items at or after cutoff {cutoff}: {late[:3]}")


def structured_text(payload: dict[str, Any]) -> str:
    """The payload as JSON without the press-release texts (which are quoted as filed)."""
    stripped = {k: v for k, v in payload.items() if k != "prior_releases"}
    stripped["prior_releases"] = [{k: v for k, v in r.items() if k != "text"}
                                  for r in payload["prior_releases"]]
    return json.dumps(stripped, default=str)
