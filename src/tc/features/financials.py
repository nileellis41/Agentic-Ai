"""Quant arm v2 features: industry-specific KPIs from company financials known before the release.

Point-in-time (rule 1): a fact counts only if its form is a periodic report in
`financials.forms` and it was filed strictly before the release date. The release date is
earlier than or equal to the decision date, and the reported quarter's own 10-Q or 10-K is never
filed before its release, so these features always describe the prior quarter or earlier.
When a period was reported more than once (a 10-K comparative, an amendment), the latest
filing before the cutoff wins: that is what was known at the time.

The company's SIC code picks its industry (config `financials.industries`), and the industry
picks which KPIs are computed. Each event uses one anchor quarter: the latest quarter with
revenue (net interest income for banks). Every KPI compares that quarter with the same quarter
a year earlier. A YoY pair uses the first configured tag that has both periods, so a tag change
does not mix definitions inside one ratio. Nothing is imputed: a missing KPI stays null and its
name goes in `fin_missing`. Scoring (signs, z-scores, composite) is in `tc.backtest.quant_v2`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import get_args

import polars as pl

from tc.config import FinancialsConfig, Industry, KpiName

KPI_NAMES: tuple[str, ...] = get_args(KpiName)
FIN_SCHEMA = {
    "symbol": pl.String, "accession": pl.String, "industry": pl.String, "sic": pl.Int64,
    "fin_period_end": pl.Date, "fin_lag_days": pl.Int64,
    **{f"kpi_{k}": pl.Float64 for k in KPI_NAMES},
    "fin_tags": pl.String, "fin_missing": pl.String,
}

Series = dict[date, float]


def kpi_col(name: str) -> str:
    return f"kpi_{name}"


def known_facts(facts: pl.DataFrame, cutoff: date, forms: list[str]) -> pl.DataFrame:
    """Facts from periodic reports filed before `cutoff`, one per (tag, start, end): the latest."""
    return (
        facts.filter(pl.col("form").is_in(forms) & (pl.col("filed") < cutoff)
                     & (pl.col("unit") == "USD"))
        .sort("filed", "accn")
        .unique(subset=["tag", "start", "end"], keep="last", maintain_order=True)
    )


def _days(start: date, end: date) -> int:
    return (end - start).days + 1


def quarter_series(known: pl.DataFrame, tag: str, cfg: FinancialsConfig) -> Series:
    """Quarterly values by period end. A missing fourth quarter is the fiscal year minus the
    year-to-date figure that shares its start date (10-Ks rarely tag the fourth quarter alone)."""
    rows = known.filter((pl.col("tag") == tag) & pl.col("start").is_not_null())
    q, y = cfg.quarter_days, cfg.year_days
    durations = [(s, e, v) for s, e, v in rows.select("start", "end", "val").iter_rows()]
    out: Series = {e: v for s, e, v in durations if q.min <= _days(s, e) <= q.max}
    ytd = {(s, e): v for s, e, v in durations}
    for s, e, v in durations:
        if not (y.min <= _days(s, e) <= y.max) or e in out:
            continue
        for (ys, ye), yv in ytd.items():
            if ys == s and ye < e and q.min <= (e - ye).days <= q.max:
                out[e] = v - yv
                break
    return out


def instant_series(known: pl.DataFrame, tag: str) -> Series:
    rows = known.filter((pl.col("tag") == tag) & pl.col("start").is_null())
    return dict(rows.select("end", "val").iter_rows())


def year_ago(series: Series, end: date, tolerance: int) -> date | None:
    """The period end closest to one year before `end`, within the tolerance."""
    target = end - timedelta(days=365)
    near = [d for d in series if abs((d - target).days) <= tolerance]
    return min(near, key=lambda d: abs((d - target).days)) if near else None


@dataclass(frozen=True)
class Pair:
    tag: str
    now: float
    ago: float


def yoy_pair(series_by_tag: dict[str, Series], end: date, tolerance: int) -> Pair | None:
    """First tag in priority order with a value at `end` and a year earlier."""
    for tag, series in series_by_tag.items():
        if end in series:
            prior = year_ago(series, end, tolerance)
            if prior is not None:
                return Pair(tag, series[end], series[prior])
    return None


def growth(pair: Pair | None) -> float | None:
    if pair is None or pair.ago <= 0:
        return None
    return pair.now / pair.ago - 1.0


def _spread(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def _margin_change(rev: Pair | None, op: Pair | None) -> float | None:
    if rev is None or op is None or rev.now <= 0 or rev.ago <= 0:
        return None
    return op.now / rev.now - op.ago / rev.ago


# Concept -> is it a flow (quarterly duration) or a balance (instant)?
FLOW_CONCEPTS = {"revenue", "operating_income", "net_interest_income", "provision",
                 "gross_profit", "cost_of_revenue"}


class Pairs:
    """Lazily built YoY pairs for one event's anchor quarter, with the tags used."""

    def __init__(self, known: pl.DataFrame, end: date, cfg: FinancialsConfig) -> None:
        self._known, self._end, self._cfg = known, end, cfg
        self._cache: dict[str, Pair | None] = {}
        self.extra_tags: dict[str, str] = {}  # tags used by multi-quarter KPIs

    def series(self, concept: str) -> dict[str, Series]:
        tags = getattr(self._cfg.tags, concept)
        if concept in FLOW_CONCEPTS:
            return {t: quarter_series(self._known, t, self._cfg) for t in tags}
        return {t: instant_series(self._known, t) for t in tags}

    def __call__(self, concept: str) -> Pair | None:
        if concept not in self._cache:
            self._cache[concept] = yoy_pair(
                self.series(concept), self._end, self._cfg.yoy_tolerance_days
            )
        return self._cache[concept]

    def tags(self) -> str:
        pairs = [f"{c}={p.tag}" for c, p in self._cache.items() if p is not None]
        return ";".join([*pairs, *(f"{c}={t}" for c, t in self.extra_tags.items())])

    @property
    def end(self) -> date:
        return self._end


def _prov_chg(p: Pairs) -> float | None:
    prov, loans = p("provision"), p("loans")
    if prov is None or loans is None or loans.now <= 0:
        return None
    return (prov.now - prov.ago) / loans.now


def last_quarters(series: Series, end: date, n: int, cfg: FinancialsConfig) -> list[date] | None:
    """The n contiguous quarter ends up to `end`, newest first; None if any is missing."""
    ends = sorted((d for d in series if d <= end), reverse=True)
    if not ends or ends[0] != end or len(ends) < n:
        return None
    picked = ends[:n]
    gaps = [(a - b).days for a, b in zip(picked, picked[1:], strict=False)]
    if any(not cfg.quarter_days.min <= g <= cfg.quarter_days.max for g in gaps):
        return None
    return picked


def _gross_margin_trend(p: Pairs) -> float | None:
    """Trailing-4-quarter gross margin minus the 4 quarters before (8 contiguous quarters).
    Gross profit is tagged, or revenue minus cost of revenue. Each input uses one tag across
    all 8 quarters, first in priority order; nothing is mixed or filled in."""
    cfg = p._cfg
    for rev_tag, rev in p.series("revenue").items():
        ends = last_quarters(rev, p.end, 8, cfg)
        if ends is None:
            continue
        gp: list[float] | None = None
        for tag, s in p.series("gross_profit").items():
            if all(d in s for d in ends):
                gp, used = [s[d] for d in ends], tag
                break
        if gp is None:
            for tag, s in p.series("cost_of_revenue").items():
                if all(d in s for d in ends):
                    gp, used = [rev[d] - s[d] for d in ends], f"{rev_tag}-{tag}"
                    break
        if gp is None:
            return None
        r = [rev[d] for d in ends]
        if sum(r[:4]) <= 0 or sum(r[4:]) <= 0:
            return None
        p.extra_tags["gross_margin"] = used
        return sum(gp[:4]) / sum(r[:4]) - sum(gp[4:]) / sum(r[4:])
    return None


KPI_FUNCS: dict[str, Callable[[Pairs], float | None]] = {
    "rev_growth": lambda p: growth(p("revenue")),
    "margin_chg": lambda p: _margin_change(p("revenue"), p("operating_income")),
    "inv_vs_sales": lambda p: _spread(growth(p("inventory")), growth(p("revenue"))),
    "rec_vs_sales": lambda p: _spread(growth(p("receivables")), growth(p("revenue"))),
    "deferred_rev_growth": lambda p: growth(p("deferred_revenue")),
    "customer_deposit_growth": lambda p: growth(p("customer_deposits")),
    "backlog_growth": lambda p: growth(p("backlog")),
    "loan_growth": lambda p: growth(p("loans")),
    "dep_growth": lambda p: growth(p("deposits")),
    "nii_growth": lambda p: growth(p("net_interest_income")),
    "prov_chg": _prov_chg,
    "gross_margin_trend": _gross_margin_trend,
}
if set(KPI_FUNCS) != set(KPI_NAMES):
    raise RuntimeError("every KpiName needs a function in KPI_FUNCS")


def anchor_quarter(known: pl.DataFrame, concept: str, cfg: FinancialsConfig) -> date | None:
    ends = [
        d for t in getattr(cfg.tags, concept) for d in quarter_series(known, t, cfg)
    ]
    return max(ends) if ends else None


def event_features(
    known: pl.DataFrame, release: date, industry: Industry, cfg: FinancialsConfig
) -> dict:
    """One event's KPIs, for its industry only, from facts already cut at the release date."""
    end = anchor_quarter(known, industry.anchor, cfg)
    out: dict = {"industry": industry.name, "fin_period_end": end,
                 "fin_lag_days": None if end is None else (release - end).days}
    if end is None or (release - end).days > cfg.max_lag_days:
        reason = "no_anchor_quarter" if end is None else "stale_financials"
        return {**out, "fin_tags": "", "fin_missing": reason}
    pairs = Pairs(known, end, cfg)
    # Every KPI v3 can use; v2 scores only `industry.kpis`, so the extras do not change it.
    values = {k: KPI_FUNCS[k](pairs) for k in cfg.kpis_for(industry, "v3")}
    missing = ",".join(k for k, v in values.items() if v is None)
    return {**out, **{kpi_col(k): v for k, v in values.items()},
            "fin_tags": pairs.tags(), "fin_missing": missing or None}


def build_financial_features(
    events: pl.DataFrame, facts: pl.DataFrame, sic: dict[str, int | None],
    cfg: FinancialsConfig,
) -> pl.DataFrame:
    """One row per event. No SIC, no matching industry or no facts: a row with the reason."""
    rows = []
    for symbol, accession, release_ts in events.select(
        "symbol", "accession", "release_ts"
    ).iter_rows():
        code = sic.get(symbol)
        base = {"symbol": symbol, "accession": accession, "sic": code}
        industry = None if code is None else cfg.industry_for(code)
        own = facts.filter(pl.col("symbol") == symbol)
        if code is None or industry is None or own.is_empty():
            reason = "no_sic" if code is None else "no_industry" if industry is None \
                else "no_facts"
            rows.append({**base, "fin_missing": reason})
            continue
        release = release_ts.date()
        known = known_facts(own, release, cfg.forms)
        rows.append({**base, **event_features(known, release, industry, cfg)})
    return pl.DataFrame(rows, schema=FIN_SCHEMA)
