"""News-arm book v2: multi-day holds, re-trade on a signal flip, stop-loss and take-profit.

Pure simulation over daily bars. Rules are documented in config/news_book.yaml. Point in time:
a position is opened at the open of the signal day (scores fixed at 09:00, vol through the
previous close); every exit uses only that day's own bar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict

TRADING_DAYS = 252
Bar = tuple[float, float, float, float]  # open, high, low, close


class BookSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    news_config: Path
    start_equity_usd: float
    vol_min_obs: int
    positions_target: int
    target_annual_vol: float
    max_name_weight: float
    max_gross: float
    drawdown_brake: float
    brake_factor: float
    cost_bp_side_stock: float
    cost_bp_side_hedge: float
    stop_slippage_bp: float
    fit_signals: list[Literal["sentiment", "sent_x_mat"]]
    fit_thresholds: list[float]
    fit_hold_days: list[int]
    fit_stop_vol_mult: list[float | None]
    fit_take_vol_mult: list[float | None]


def load_book_settings(path: Path) -> BookSettings:
    with path.open(encoding="utf-8") as f:
        return BookSettings.model_validate(yaml.safe_load(f))


@dataclass(frozen=True)
class Rule:
    signal: str
    threshold: float
    hold_days: int
    stop_mult: float | None
    take_mult: float | None


@dataclass(frozen=True)
class Signal:
    symbol: str
    value: float
    vol: float


@dataclass
class Position:
    symbol: str
    side: int
    notional: float          # signed USD at entry; the SPY leg is -notional
    entry_date: date
    entry_px: float
    spy_entry: float
    stop_px: float | None
    take_px: float | None
    expiry: int              # index of the last trading day held
    entry_idx: int
    signal: float
    vol: float
    mark: float = 0.0        # hedged value at the last close with a bar

    def value(self, px: float, spy: float) -> float:
        return self.notional * ((px / self.entry_px - 1) - (spy / self.spy_entry - 1))


@dataclass
class Counts:
    capped_entries: int = 0
    skipped_no_room: int = 0
    skipped_no_bar: int = 0
    held_without_bar: int = 0
    extended: int = 0
    reversed: int = 0
    exits: dict[str, int] = field(default_factory=dict)


def entry_weight(x: float, vol: float, p: BookSettings) -> float:
    risk = p.target_annual_vol / math.sqrt(TRADING_DAYS) / math.sqrt(p.positions_target)
    w = min(p.max_name_weight, abs(x) * risk / vol)
    return math.copysign(w, x)


def levels(entry: float, side: int, vol: float, r: Rule) -> tuple[float | None, float | None]:
    span = vol * math.sqrt(r.hold_days)
    stop = entry * (1 - side * r.stop_mult * span) if r.stop_mult is not None else None
    take = entry * (1 + side * r.take_mult * span) if r.take_mult is not None else None
    return stop, take


def intraday_exit(pos: Position, bar: Bar, today_idx: int) -> tuple[str, float] | None:
    """Stop or target hit on this bar -> (reason, fill). Stop wins a same-day tie; a gap through
    a level fills at the open (only for positions opened before today)."""
    o, h, lo, _ = bar
    old = pos.entry_idx < today_idx
    if pos.stop_px is not None:
        hit = lo <= pos.stop_px if pos.side > 0 else h >= pos.stop_px
        if hit:
            gapped = old and (o <= pos.stop_px if pos.side > 0 else o >= pos.stop_px)
            return "stop", o if gapped else pos.stop_px
    if pos.take_px is not None:
        hit = h >= pos.take_px if pos.side > 0 else lo <= pos.take_px
        if hit:
            gapped = old and (o >= pos.take_px if pos.side > 0 else o <= pos.take_px)
            return "take", o if gapped else pos.take_px
    return None


def run_book(days: list[date], signals: dict[date, list[Signal]], px: dict[tuple[str, date], Bar],
             spy: dict[date, Bar], rule: Rule, p: BookSettings
             ) -> tuple[pl.DataFrame, pl.DataFrame, Counts]:
    """Simulate the book over `days`. Returns (daily, trades, counts)."""
    side_cost = (p.cost_bp_side_stock + p.cost_bp_side_hedge) / 1e4
    cash = peak = p.start_equity_usd
    equity = cash
    book: dict[str, Position] = {}
    daily: list[dict] = []
    trades: list[dict] = []
    k = Counts()

    def close(pos: Position, d: date, fill: float, spy_px: float, reason: str) -> float:
        cost = abs(pos.notional) * (side_cost + (p.stop_slippage_bp / 1e4 if reason == "stop"
                                                 else 0.0))
        gross = pos.value(fill, spy_px)
        k.exits[reason] = k.exits.get(reason, 0) + 1
        trades.append({"symbol": pos.symbol, "side": "long" if pos.side > 0 else "short",
                       "signal": pos.signal, "entry_date": pos.entry_date, "exit_date": d,
                       "days_held": days.index(d) - pos.entry_idx + 1, "exit_reason": reason,
                       "notional_usd": pos.notional, "entry_px": pos.entry_px, "exit_px": fill,
                       "stock_ret": fill / pos.entry_px - 1,
                       "spy_ret": spy_px / pos.spy_entry - 1, "pnl_usd_gross": gross,
                       "cost_usd": cost + abs(pos.notional) * side_cost,  # entry + exit
                       "pnl_usd_net": gross - cost - abs(pos.notional) * side_cost})
        return gross - cost

    for i, d in enumerate(days):
        so, _, _, sc = spy[d]
        braked = equity < peak * (1 - p.drawdown_brake)
        day_cost = 0.0
        # 1. at the open: reversals, extensions, new entries
        new: list[tuple[Signal, float, Bar]] = []
        for s in signals.get(d, []):
            side = 1 if s.value > 0 else -1
            held = book.get(s.symbol)
            if held is not None and held.side == side:
                held.expiry = max(held.expiry, i + rule.hold_days - 1)
                k.extended += 1
                continue
            bar = px.get((s.symbol, d))
            if bar is None:
                k.skipped_no_bar += 1
                continue
            if held is not None:
                cash += close(held, d, bar[0], so, "reverse")
                del book[s.symbol]
                k.reversed += 1
            w = entry_weight(s.value, s.vol, p) * (p.brake_factor if braked else 1.0)
            new.append((s, w, bar))
        if new:
            used = sum(abs(q.notional) for q in book.values()) / equity
            room = p.max_gross - used
            want = sum(abs(w) for _, w, _ in new)
            scale = 1.0
            if room <= 0:
                k.skipped_no_room += len(new)
                new = []
            elif want > room:
                scale = room / want
                k.capped_entries += len(new)
            for s, w, bar in new:
                side = 1 if w > 0 else -1
                stop, take = levels(bar[0], side, s.vol, rule)
                pos = Position(s.symbol, side, w * scale * equity, d, bar[0], so, stop, take,
                               i + rule.hold_days - 1, i, s.value, s.vol)
                book[s.symbol] = pos
                cash -= abs(pos.notional) * side_cost
                day_cost += abs(pos.notional) * side_cost
        # 2. during the day: stops and targets; 3. at the close: expiries and period end
        for sym in list(book):
            pos = book[sym]
            bar = px.get((sym, d))
            if bar is None:
                k.held_without_bar += 1
                continue
            hit = intraday_exit(pos, bar, i)
            if hit is None and (pos.expiry <= i or i == len(days) - 1):
                hit = ("expiry" if pos.expiry <= i else "period_end", bar[3])
            if hit is not None:
                cash += close(pos, d, hit[1], sc, hit[0])
                day_cost += abs(pos.notional) * side_cost + (
                    abs(pos.notional) * p.stop_slippage_bp / 1e4 if hit[0] == "stop" else 0.0)
                del book[sym]
        # mark to market at the close
        last = equity
        open_val = 0.0
        for q in book.values():
            bar = px.get((q.symbol, d))
            if bar is not None:  # no bar today: carry the last mark
                q.mark = q.value(bar[3], sc)
            open_val += q.mark
        equity = cash + open_val
        peak = max(peak, equity)
        gross = sum(abs(q.notional) for q in book.values()) / equity
        daily.append({"date": d, "names": len(book), "gross": gross, "braked": braked,
                      "pnl": equity / last - 1, "cost": day_cost / last, "equity": equity})
    if book:
        raise RuntimeError(f"positions left open after the last day: {sorted(book)}")
    trades_df = pl.DataFrame(trades, infer_schema_length=None) if trades else pl.DataFrame()
    return pl.DataFrame(daily), trades_df, k
