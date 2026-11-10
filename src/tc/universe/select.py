"""Seeded universe draw on a sector x size grid, using only data dated at the start of the sample.

Input: one row per eligible company with symbol, sector and market_cap as of the membership date.
Filters that need other data (one share class per company, EDGAR coverage) happen before this.
"""

from __future__ import annotations

import random

import polars as pl

TIERS = 3
EXCLUDED_SYMBOLS = frozenset({"BRK.B", "BRK-B"})


def sector_quotas(counts: dict[str, int], total: int) -> dict[str, int]:
    """Quotas proportional to the index, by largest remainder."""
    population = sum(counts.values())
    if total > population:
        raise ValueError(f"cannot draw {total} from {population}")
    exact = {s: n * total / population for s, n in counts.items()}
    quotas = {s: int(v) for s, v in exact.items()}
    by_remainder = sorted(exact, key=lambda s: (quotas[s] - exact[s], s))
    for s in by_remainder[: total - sum(quotas.values())]:
        quotas[s] += 1
    return quotas


def select_universe(members: pl.DataFrame, total: int, seed: int) -> pl.DataFrame:
    """Return every company with a draw order. `selected` is the frozen list.

    Terciles split on market cap across all sectors, and each sector's quota is shared equally
    among them. Unselected rows keep their order in the cell: the only allowed replacement, for
    data failure, is the next draw in the same cell.
    """
    eligible = members.filter(~pl.col("symbol").is_in(list(EXCLUDED_SYMBOLS))).sort("symbol")
    ranked = eligible.with_columns(
        ((pl.col("market_cap").rank("ordinal") - 1) * TIERS // eligible.height)
        .cast(pl.Int64)
        .alias("size_tier")
    )
    counts = dict(ranked.group_by("sector").len().iter_rows())
    quotas = sector_quotas(counts, total)
    rng = random.Random(seed)
    rows: list[dict] = []
    for sector in sorted(quotas):
        wanted = _tier_quotas(ranked, sector, quotas[sector])
        for tier in range(TIERS):
            cell = ranked.filter((pl.col("sector") == sector) & (pl.col("size_tier") == tier))
            for draw, row in enumerate(rng.sample(cell.to_dicts(), cell.height)):
                rows.append({**row, "draw": draw, "selected": draw < wanted[tier]})
    return pl.DataFrame(rows).sort("sector", "size_tier", "draw")


def _tier_quotas(ranked: pl.DataFrame, sector: str, quota: int) -> dict[int, int]:
    """Share a sector's quota equally across tiers, passing the excess of a thin tier onward."""
    sizes = {
        t: ranked.filter((pl.col("sector") == sector) & (pl.col("size_tier") == t)).height
        for t in range(TIERS)
    }
    wanted = dict.fromkeys(sizes, 0)
    for _ in range(quota):
        open_tiers = [t for t in sizes if wanted[t] < sizes[t]]
        wanted[min(open_tiers, key=lambda t: (wanted[t], t))] += 1
    return wanted
