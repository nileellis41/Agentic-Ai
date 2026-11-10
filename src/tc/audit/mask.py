"""Masking: strip identifiers and periods, convert known dollar figures to growth rates."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
    "|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
_ORDINALS = "first|second|third|fourth"
_UNITS = {"thousand": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9}

_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+\b", re.IGNORECASE)
_DATE = re.compile(
    rf"\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+(?:19|20)\d{{2}})?\b"
    rf"|\b\d{{1,2}}\s+(?:{_MONTHS})\.?(?:,?\s+(?:19|20)\d{{2}})?\b"
    rf"|\b(?:{_MONTHS})\.?\s+(?:19|20)\d{{2}}\b"
    r"|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b(?:19|20)\d{2}-\d{2}-\d{2}\b",
    re.IGNORECASE,
)
_PERIOD = re.compile(
    rf"\b(?:{_ORDINALS})[\s-]+(?:fiscal\s+)?quarter\b|\b[1-4]Q(?:\s?['’]?\d{{2,4}})?\b"
    r"|\bQ[1-4](?:\s?['’]?\d{2,4})?\b|\bFY\s?['’]?\d{2,4}\b|\bfiscal\s+(?:year\s+)?(?:19|20)\d{2}\b",
    re.IGNORECASE,
)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_DOLLARS = re.compile(
    r"\$\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(thousand|million|billion|bn|m|b)\b)?", re.IGNORECASE
)
_BARE_AMOUNT = re.compile(
    r"(?<![\d.])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d%])|(?<![\d.,])\d{4,}(?![\d%])"
)


@dataclass(frozen=True)
class Figure:
    """A dollar figure with its prior-quarter value. Only these become growth rates."""

    current: float
    prior: float


@dataclass(frozen=True)
class MaskMeta:
    ticker: str
    names: tuple[str, ...]  # company name and legal variants
    products: tuple[str, ...]
    executives: tuple[str, ...]
    figures: tuple[Figure, ...] = ()


class IdentifierSurvivedError(RuntimeError):
    pass


def _phrase(term: str) -> str:
    return rf"(?<!\w){re.escape(term)}(?!\w)"


def _identifier_patterns(meta: MaskMeta) -> list[re.Pattern[str]]:
    # Tickers match case-sensitively: "IT" and "ALL" are also ordinary words.
    terms = sorted({*meta.names, *meta.products, *meta.executives}, key=len, reverse=True)
    words = [re.compile(_phrase(t), re.IGNORECASE) for t in terms if t.strip()]
    return [*words, re.compile(_phrase(meta.ticker))]


def _dollar_value(number: str, unit: str | None) -> float:
    return float(number.replace(",", "")) * _UNITS.get((unit or "").lower(), 1.0)


def _growth_or_amount(match: re.Match[str], figures: tuple[Figure, ...]) -> str:
    value = _dollar_value(match.group(1), match.group(2))
    for fig in figures:
        if fig.current and abs(value - fig.current) / abs(fig.current) < 0.005 and fig.prior:
            return f"[{(fig.current / fig.prior - 1) * 100:+.1f}% vs. prior quarter]"
    return "[AMOUNT]"


def mask(text: str, meta: MaskMeta) -> str:
    """Return text with no identifier, date, period or dollar level. Raises if one survives."""
    out = _URL.sub("[LINK]", text)
    for pattern in _identifier_patterns(meta):
        out = pattern.sub("[COMPANY]", out)
    out = _DATE.sub("[DATE]", out)
    out = _PERIOD.sub("[PERIOD]", out)
    out = _DOLLARS.sub(lambda m: _growth_or_amount(m, meta.figures), out)
    out = _YEAR.sub("[YEAR]", out)
    out = _BARE_AMOUNT.sub("[AMOUNT]", out)
    assert_masked(out, meta)
    return out


def assert_masked(text: str, meta: MaskMeta) -> None:
    survivors = [p.pattern for p in _identifier_patterns(meta) if p.search(text)]
    for name, pattern in (("date", _DATE), ("period", _PERIOD), ("year", _YEAR)):
        if pattern.search(text):
            survivors.append(name)
    if survivors:
        raise IdentifierSurvivedError(f"survived masking: {survivors}")


def load_mask_meta(path: Path, symbol: str) -> MaskMeta:
    """Per-symbol names, products and executives from a curated file. A missing entry raises."""
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist; masking needs per-symbol identifiers")
    entry = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get(symbol)
    if entry is None:
        raise LookupError(f"no masking identifiers for {symbol} in {path}")
    return MaskMeta(
        ticker=symbol, names=tuple(entry["names"]), products=tuple(entry["products"]),
        executives=tuple(entry["executives"]),
    )
