"""Establish the currency and scale a statement is presented in.

The cost of getting this wrong is already measured in this repository.
Mubasher publishes the same COMI figure under one period label at exactly
1,000× the value it shows under another, states no unit anywhere,
and the correct multiplier differs per company *and* per period — see
``docs/MUBASHER_PROVIDER.md``. A pipeline that assumes a scale is a pipeline
that reports a bank's balance sheet out by three orders of magnitude and
raises nothing.

So: a scale is either **found in the text** or it is ``None``. There is no
default, and ``UnitResult`` with ``scale=None`` is a first-class answer that
downstream code must handle rather than coerce to 1.

Conflicting declarations on one page are not resolved by precedence. They are
returned as a conflict, because a page that says both "EGP thousand" and "EGP
million" is a page nobody should silently pick a winner from.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

__all__ = ["UnitResult", "parse_unit", "SCALE_WORDS", "CURRENCIES"]


#: Multiplier by scale word. Only the forms actually seen in Egyptian
#: filings and vendor pages. Nothing is invented.
SCALE_WORDS: dict[str, int] = {
    # English
    "thousand": 1_000,
    "thousands": 1_000,
    "000s": 1_000,
    "million": 1_000_000,
    "millions": 1_000_000,
    "mn": 1_000_000,
    "bn": 1_000_000_000,
    "billion": 1_000_000_000,
    "billions": 1_000_000_000,
    # Arabic
    "ألف": 1_000,
    "الف": 1_000,
    "بالألف": 1_000,
    "بالالف": 1_000,
    "آلاف": 1_000,
    "الآلاف": 1_000,
    "مليون": 1_000_000,
    "بالمليون": 1_000_000,
    "ملايين": 1_000_000,
    "المليون": 1_000_000,
    "مليار": 1_000_000_000,
    "بالمليار": 1_000_000_000,
}

#: Currency tokens and the ISO code they denote.
CURRENCIES: dict[str, str] = {
    "egp": "EGP",
    "l.e": "EGP",
    "le": "EGP",
    "e£": "EGP",
    "جنيه": "EGP",
    "جنيها": "EGP",
    "ج.م": "EGP",
    "جم": "EGP",
    "usd": "USD",
    "us$": "USD",
    "دولار": "USD",
    "eur": "EUR",
    "يورو": "EUR",
}

#: Arabic for "Egyptian", to recognise "جنيه مصري" without a separate entry.
_EGYPTIAN = ("مصري", "مصرى", "مصريه", "مصرية")


@dataclass(frozen=True)
class UnitResult:
    """What a unit declaration established, and how sure that is."""

    raw: str
    currency: str | None
    scale: int | None
    """Multiplier to reach whole currency units. ``None`` means **not
    established** — it does not mean 1."""

    confidence: float
    reasons: tuple[str, ...] = ()
    conflicting: bool = False
    candidates: tuple[int, ...] = ()
    """Every distinct scale found, when more than one was."""

    @property
    def established(self) -> bool:
        return self.currency is not None and self.scale is not None and not self.conflicting

    def apply(self, value: float) -> float | None:
        """``value`` in whole currency units, or ``None`` if the scale is unknown.

        Deliberately returns ``None`` rather than the unscaled value: a caller
        that cannot tell the difference between "already absolute" and "scale
        unknown" is the caller this module exists to stop.
        """
        if self.scale is None or self.conflicting:
            return None
        return value * self.scale

    def summary(self) -> dict[str, object]:
        return {
            "raw": self.raw,
            "currency": self.currency,
            "scale": self.scale,
            "confidence": self.confidence,
            "conflicting": self.conflicting,
            "candidates": list(self.candidates),
            "reasons": list(self.reasons),
        }


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    # Arabic diacritics carry no lexical meaning here and defeat matching.
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text


def _find_currency(lowered: str, original: str) -> tuple[str | None, list[str]]:
    reasons: list[str] = []
    found: set[str] = set()
    for token, code in CURRENCIES.items():
        if token.isascii():
            if re.search(rf"(?<![a-z]){re.escape(token)}(?![a-z])", lowered):
                found.add(code)
        elif token in original:
            found.add(code)
    if "EGP" not in found and any(word in original for word in _EGYPTIAN):
        if "جنيه" in original:
            found.add("EGP")
    if not found:
        return None, ["no currency token found"]
    if len(found) > 1:
        reasons.append(f"more than one currency named: {', '.join(sorted(found))}")
        return None, reasons
    return found.pop(), reasons


def _find_scales(lowered: str, original: str) -> list[int]:
    found: list[int] = []
    for word, multiplier in SCALE_WORDS.items():
        if word.isascii():
            if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z])", lowered):
                found.append(multiplier)
        elif word in original:
            found.append(multiplier)
    return found


def parse_unit(raw: str) -> UnitResult:
    """Read a unit declaration such as ``EGP million`` or ``بالألف جنيه مصري``.

    A missing scale is reported as ``None`` with a reason, never defaulted.
    Two different scales in one string are a conflict, not a contest.
    """
    if not raw or not raw.strip():
        return UnitResult(raw=raw or "", currency=None, scale=None, confidence=0.0,
                          reasons=("empty declaration",))

    original = _clean(raw)
    lowered = original.lower()

    currency, currency_reasons = _find_currency(lowered, original)
    scales = _find_scales(lowered, original)
    distinct = sorted(set(scales))

    reasons = list(currency_reasons)
    conflicting = len(distinct) > 1
    if conflicting:
        reasons.append(
            "conflicting scale declarations: "
            + ", ".join(f"x{s:,}" for s in distinct)
            + ". Not resolved by precedence -- a page declaring two scales "
              "cannot be read without deciding which table each governs."
        )
        return UnitResult(raw=raw, currency=currency, scale=None, confidence=0.0,
                          reasons=tuple(reasons), conflicting=True,
                          candidates=tuple(distinct))

    scale = distinct[0] if distinct else None
    if scale is None:
        reasons.append(
            "no scale word found. The figures may be absolute or may be in "
            "thousands; the text does not say, so no multiplier is applied."
        )

    confidence = 0.0
    if currency is not None:
        confidence += 0.5
    if scale is not None:
        confidence += 0.5
    return UnitResult(
        raw=raw, currency=currency, scale=scale,
        confidence=round(confidence, 3), reasons=tuple(reasons),
        candidates=tuple(distinct),
    )
