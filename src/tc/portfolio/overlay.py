"""Version C: LLM risk overlay on the enhanced index V1 (docs/overlay_prereg.md).

Pipeline: `build_inputs` (point-in-time prompts per decision, written once and hashed) ->
`call_model` (one cached call per decision; OpenRouter or a vLLM server on the HPC) ->
`score` (V1 with the LLM's cuts vs V1, plus the rules-only control C0 and the placebo).

The LLM can only lower weights: a name's target is V1's target times a multiplier (1, 0.5, 0),
the book's gross is V1 times a level (1, 0.85, 0.7, 0.5), and freed weight goes to cash.
A decision at close t changes the target from t; the trade happens at close t+1.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict

from tc.portfolio import enhanced as en
from tc.portfolio.engine import _sha, prereg_sections

SEALED_YEAR = 2025
FROZEN_CODE = ("src/tc/portfolio/overlay.py",)
CLOSE = time(16, 0)
ET = ZoneInfo("America/New_York")
USER_MARK = "=== USER ==="
_FIELD = re.compile(r"<<(\w+)>>")
SINGLE_ACTIONS = ("hold", "trim", "veto")
Kind = Literal["filing", "pre_earnings", "post_earnings", "weekly"]
SINGLE_KINDS = ("filing", "pre_earnings", "post_earnings")


# --- config -----------------------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class InputsCfg(_Strict):
    filing_chars: int
    release_chars: int
    prior_release_max_days: int
    news_days_trigger: int
    news_days_earnings: int
    news_max_items: int
    news_max_symbols: int
    fed_speech_days: int
    fed_speech_chars: int
    fed_speech_max: int
    fed_doc_max_days: int
    fed_doc_chars: int


class ActionsCfg(_Strict):
    trim_multiple: float
    cut_days: int
    gross_levels: list[float]


class ControlsCfg(_Strict):
    c0_vix_quantile: float
    c0_vix_window: tuple[date, date]
    c0_gross: float
    c0_veto_items: list[str]
    c0_trim_items: list[str]
    placebo_draws: int
    placebo_seed: int
    bootstrap_reps: int
    bootstrap_block: int
    bootstrap_seed: int


class ModelCfg(_Strict):
    label: str
    base_url: str
    model: str
    revision: str
    seed: int
    max_output_tokens: int
    timeout_s: float
    api_key_env: str | None
    route_provider: str | None
    route_quantization: str | None
    require_parameters: bool
    primary: Literal["openrouter", "hpc"]
    clean_periods: list[str]


class OverlayCfg(_Strict):
    out_dir: Path
    prereg: Path
    base_config: Path
    filings: Path
    news: Path
    macro: Path
    prompts: dict[Kind, Path]
    periods: dict[str, tuple[date, date]]
    scored_periods: list[str]
    inputs: InputsCfg
    actions: ActionsCfg
    controls: ControlsCfg
    models: dict[str, ModelCfg]


def load_overlay_cfg(path: Path) -> OverlayCfg:
    return OverlayCfg.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Ctx:
    root: Path
    cfg: OverlayCfg

    def p(self, rel: Path | str) -> Path:
        return (self.root / rel).resolve()

    @property
    def out(self) -> Path:
        return self.p(self.cfg.out_dir)

    def base(self) -> en.Ctx:
        return en.Ctx(root=self.root, cfg=en.load_enhanced_cfg(self.p(self.cfg.base_config)))


# --- time -------------------------------------------------------------------------------------


def day_array(dates: np.ndarray) -> np.ndarray:
    return dates.astype("datetime64[D]")


def close_dt(d: np.datetime64) -> datetime:
    return datetime.combine(d.astype(date), CLOSE)


def decision_index(days: np.ndarray, ts: datetime) -> int | None:
    """First trading day whose 16:00 ET close comes after `ts` (naive ET): the close at which
    an item stamped `ts` can first be acted on."""
    d = np.datetime64(ts.date())
    i = int(np.searchsorted(days, d))
    if i < len(days) and days[i] == d and ts.time() < CLOSE:
        return i
    j = int(np.searchsorted(days, d, side="right"))
    return j if j < len(days) else None


def pre_release_index(days: np.ndarray, ts: datetime) -> int | None:
    """The last close before a release stamped `ts`: the same day's close for a release after
    16:00, else the previous trading day's close."""
    d = np.datetime64(ts.date())
    i = int(np.searchsorted(days, d))
    if i < len(days) and days[i] == d and ts.time() >= CLOSE:
        return i
    return i - 1 if i - 1 >= 0 else None


def week_ends(days: np.ndarray, s: int, e: int) -> list[int]:
    out = []
    for t in range(s, e + 1):
        nxt = days[t + 1] if t + 1 < len(days) else None
        cur = days[t].astype(date).isocalendar()[:2]
        if nxt is None or nxt.astype(date).isocalendar()[:2] != cur:
            out.append(t)
    return out


def to_utc_naive(ts_et: datetime) -> datetime:
    return ts_et.replace(tzinfo=ET).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


# --- sources ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sources:
    filings: pl.DataFrame  # symbol, accession, items, acceptance_et, kind, status, text
    news: pl.DataFrame  # symbol, created_at_et, headline
    regime: pl.DataFrame
    vix: pl.DataFrame
    fed: pl.DataFrame


def _no_sealed(df: pl.DataFrame, col: str) -> pl.DataFrame:
    return df.filter(pl.col(col).dt.year() != SEALED_YEAR)


def load_sources(ctx: Ctx, names: list[str]) -> Sources:
    c = ctx.cfg
    filings = _no_sealed(pl.read_parquet(ctx.p(c.filings)), "acceptance_et").filter(
        pl.col("symbol").is_in(names)
    )
    files = sorted(
        f for f in ctx.p(c.news).glob("*.parquet")
        if f.stem[:4] in ("2022", "2023", "2024", "2026")
    )
    news = (
        pl.concat([pl.read_parquet(f, columns=["created_at_et", "headline", "symbols",
                                                "n_symbols"]) for f in files])
        .filter(pl.col("n_symbols") <= c.inputs.news_max_symbols)
        .explode("symbols")
        .rename({"symbols": "symbol"})
        .filter(pl.col("symbol").is_in(names))
        .select("symbol", "created_at_et", "headline")
    )
    news = _no_sealed(news, "created_at_et").sort("created_at_et", descending=True)
    m = ctx.p(c.macro)
    regime = _no_sealed(pl.read_parquet(m / "regime_weekly.parquet"), "date").sort("date")
    vix = _no_sealed(pl.read_parquet(m / "vix_daily.parquet"), "date").sort("date")
    fed = _no_sealed(pl.read_parquet(m / "fed_docs.parquet"), "release_ts_utc").sort(
        "release_ts_utc", descending=True
    )
    return Sources(filings, news, regime, vix, fed)


# --- input fields -----------------------------------------------------------------------------


_JUNK = re.compile(r"\S{61,}")


def clean(text: str | None, chars: int) -> str:
    """Drop unbroken strings over 60 characters (inline-XBRL tags, URLs, encoded blobs), squeeze
    blank lines, then cut to `chars`."""
    s = _JUNK.sub("", text or "")
    s = re.sub(r"\n\s*\n(\s*\n)+", "\n\n", s).strip()
    return s[:chars]


def _pct(x: float | None) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:+.1%}"


def stock_stats(data: en.Data, j: int, t: int) -> tuple[float | None, float | None]:
    r = data.ret[max(0, t - 19) : t + 1, j]
    r = r[~np.isnan(r)]
    if len(r) < 15:
        return None, None
    return float(np.prod(1 + r) - 1), float(r.std(ddof=1) * math.sqrt(252))


def news_block(src: Sources, symbol: str, start: datetime, end: datetime, n: int) -> str:
    rows = src.news.filter(
        (pl.col("symbol") == symbol)
        & (pl.col("created_at_et") >= start)
        & (pl.col("created_at_et") < end)
    ).head(n)
    if rows.is_empty():
        return "(none)"
    return "\n".join(f"- {r['created_at_et']:%Y-%m-%d %H:%M} | {r['headline']}"
                     for r in rows.iter_rows(named=True))


def prior_release(src: Sources, symbol: str, before: datetime, max_days: int, chars: int,
                  exclude: str | None = None) -> tuple[str, str]:
    rows = src.filings.filter(
        (pl.col("symbol") == symbol) & (pl.col("kind") == "earnings") & (pl.col("status") == "ok")
        & (pl.col("acceptance_et") < before)
        & (pl.col("acceptance_et") >= before - timedelta(days=max_days))
    )
    if exclude is not None:
        rows = rows.filter(pl.col("accession") != exclude)
    if rows.is_empty():
        return "none available", "(no earlier release within the window)"
    r = rows.sort("acceptance_et").row(-1, named=True)
    return f"{r['acceptance_et']:%Y-%m-%d %H:%M}", clean(r["text"], chars)


def fed_block(src: Sources, cut_et: datetime, ic: InputsCfg) -> str:
    cut = to_utc_naive(cut_et)
    docs = src.fed.filter(pl.col("release_ts_utc") < cut)
    parts = []
    for kind in ("statement", "minutes"):
        d = docs.filter(
            (pl.col("doc_type") == kind)
            & (pl.col("release_ts_utc") >= cut - timedelta(days=ic.fed_doc_max_days))
        ).head(1)
        for r in d.iter_rows(named=True):
            parts.append(f"[FOMC {kind}, released {r['release_ts_utc']:%Y-%m-%d} UTC]\n"
                         f"{(r['text'] or '')[: ic.fed_doc_chars]}")
    sp = docs.filter(
        (pl.col("doc_type") == "speech")
        & (pl.col("release_ts_utc") >= cut - timedelta(days=ic.fed_speech_days))
    ).head(ic.fed_speech_max)
    for r in sp.iter_rows(named=True):
        parts.append(f"[Speech by {r['speaker']}, {r['release_ts_utc']:%Y-%m-%d}: {r['title']}]\n"
                     f"{(r['text'] or '')[: ic.fed_speech_chars]}")
    return "\n\n".join(parts) if parts else "(no Federal Reserve documents in the window)"


def regime_text(src: Sources, d: date) -> str:
    rows = src.regime.filter(pl.col("date") <= d)
    if rows.is_empty() or rows.row(-1, named=True)["label"] is None:
        return "unavailable"
    r = rows.row(-1, named=True)
    return (f"quadrant {r['label']}; growth score {r['growth']:+.2f}, inflation score "
            f"{r['inflation']:+.2f}; core PCE 6-month annualized {r['core_pce_6m']:.1f}%, "
            f"5-year breakeven {r['breakeven']:.2f}%")


def vix_at(src: Sources, d: date) -> float | None:
    rows = src.vix.filter((pl.col("date") <= d) & (pl.col("date") > d - timedelta(days=7)))
    return None if rows.is_empty() else float(rows["vix"][-1])


# --- decisions --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Templates:
    parts: dict[str, tuple[str, str]]

    @classmethod
    def load(cls, ctx: Ctx) -> Templates:
        out = {}
        for k, p in ctx.cfg.prompts.items():
            sys_, user = ctx.p(p).read_text(encoding="utf-8").split(USER_MARK)
            out[k] = (sys_.strip(), user.strip())
        return cls(out)

    def render(self, kind: str, fields: dict[str, str]) -> list[dict[str, str]]:
        sys_, user = self.parts[kind]
        want = set(_FIELD.findall(user))
        if want != set(fields):
            raise ValueError(f"{kind}: fields differ from the template: {want ^ set(fields)}")
        user = _FIELD.sub(lambda m: fields[m.group(1)], user)  # one pass: text is never re-read
        return [{"role": "system", "content": sys_}, {"role": "user", "content": user}]


def prompt_hash(messages: list[dict[str, str]]) -> str:
    blob = json.dumps(messages, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def reference_path(data: en.Data, tg: dict[str, Any], s: int, e: int, tol) -> np.ndarray:  # noqa: ANN001
    """V1's fully invested daily returns from s to e (for the drawdown shown in weekly prompts)."""
    return en.simulate(data, tg["V1"], s, e, 0.0, tol).ret


def build_inputs(ctx: Ctx, period: str, data: en.Data, tg: dict[str, Any], tol) -> list[dict]:  # noqa: ANN001
    c, ic = ctx.cfg, ctx.cfg.inputs
    days = day_array(data.dates)
    s, e = en.bounds(data, c.periods[period])
    src = load_sources(ctx, data.names)
    tpl = Templates.load(ctx)
    idx = {n: j for j, n in enumerate(data.names)}
    out: list[dict] = []

    def add(kind: str, t: int, symbol: str | None, fields: dict[str, str], ref: str) -> None:
        msgs = tpl.render(kind, {"date": str(days[t]), **fields})
        out.append({"id": f"{period}:{kind}:{symbol or 'BOOK'}:{days[t]}:{ref}", "period": period,
                    "kind": kind, "symbol": symbol, "t": t, "date": str(days[t]),
                    "messages": msgs, "prompt_hash": prompt_hash(msgs)})

    def single_fields(symbol: str, t: int, news_days: int) -> dict[str, str]:
        j = idx[symbol]
        r20, v20 = stock_stats(data, j, t)
        start = close_dt(days[max(0, t - news_days)])
        return {"symbol": symbol, "sector": data.sector[j], "ret20": _pct(r20),
                "vol20": "n/a" if v20 is None else f"{v20:.0%}", "news_days": str(news_days),
                "news": news_block(src, symbol, start, close_dt(days[t]), ic.news_max_items)}

    f = src.filings.filter(pl.col("status") == "ok")
    for r in f.filter(pl.col("kind") == "trigger").iter_rows(named=True):
        t = decision_index(days, r["acceptance_et"])
        if t is None or not s <= t <= e:
            continue
        pdate, ptext = prior_release(src, r["symbol"], close_dt(days[t]),
                                     ic.prior_release_max_days, ic.release_chars)
        add("filing", t, r["symbol"], {
            **single_fields(r["symbol"], t, ic.news_days_trigger),
            "filed": f"{r['acceptance_et']:%Y-%m-%d %H:%M} ET", "items": r["items"],
            "filing_text": clean(r["text"], ic.filing_chars),
            "prior_release_date": pdate, "prior_release": ptext}, r["accession"])
    for r in f.filter(pl.col("kind") == "earnings").iter_rows(named=True):
        sym, ts = r["symbol"], r["acceptance_et"]
        tp = pre_release_index(days, ts)
        if tp is not None and s <= tp <= e:
            pdate, ptext = prior_release(src, sym, close_dt(days[tp]),
                                         ic.prior_release_max_days, ic.release_chars)
            when = "after today's close" if tp < len(days) and days[tp] == np.datetime64(
                ts.date()) else "before the next close"
            add("pre_earnings", tp, sym, {
                **single_fields(sym, tp, ic.news_days_earnings), "release_when": when,
                "prior_release_date": pdate, "prior_release": ptext}, r["accession"])
        t = decision_index(days, ts)
        if t is not None and s <= t <= e:
            pdate, ptext = prior_release(src, sym, ts, ic.prior_release_max_days,
                                         ic.release_chars, exclude=r["accession"])
            add("post_earnings", t, sym, {
                **single_fields(sym, t, ic.news_days_earnings),
                "filed": f"{ts:%Y-%m-%d %H:%M} ET",
                "release_text": clean(r["text"], ic.release_chars),
                "prior_release_date": pdate, "prior_release": ptext}, r["accession"])
    # weekly: V1's fully invested path from a year before the period (2025 is absent from data)
    s_ref = max(1, s - 252)
    ref = reference_path(data, tg, s_ref, e, tol)
    g = np.cumprod(1 + ref)
    for t in week_ends(days, s, e):
        k = t - s_ref
        lo = max(0, k - 251)
        dd = float(g[k] / g[lo : k + 1].max() - 1)
        r20 = float(g[k] / g[max(0, k - 20)] - 1) if k >= 20 else None
        d = days[t].astype(date)
        v, v4 = vix_at(src, d), vix_at(src, d - timedelta(days=28))
        add("weekly", t, None, {
            "drawdown": _pct(dd), "ret20": _pct(r20),
            "vix": "n/a" if v is None else f"{v:.1f}",
            "vix_4w": "n/a" if v4 is None else f"{v4:.1f}",
            "regime": regime_text(src, d),
            "fed_docs": fed_block(src, close_dt(days[t]), ic)}, "w")
    out.sort(key=lambda x: (x["t"], x["kind"], x["symbol"] or ""))
    seen = set()
    for x in out:
        if x["id"] in seen:
            raise ValueError(f"duplicate decision id {x['id']}")
        seen.add(x["id"])
    return out


def inputs_path(ctx: Ctx, period: str) -> Path:
    return ctx.out / "inputs" / f"inputs_{period}.jsonl"


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# --- answers ----------------------------------------------------------------------------------

_FENCE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL)


def parse_answer(kind: str, text: str, levels: list[float]) -> dict | None:
    """The answer must be one JSON object (a single ``` fence around it is allowed). Anything
    else, or a value outside the allowed set, is no action (counted, never repaired)."""
    s = text.strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1).strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or not isinstance(obj.get("reason"), str):
        return None
    ev = obj.get("evidence")
    if not isinstance(ev, list) or not all(isinstance(x, str) for x in ev):
        return None
    if kind == "weekly":
        g, rb = obj.get("gross"), obj.get("rebalance")
        if isinstance(g, bool) or not isinstance(g, (int, float)) or not isinstance(rb, bool):
            return None
        if not any(abs(float(g) - lv) < 1e-9 for lv in levels):
            return None
        return {"gross": float(g), "rebalance": rb, "evidence": ev, "reason": obj["reason"]}
    a = obj.get("action")
    if a not in SINGLE_ACTIONS:
        return None
    return {"action": a, "evidence": ev, "reason": obj["reason"]}


# --- calls ------------------------------------------------------------------------------------


def decisions_path(ctx: Ctx, model: str, period: str, tag: str) -> Path:
    return ctx.out / "decisions" / f"{model}_{period}_{tag}.jsonl"


def call_all(rows: list[dict], complete: Callable[[list[dict]], Any], levels: list[float],
             workers: int, pin: str) -> list[dict]:
    def one(r: dict) -> dict:
        try:
            comp = complete(r["messages"])
        except Exception as exc:  # noqa: BLE001  transport failure: recorded, no action
            return {"id": r["id"], "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                    "parsed": None, "pin": pin, "prompt_hash": r["prompt_hash"]}
        return {"id": r["id"], "kind": r["kind"], "symbol": r["symbol"], "t": r["t"],
                "date": r["date"], "prompt_hash": r["prompt_hash"], "pin": pin,
                "raw": comp.text, "finish_reason": comp.finish_reason,
                "input_tokens": comp.input_tokens, "output_tokens": comp.output_tokens,
                "parsed": parse_answer(r["kind"], comp.text, levels)}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, rows))


# --- simulation -------------------------------------------------------------------------------


@dataclass(frozen=True)
class State:
    mult: np.ndarray  # (e+1) x N multipliers on V1's target
    gross: np.ndarray  # (e+1)
    force: np.ndarray  # (e+1) bool: trade at the next close


def state_from(actions: list[dict], n: int, s: int, e: int, ac: ActionsCfg) -> State:
    """actions: {"t", "j" (name index or None), "mult" or "gross", "rebalance"}. A single-name
    cut holds for cut_days trading days or until the name's next decision; same-day decisions
    for one name take the deepest cut. A gross level holds until the next weekly decision."""
    mult = np.ones((e + 1, n))
    gross = np.ones(e + 1)
    force = np.zeros(e + 1, dtype=bool)
    singles: dict[int, dict[int, float]] = {}
    for a in actions:
        if a.get("j") is not None:
            d = singles.setdefault(a["j"], {})
            d[a["t"]] = min(d.get(a["t"], 1.0), a["mult"])
    for j, by_t in singles.items():
        ts = sorted(by_t)
        for i, t in enumerate(ts):
            nxt = ts[i + 1] if i + 1 < len(ts) else e + 1
            end = min(t + ac.cut_days, nxt, e + 1)
            mult[t:end, j] = by_t[t]
    weekly = sorted((a for a in actions if a.get("j") is None), key=lambda a: a["t"])
    for i, a in enumerate(weekly):
        nxt = weekly[i + 1]["t"] if i + 1 < len(weekly) else e + 1
        gross[a["t"] : nxt] = a["gross"]
        if a.get("rebalance"):
            force[a["t"]] = True
    changed = np.zeros(e + 1, dtype=bool)
    changed[s:] = (np.abs(np.diff(mult[s - 1 :], axis=0)).sum(axis=1) > 0) | (
        np.diff(gross[s - 1 :]) != 0)
    return State(mult, gross, force | changed)


def simulate_overlay(data: en.Data, v1: np.ndarray, tol: np.ndarray, st: State, s: int, e: int,
                     cost: float) -> en.Sim:
    """V1's drift rule on the overlay target V1 x mult x gross (cash leg counted); any change
    of overlay state or a rebalance call trades at the next close. With no actions this equals
    en.simulate for V1."""
    def target(t: int) -> np.ndarray:
        return v1[t] * st.mult[t] * st.gross[t]

    w = target(s - 1)
    rets, turn, ws, reb = [], [], [], 0
    pending = None
    for t in range(s, e + 1):
        rt = np.nan_to_num(data.ret[t], nan=0.0)
        r = float(w @ rt + (1 - w.sum()) * data.cash[t])
        w = w * (1 + rt) / (1 + r)
        traded = float(np.abs(w).sum()) if t == s else 0.0
        if t == s:
            r -= cost * traded
        if pending is not None:
            traded = float(np.abs(pending - w).sum())
            r -= cost * traded
            w, pending = pending, None
            reb += 1
        tgt = target(t)
        dist = (np.abs(w - tgt).sum() + abs(tgt.sum() - w.sum())) / 2
        if st.force[t] or dist > tol[t]:
            pending = tgt
        rets.append(r)
        turn.append(traded)
        ws.append(w.copy())
    return en.Sim(np.array(rets), np.array(turn), np.array(ws), reb)


def v1_arrays(ctx: Ctx, data: en.Data, tg: dict[str, Any], s: int, e: int
              ) -> tuple[np.ndarray, np.ndarray]:
    """V1 targets and the frozen drift band (10% of the target's active share) for t <= e."""
    c = ctx.base().cfg
    v1 = np.zeros((e + 1, len(data.names)))
    tol = np.zeros(e + 1)
    for t in range(s - 1, e + 1):
        v1[t] = tg["V1"](t)
        tol[t] = c.tolerance_active * float(np.abs(v1[t] - tg["A2"](t)).sum() / 2)
    return v1, tol


def llm_actions(decisions: list[dict], names: list[str], ac: ActionsCfg) -> list[dict]:
    idx = {n: j for j, n in enumerate(names)}
    m = {"hold": 1.0, "trim": ac.trim_multiple, "veto": 0.0}
    out = []
    for d in decisions:
        p = d.get("parsed")
        if p is None:
            continue
        if d["kind"] == "weekly":
            out.append({"t": d["t"], "j": None, "gross": p["gross"], "rebalance": p["rebalance"]})
        else:
            out.append({"t": d["t"], "j": idx[d["symbol"]], "mult": m[p["action"]]})
    return out


def c0_actions(ctx: Ctx, inputs: list[dict], src: Sources, names: list[str]) -> list[dict]:
    """Rules only: veto on 4.02/4.01, trim on 2.06/2.05 filings; gross c0_gross when VIX is above
    its calibration quantile (or the regime is Stagflation), else 1.0. Same dates as the LLM."""
    cc, ac = ctx.cfg.controls, ctx.cfg.actions
    lo, hi = cc.c0_vix_window
    thr = float(src.vix.filter(pl.col("date").is_between(lo, hi))["vix"]
                .quantile(cc.c0_vix_quantile))
    idx = {n: j for j, n in enumerate(names)}
    items = dict(src.filings.filter(pl.col("kind") == "trigger")
                 .select("accession", "items").iter_rows())
    out = []
    for x in inputs:
        if x["kind"] == "filing":
            its = items[x["id"].rsplit(":", 1)[1]].split(",")
            if any(i in cc.c0_veto_items for i in its):
                out.append({"t": x["t"], "j": idx[x["symbol"]], "mult": 0.0})
            elif any(i in cc.c0_trim_items for i in its):
                out.append({"t": x["t"], "j": idx[x["symbol"]], "mult": ac.trim_multiple})
        elif x["kind"] == "weekly":
            d = date.fromisoformat(x["date"])
            v = vix_at(src, d)
            reg = src.regime.filter(pl.col("date") <= d)
            stag = (not reg.is_empty()) and reg["label"][-1] == "Stagflation"
            cut = (v is not None and v > thr) or stag
            out.append({"t": x["t"], "j": None, "gross": cc.c0_gross if cut else 1.0,
                        "rebalance": False})
    return out


def placebo_actions(actions: list[dict], n: int, s: int, e: int, weekly_ts: list[int],
                    rng: np.random.Generator) -> list[dict]:
    """The same cuts at random names and dates; the weekly gross levels shuffled across weeks."""
    out = []
    for a in actions:
        if a.get("j") is not None and a["mult"] < 1.0:
            out.append({"t": int(rng.integers(s, e + 1)), "j": int(rng.integers(n)),
                        "mult": a["mult"]})
    wk = [a for a in actions if a.get("j") is None]
    perm = rng.permutation(len(wk))
    for t, k in zip(weekly_ts, perm, strict=False):
        out.append({"t": t, "j": None, "gross": wk[k]["gross"], "rebalance": wk[k]["rebalance"]})
    return out


# --- metrics ----------------------------------------------------------------------------------


def sharpe_diff_p(rc: np.ndarray, rb: np.ndarray, cash: np.ndarray, reps: int, block: int,
                  seed: int) -> float:
    """Moving-block bootstrap: share of resamples where C's Sharpe <= the base's."""
    rng = np.random.default_rng(seed)
    n = len(rc)
    starts_n = n - block + 1
    ec, eb = rc - cash, rb - cash
    worse = 0
    for _ in range(reps):
        st = rng.integers(0, starts_n, size=math.ceil(n / block))
        ix = (st[:, None] + np.arange(block)[None, :]).ravel()[:n]
        a, b = ec[ix], eb[ix]
        if a.mean() / a.std(ddof=1) <= b.mean() / b.std(ddof=1):
            worse += 1
    return worse / reps


# --- freeze -----------------------------------------------------------------------------------


class FrozenError(RuntimeError):
    pass


def freeze_hashes(ctx: Ctx) -> dict[str, str]:
    c = ctx.cfg
    base = ctx.base()
    ptext = base.p(base.cfg.prereg).read_text(encoding="utf-8")
    h = {
        "overlay prereg": _sha(ctx.p(c.prereg).read_bytes()),
        "portfolio prereg ## 0. + ## 11.": _sha(
            prereg_sections(ptext, ("## 0.", "## 11.")).encode()),
        "config overlay": _sha(c.model_dump_json().encode()),
    }
    for k, p in c.prompts.items():
        h[f"prompt {k}"] = _sha(ctx.p(p).read_bytes())
    for f in FROZEN_CODE:
        h[f] = _sha(ctx.p(f).read_bytes())
    for per in c.scored_periods:
        h[f"inputs {per}"] = _sha(inputs_path(ctx, per).read_bytes())
    return h


def frozen_path(ctx: Ctx) -> Path:
    return ctx.out.parent / "frozen_C.json"


def freeze(ctx: Ctx) -> Path:
    path = frozen_path(ctx)
    if path.exists():
        raise FrozenError("C is already frozen; a change needs a new pre-registration")
    for m in ctx.cfg.models.values():
        if m.route_provider is None:
            raise FrozenError(f"{m.label}: pin route_provider and route_quantization first")
    en.check_frozen(ctx.base())
    path.write_text(json.dumps({"book": "C", "frozen_at": datetime.now().isoformat(
        timespec="seconds"), "hashes": freeze_hashes(ctx)}, indent=1), encoding="utf-8")
    return path


def check_frozen(ctx: Ctx) -> None:
    path = frozen_path(ctx)
    if not path.exists():
        raise FrozenError("C is not frozen: run `freeze` first")
    en.check_frozen(ctx.base())
    want = json.loads(path.read_text(encoding="utf-8"))["hashes"]
    now = freeze_hashes(ctx)
    changed = sorted(k for k in want if want[k] != now.get(k))
    if changed:
        raise FrozenError(f"C: frozen inputs changed since the freeze: {changed}")


# --- scoring ----------------------------------------------------------------------------------


def _summ(sim: en.Sim, cash: np.ndarray) -> dict[str, Any]:
    p = en.perf(sim.ret, cash)
    return {**p, "turnover_per_year": float(sim.turnover[1:].sum() / (len(sim.ret) / 252)),
            "avg_gross": float(sim.weights.sum(axis=1).mean())}


def score(ctx: Ctx, period: str, model: str, tag: str, data: en.Data, tg: dict[str, Any]
          ) -> dict[str, Any]:
    check_frozen(ctx)
    c, base = ctx.cfg, ctx.base().cfg
    s, e = en.bounds(data, c.periods[period])
    v1, tol = v1_arrays(ctx, data, tg, s, e)
    cash = data.cash[s : e + 1]
    n = len(data.names)
    inputs = read_jsonl(inputs_path(ctx, period))
    dec = read_jsonl(decisions_path(ctx, model, period, tag))
    if {d["id"] for d in dec} != {x["id"] for x in inputs}:
        raise ValueError("decisions do not cover exactly the frozen inputs")
    hashes = {x["id"]: x["prompt_hash"] for x in inputs}
    if any(d["prompt_hash"] != hashes[d["id"]] for d in dec):
        raise ValueError("a decision was made on a prompt that differs from the frozen input")
    src = load_sources(ctx, data.names)
    acts = {"llm": llm_actions(dec, data.names, c.actions),
            "c0": c0_actions(ctx, inputs, src, data.names), "none": []}
    out: dict[str, Any] = {"run": f"C_{model}_{period}_{tag}", "period": period, "model": model,
                           "model_label": c.models[model].label,
                           "clean_period": period in c.models[model].clean_periods,
                           "window": [str(data.dates[s])[:10], str(data.dates[e])[:10]]}
    sims = {}
    for k, a in acts.items():
        st = state_from(a, n, s, e, c.actions)
        sims[k] = (simulate_overlay(data, v1, tol, st, s, e, base.cost_bp / 1e4),
                   simulate_overlay(data, v1, tol, st, s, e, base.stress_cost_bp / 1e4))
    label = {"none": "V1", "llm": "C", "c0": "C0"}
    out["series"] = {label[k]: {**_summ(b, cash), "stress": _summ(st_, cash)}
                     for k, (b, st_) in sims.items()}
    b, cc_ = out["series"]["V1"], out["series"]["C"]

    def passes(x: dict, y: dict) -> bool:
        return bool(x["sharpe"] >= y["sharpe"] and x["max_dd"] > y["max_dd"])

    out["pass_base_cost"] = passes(cc_, b)
    out["pass_stress"] = passes(cc_["stress"], b["stress"])
    out["pass"] = out["pass_base_cost"] and out["pass_stress"]
    out["return_given_up"] = b["ann_return"] - cc_["ann_return"]
    out["beats_c0"] = passes(cc_, out["series"]["C0"])
    out["sharpe_diff_p"] = sharpe_diff_p(sims["llm"][0].ret, sims["none"][0].ret, cash,
                                         c.controls.bootstrap_reps, c.controls.bootstrap_block,
                                         c.controls.bootstrap_seed)
    rng = np.random.default_rng(c.controls.placebo_seed)
    wts = sorted(x["t"] for x in inputs if x["kind"] == "weekly")
    pl_sh, pl_dd = [], []
    for _ in range(c.controls.placebo_draws):
        st = state_from(placebo_actions(acts["llm"], n, s, e, wts, rng), n, s, e, c.actions)
        p = en.perf(simulate_overlay(data, v1, tol, st, s, e, base.cost_bp / 1e4).ret, cash)
        pl_sh.append(p["sharpe"])
        pl_dd.append(p["max_dd"])
    out["placebo"] = {"draws": len(pl_sh),
                      "sharpe_pctile": float(np.mean(np.array(pl_sh) < cc_["sharpe"])),
                      "max_dd_pctile": float(np.mean(np.array(pl_dd) < cc_["max_dd"])),
                      "sharpe_median": float(np.median(pl_sh)),
                      "max_dd_median": float(np.median(pl_dd))}
    counts: dict[str, int] = {}
    for d in dec:
        p = d.get("parsed")
        key = (f"{d['kind']}:error" if d.get("error") else f"{d['kind']}:invalid" if p is None
               else f"weekly:{p['gross']}" if d["kind"] == "weekly"
               else f"{d['kind']}:{p['action']}")
        counts[key] = counts.get(key, 0) + 1
        if p is not None and d["kind"] == "weekly" and p["rebalance"]:
            counts["weekly:rebalance"] = counts.get("weekly:rebalance", 0) + 1
    out["decisions"] = dict(sorted(counts.items()))
    out["tokens"] = {"input": sum(d.get("input_tokens", 0) for d in dec),
                     "output": sum(d.get("output_tokens", 0) for d in dec)}
    for sub in ("runs", "books"):
        (ctx.out / sub).mkdir(parents=True, exist_ok=True)
    (ctx.out / "runs" / f"{out['run']}.json").write_text(json.dumps(out, indent=1, default=str),
                                                         encoding="utf-8")
    frames = [pl.DataFrame({"date": data.dates[s : e + 1], "series": nm, "ret": sims[k][0].ret})
              for k, nm in (("none", "Enhanced V1"), ("llm", f"V1 + {c.models[model].label}"),
                            ("c0", "V1 + rules only"))]
    pl.concat(frames).with_columns(pl.col("date").cast(pl.Date)).write_parquet(
        ctx.out / "books" / f"{out['run']}.parquet")
    return out
