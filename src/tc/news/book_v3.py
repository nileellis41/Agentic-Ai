"""News-arm book v3: no fixed hold. Exit on take-profit, stop-loss, flat movement, or the
max-hold backstop. Half the equity at most is invested. Rules: config/news_book_v3.yaml.

Reuses Position and intraday_exit from book v2 (unchanged, so v2's freeze still holds).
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

from tc.news.book import Bar, Position, Signal, intraday_exit

TRADING_DAYS = 252
FAR = 10**9


class V3Settings(BaseModel):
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
    flat_band: float
    max_hold_days: int
    fit_stop_mult: list[float]
    fit_take_mult: list[float]
    fit_flat_days: list[int]


def load_v3(path: Path) -> V3Settings:
    with path.open(encoding="utf-8") as f:
        return V3Settings.model_validate(yaml.safe_load(f))


@dataclass(frozen=True)
class ExitRule:
    signal: str
    threshold: float
    stop_mult: float
    take_mult: float
    flat_days: int
    flat_band: float
    max_hold_days: int


@dataclass
class Counts:
    capped_entries: int = 0
    skipped_no_room: int = 0
    skipped_no_bar: int = 0
    held_without_bar: int = 0
    already_held: int = 0
    reversed: int = 0
    exits: dict[str, int] = field(default_factory=dict)


def entry_weight(x: float, vol: float, p: V3Settings) -> float:
    risk = p.target_annual_vol / math.sqrt(TRADING_DAYS) / math.sqrt(p.positions_target)
    return math.copysign(min(p.max_name_weight, abs(x) * risk / vol), x)


def is_flat(pos: Position, close: float, days_held: int, r: ExitRule) -> bool:
    if days_held < r.flat_days:
        return False
    return abs(close / pos.entry_px - 1) < r.flat_band * pos.vol * math.sqrt(days_held)


def close_exit(pos: Position, close: float, i: int, last: bool, r: ExitRule) -> str | None:
    held = i - pos.entry_idx + 1
    if is_flat(pos, close, held, r):
        return "flat"
    if held >= r.max_hold_days:
        return "max_hold"
    return "period_end" if last else None


def run_v3(days: list[date], signals: dict[date, list[Signal]], px: dict[tuple[str, date], Bar],
           spy: dict[date, Bar], r: ExitRule, p: V3Settings
           ) -> tuple[pl.DataFrame, pl.DataFrame, Counts]:
    side_cost = (p.cost_bp_side_stock + p.cost_bp_side_hedge) / 1e4
    cash = peak = equity = p.start_equity_usd
    book: dict[str, Position] = {}
    daily: list[dict] = []
    trades: list[dict] = []
    k = Counts()

    def close(pos: Position, i: int, fill: float, spy_px: float, reason: str) -> float:
        slip = p.stop_slippage_bp / 1e4 if reason == "stop" else 0.0
        exit_cost = abs(pos.notional) * (side_cost + slip)
        gross = pos.value(fill, spy_px)
        k.exits[reason] = k.exits.get(reason, 0) + 1
        trades.append({"symbol": pos.symbol, "side": "long" if pos.side > 0 else "short",
                       "signal": pos.signal, "entry_date": pos.entry_date,
                       "exit_date": days[i], "days_held": i - pos.entry_idx + 1,
                       "exit_reason": reason, "notional_usd": pos.notional,
                       "entry_px": pos.entry_px, "exit_px": fill, "stop_px": pos.stop_px,
                       "take_px": pos.take_px, "stock_ret": fill / pos.entry_px - 1,
                       "spy_ret": spy_px / pos.spy_entry - 1, "pnl_usd_gross": gross,
                       "cost_usd": exit_cost + abs(pos.notional) * side_cost,
                       "pnl_usd_net": gross - exit_cost - abs(pos.notional) * side_cost})
        return gross - exit_cost

    for i, d in enumerate(days):
        so, _, _, sc = spy[d]
        last_day = i == len(days) - 1
        braked = equity < peak * (1 - p.drawdown_brake)
        day_cost = 0.0
        new: list[tuple[Signal, float, Bar]] = []
        for s in signals.get(d, []):
            side = 1 if s.value > 0 else -1
            held = book.get(s.symbol)
            if held is not None and held.side == side:
                k.already_held += 1
                continue
            bar = px.get((s.symbol, d))
            if bar is None:
                k.skipped_no_bar += 1
                continue
            if held is not None:
                cash += close(held, i, bar[0], so, "reverse")
                day_cost += abs(held.notional) * side_cost
                del book[s.symbol]
                k.reversed += 1
            w = entry_weight(s.value, s.vol, p) * (p.brake_factor if braked else 1.0)
            new.append((s, w, bar))
        if new:
            room = p.max_gross - sum(abs(q.notional) for q in book.values()) / equity
            want = sum(abs(w) for _, w, _ in new)
            scale = 1.0
            if room <= 1e-12:
                k.skipped_no_room += len(new)
                new = []
            elif want > room:
                scale = room / want
                k.capped_entries += len(new)
            for s, w, bar in new:
                side = 1 if w > 0 else -1
                o = bar[0]
                pos = Position(s.symbol, side, w * scale * equity, d, o, so,
                               o * (1 - side * r.stop_mult * s.vol),
                               o * (1 + side * r.take_mult * s.vol), FAR, i, s.value, s.vol)
                book[s.symbol] = pos
                cash -= abs(pos.notional) * side_cost
                day_cost += abs(pos.notional) * side_cost
        for sym in list(book):
            pos = book[sym]
            bar = px.get((sym, d))
            if bar is None:
                k.held_without_bar += 1
                continue
            hit = intraday_exit(pos, bar, i)
            if hit is None:
                reason = close_exit(pos, bar[3], i, last_day, r)
                hit = (reason, bar[3]) if reason else None
            if hit is not None:
                cash += close(pos, i, hit[1], sc, hit[0])
                day_cost += abs(pos.notional) * (side_cost + (
                    p.stop_slippage_bp / 1e4 if hit[0] == "stop" else 0.0))
                del book[sym]
        prev = equity
        for q in book.values():
            bar = px.get((q.symbol, d))
            if bar is not None:
                q.mark = q.value(bar[3], sc)
        equity = cash + sum(q.mark for q in book.values())
        peak = max(peak, equity)
        daily.append({"date": d, "names": len(book),
                      "gross": sum(abs(q.notional) for q in book.values()) / equity,
                      "braked": braked, "pnl": equity / prev - 1, "cost": day_cost / prev,
                      "equity": equity, "cash_usd": equity - sum(
                          abs(q.notional) for q in book.values())})
    if book:
        raise RuntimeError(f"positions left open after the last day: {sorted(book)}")
    trades_df = pl.DataFrame(trades, infer_schema_length=None) if trades else pl.DataFrame()
    return pl.DataFrame(daily), trades_df, k
