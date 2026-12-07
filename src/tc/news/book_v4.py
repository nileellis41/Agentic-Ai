"""News-arm book v4: pre-earnings run-up. Long at the close after supportive news when an
expected earnings date is a few days away; exit on stop / take-profit / momentum fade /
earnings / backstop. Rules: config/news_book_v4.yaml."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict

from tc.news.book import Bar, Position, intraday_exit

TRADING_DAYS = 252


class V4Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    news_config: Path
    start_equity_usd: float
    vol_min_obs: int
    max_gross: float
    max_name_weight: float
    positions_target: int
    target_annual_vol: float
    drawdown_brake: float
    brake_factor: float
    cost_bp_side_stock: float
    cost_bp_side_hedge: float
    stop_slippage_bp: float
    signal: Literal["sentiment", "sent_x_mat"]
    threshold: float
    expected_lag_days: int
    max_map_gap_days: int
    momentum_days: int
    max_hold_days: int
    fit_days_before: list[int]
    fit_stop_mult: list[float]
    fit_take_mult: list[float]
    fit_earnings_exit: list[Literal["before", "through"]]


def load_v4(path: Path) -> V4Settings:
    with path.open(encoding="utf-8") as f:
        return V4Settings.model_validate(yaml.safe_load(f))


@dataclass(frozen=True)
class RunupRule:
    days_before: int
    stop_mult: float
    take_mult: float
    earnings_exit: str


@dataclass(frozen=True)
class Entry:
    symbol: str
    value: float
    vol: float
    exp_idx: int   # calendar index of the expected earnings reaction day


@dataclass
class Counts:
    capped_entries: int = 0
    skipped_no_room: int = 0
    already_held: int = 0
    held_without_bar: int = 0
    exits: dict[str, int] = field(default_factory=dict)


def entry_weight(x: float, vol: float, p: V4Settings) -> float:
    risk = p.target_annual_vol / math.sqrt(TRADING_DAYS) / math.sqrt(p.positions_target)
    return min(p.max_name_weight, abs(x) * risk / vol)


def run_v4(days: list[date], idx: dict[date, int], entries: dict[date, list[Entry]],
           px: dict[tuple[str, date], Bar], sma: dict[tuple[str, date], float],
           spy: dict[date, Bar], r: RunupRule, p: V4Settings
           ) -> tuple[pl.DataFrame, pl.DataFrame, Counts]:
    """Entries arrive already filtered (signal, vol, 2 <= exp_idx - idx[d] <= days_before)."""
    side_cost = (p.cost_bp_side_stock + p.cost_bp_side_hedge) / 1e4
    cash = peak = equity = p.start_equity_usd
    book: dict[str, tuple[Position, int]] = {}
    daily: list[dict] = []
    trades: list[dict] = []
    k = Counts()

    def close(pos: Position, exp: int, i: int, fill: float, spy_px: float, reason: str
              ) -> float:
        slip = p.stop_slippage_bp / 1e4 if reason == "stop" else 0.0
        exit_cost = abs(pos.notional) * (side_cost + slip)
        gross = pos.value(fill, spy_px)
        k.exits[reason] = k.exits.get(reason, 0) + 1
        trades.append({"symbol": pos.symbol, "side": "long", "signal": pos.signal,
                       "entry_date": pos.entry_date, "exit_date": days[i],
                       "days_held": i - pos.entry_idx, "exit_reason": reason,
                       "days_to_expected_at_entry": exp - idx[pos.entry_date],
                       "notional_usd": pos.notional, "entry_px": pos.entry_px,
                       "exit_px": fill, "stop_px": pos.stop_px, "take_px": pos.take_px,
                       "stock_ret": fill / pos.entry_px - 1,
                       "spy_ret": spy_px / pos.spy_entry - 1, "pnl_usd_gross": gross,
                       "cost_usd": exit_cost + abs(pos.notional) * side_cost,
                       "pnl_usd_net": gross - exit_cost - abs(pos.notional) * side_cost})
        return gross - exit_cost

    for i, d in enumerate(days):
        so, _, _, sc = spy[d]
        di = idx[d]
        last_day = i == len(days) - 1
        braked = equity < peak * (1 - p.drawdown_brake)
        day_cost = 0.0
        # 1. existing positions: intraday stop / take, then close-time exits
        for sym in list(book):
            pos, exp = book[sym]
            bar = px.get((sym, d))
            if bar is None:
                k.held_without_bar += 1
                continue
            hit = intraday_exit(pos, bar, i)
            if hit is None:
                held = i - pos.entry_idx
                c = bar[3]
                if r.earnings_exit == "before" and di >= exp - 1:
                    hit = ("earnings", c)
                elif (m := sma.get((sym, d))) is not None and c < m:
                    hit = ("momentum", c)
                elif held >= p.max_hold_days:
                    hit = ("max_hold", c)
                elif last_day:
                    hit = ("period_end", c)
            if hit is not None:
                cash += close(pos, exp, i, hit[1], sc, hit[0])
                day_cost += abs(pos.notional) * (side_cost + (
                    p.stop_slippage_bp / 1e4 if hit[0] == "stop" else 0.0))
                del book[sym]
        # 2. new entries at the close (not on the last day)
        new = []
        for e in ([] if last_day else entries.get(d, [])):
            if e.symbol in book:
                k.already_held += 1
                continue
            new.append((e, entry_weight(e.value, e.vol, p) * (p.brake_factor if braked else 1)))
        if new:
            room = p.max_gross - sum(abs(q.notional) for q, _ in book.values()) / equity
            want = sum(w for _, w in new)
            scale = 1.0
            if room <= 1e-12:
                k.skipped_no_room += len(new)
                new = []
            elif want > room:
                scale = room / want
                k.capped_entries += len(new)
            for e, w in new:
                c = px[(e.symbol, d)][3]
                pos = Position(e.symbol, 1, w * scale * equity, d, c, sc,
                               c * (1 - r.stop_mult * e.vol), c * (1 + r.take_mult * e.vol),
                               10**9, i, e.value, e.vol)
                book[e.symbol] = (pos, e.exp_idx)
                cash -= abs(pos.notional) * side_cost
                day_cost += abs(pos.notional) * side_cost
        prev = equity
        for q, _ in book.values():
            bar = px.get((q.symbol, d))
            if bar is not None:
                q.mark = q.value(bar[3], sc)
        equity = cash + sum(q.mark for q, _ in book.values())
        peak = max(peak, equity)
        invested = sum(abs(q.notional) for q, _ in book.values())
        daily.append({"date": d, "names": len(book), "gross": invested / equity,
                      "braked": braked, "pnl": equity / prev - 1, "cost": day_cost / prev,
                      "equity": equity, "cash_usd": equity - invested})
    if book:
        raise RuntimeError(f"positions left open after the last day: {sorted(book)}")
    trades_df = pl.DataFrame(trades, infer_schema_length=None) if trades else pl.DataFrame()
    return pl.DataFrame(daily), trades_df, k
