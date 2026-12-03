"""Read a reporting period, and keep flows and instants apart.

The distinction that matters most here is not the calendar arithmetic, it is
**flow versus instant**. "For the year ended 31 December 2025" describes
twelve months of activity; "As at 31 December 2025" describes a balance on one
day. They share an end date and mean different things, and an engine that
treats a balance-sheet total as a twelve-month flow will compute nonsense
growth rates without raising anything.

The Atlas filing shows why the second distinction — cumulative versus
standalone — is equally real: its income statement carries **four** columns,
six months and three months, for each of two years. A parser that reads "the
period ended 30 June" and stops has a 50% chance of halving or doubling every
figure. Mubasher has the same ambiguity and never resolves it, which is why
``MUBASHER_PROVIDER.md`` records ``period_start`` as permanently null.

So this module reports what the text establishes and marks what it does not.
A label that could be either is ``ambiguous``, not a guess.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum

from filings.numerals import normalise_digits

__all__ = ["PeriodKind", "PeriodResult", "parse_period"]


class PeriodKind(Enum):
    """What span a label describes."""

    ANNUAL = "annual"
    HALF_YEAR = "half_year"
    QUARTER = "quarter"
    NINE_MONTH = "nine_month"
    INSTANT = "instant"
    """A balance at a point in time — "as at", "as of". Not a flow."""

    UNKNOWN = "unknown"


#: Months a period label ends in, for a January fiscal-year start.
_END_MONTH = {
    PeriodKind.QUARTER: {1: 3, 2: 6, 3: 9, 4: 12},
    PeriodKind.HALF_YEAR: {1: 6, 2: 12},
}

_LAST_DAY = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30,
             7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}

#: Wording that makes a label an instant rather than a flow.
_INSTANT_MARKERS = (
    "as at", "as of", "at the end of",
    "كما في", "كما فى", "في نهاية", "فى نهاية", "بتاريخ",
)

#: Wording that makes a label explicitly a flow.
_FLOW_MARKERS = (
    "year ended", "period ended", "months ended", "for the year", "for the period",
    "عن السنة", "عن الفترة", "المنتهية", "المنتهي", "عن الستة", "عن الثلاثة", "عن التسعة",
)

_ARABIC_ORDINAL = {
    "الأول": 1, "الاول": 1, "الثاني": 2, "الثانى": 2,
    "الثالث": 3, "الرابع": 4,
}

_ARABIC_MONTH_COUNT = {
    "الثلاثة": 3, "ثلاثة": 3, "الستة": 6, "ستة": 6,
    "التسعة": 9, "تسعة": 9, "الاثنى عشر": 12, "الإثنى عشر": 12,
}


@dataclass(frozen=True)
class PeriodResult:
    """A period, and what the text did and did not establish."""

    raw: str
    kind: PeriodKind
    year: int | None
    ordinal: int | None
    """Which quarter or half, when the label says. ``None`` otherwise."""

    period_end: date | None
    period_start: date | None
    """``None`` whenever the text does not settle whether an interim label is
    cumulative or standalone."""

    confidence: float
    is_flow: bool | None = None
    """``True`` for a span, ``False`` for an instant, ``None`` when the text
    does not say."""

    ambiguous: bool = False
    reasons: tuple[str, ...] = ()

    @property
    def established(self) -> bool:
        return self.kind is not PeriodKind.UNKNOWN and self.year is not None

    def summary(self) -> dict[str, object]:
        return {
            "raw": self.raw,
            "kind": self.kind.value,
            "year": self.year,
            "ordinal": self.ordinal,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "is_flow": self.is_flow,
            "confidence": self.confidence,
            "ambiguous": self.ambiguous,
            "reasons": list(self.reasons),
        }


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return normalise_digits(text)


def _year(text: str) -> int | None:
    years = re.findall(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)", text)
    if not years:
        return None
    return int(years[-1]) if len(set(years)) == 1 else int(years[0])


_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "أبريل": 4, "مايو": 5, "يونيو": 6,
    "يوليو": 7, "اغسطس": 8, "أغسطس": 8, "سبتمبر": 9, "اكتوبر": 10, "أكتوبر": 10,
    "نوفمبر": 11, "ديسمبر": 12,
}
_MONTH_ALT = "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True))


def _stated_date(text: str) -> date | None:
    """A full calendar date written in the label (digits already normalised):
    ``31/12/2025``, ``2025-12-31`` or ``31 December 2025`` (English or Arabic
    month). Day-first, the Egyptian convention; an impossible date is None."""
    lowered = text.lower()
    candidates: list[tuple[int, int, int]] = []
    m = re.search(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?!\d)", lowered)
    if m:
        candidates.append((int(m.group(3)), int(m.group(2)), int(m.group(1))))
    m = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", lowered)
    if m:
        candidates.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    m = re.search(rf"(\d{{1,2}})\s+({_MONTH_ALT})\s*,?\s+(\d{{4}})", lowered)
    if m:
        candidates.append((int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1))))
    for y, mo, d in candidates:
        try:
            return date(y, mo, d)
        except ValueError:
            continue
    return None


def _flow_or_instant(lowered: str, original: str) -> tuple[bool | None, list[str]]:
    instant = any(m in lowered or m in original for m in _INSTANT_MARKERS)
    flow = any(m in lowered or m in original for m in _FLOW_MARKERS)
    if instant and flow:
        return None, [
            "the label carries both point-in-time and period wording; "
            "flow-versus-instant is not established"
        ]
    if instant:
        return False, []
    if flow:
        return True, []
    return None, []


def parse_period(raw: str, *, fiscal_year_start_month: int = 1) -> PeriodResult:
    """Read a reporting-period label.

    ``fiscal_year_start_month`` defaults to January, which is the Egyptian
    convention. A non-January start suppresses derived dates rather than
    shifting them silently, because the quarter-to-month mapping assumes it.
    """
    if not raw or not raw.strip():
        return PeriodResult(raw=raw or "", kind=PeriodKind.UNKNOWN, year=None,
                            ordinal=None, period_end=None, period_start=None,
                            confidence=0.0, ambiguous=True, reasons=("empty label",))

    original = _clean(raw)
    lowered = original.lower()
    reasons: list[str] = []

    year = _year(original)
    is_flow, flow_reasons = _flow_or_instant(lowered, original)
    reasons.extend(flow_reasons)

    kind = PeriodKind.UNKNOWN
    ordinal: int | None = None

    if re.search(r"\bq\s?([1-4])\b", lowered) or re.search(r"\b([1-4])q\b", lowered):
        match = re.search(r"\bq\s?([1-4])\b", lowered) or re.search(r"\b([1-4])q\b", lowered)
        assert match is not None
        kind, ordinal = PeriodKind.QUARTER, int(match.group(1))
    elif re.search(r"\bh\s?([12])\b", lowered):
        match = re.search(r"\bh\s?([12])\b", lowered)
        assert match is not None
        kind, ordinal = PeriodKind.HALF_YEAR, int(match.group(1))
    elif re.search(r"\b9\s?m\b", lowered) or "التسعة" in original or "تسعة" in original:
        kind = PeriodKind.NINE_MONTH
    elif re.search(r"\b6\s?m\b", lowered) or "الستة" in original or "ستة" in original:
        kind, ordinal = PeriodKind.HALF_YEAR, 1
    elif re.search(r"\b3\s?m\b", lowered) or "الثلاثة" in original or "ثلاثة" in original:
        kind, ordinal = PeriodKind.QUARTER, 1
        reasons.append(
            "a three-month label names a length, not which quarter; the ordinal "
            "is a placeholder and period_start is withheld"
        )
        ordinal = None
    elif (
        # "FY2025" has no word boundary between the y and the 2, so \b alone
        # misses the commonest spelling.
        re.search(r"\bfy(?:\b|(?=\s?\d))", lowered)
        or "annual" in lowered
        or "year ended" in lowered
        or "year end" in lowered
        or "twelve month" in lowered
        or "السنة" in original
        or "سنوي" in lowered
        or "الاثنى عشر" in original
    ):
        kind = PeriodKind.ANNUAL
    elif re.search(r"\bربع\b", original) or "الربع" in original:
        kind = PeriodKind.QUARTER
        for word, number in _ARABIC_ORDINAL.items():
            if word in original:
                ordinal = number
                break
    elif is_flow is False:
        kind = PeriodKind.INSTANT
    elif year is not None and re.fullmatch(r"\s*\d{4}\s*", original):
        kind = PeriodKind.ANNUAL
        reasons.append("a bare year is read as the annual period")

    if kind is PeriodKind.UNKNOWN and is_flow is False:
        kind = PeriodKind.INSTANT

    # -- derived dates ------------------------------------------------------
    period_end: date | None = None
    period_start: date | None = None
    stated = _stated_date(original)

    if year is not None and fiscal_year_start_month != 1:
        reasons.append(
            f"fiscal year starts in month {fiscal_year_start_month}; derived "
            "dates are withheld rather than shifted"
        )
    elif year is not None:
        if kind is PeriodKind.ANNUAL:
            period_end = date(year, 12, 31)
            period_start = date(year, 1, 1)
        elif kind is PeriodKind.NINE_MONTH:
            period_end = date(year, 9, 30)
            period_start = date(year, 1, 1)
        elif kind in (PeriodKind.QUARTER, PeriodKind.HALF_YEAR) and ordinal is not None:
            month = _END_MONTH[kind][ordinal]
            period_end = date(year, month, _LAST_DAY[month])
            if kind is PeriodKind.HALF_YEAR and ordinal == 1:
                period_start = date(year, 1, 1)
            else:
                reasons.append(
                    "the label does not say whether this interim figure is the "
                    "period standing alone or the year to date, so period_start "
                    "is withheld"
                )

    # A date the label states beats one derived from a convention: "year
    # ended 30 June 2025" must not become 31 December.
    if stated is not None and fiscal_year_start_month == 1:
        if period_end is not None and period_end != stated:
            reasons.append(f"stated end {stated.isoformat()} replaces the conventional "
                           f"{period_end.isoformat()}")
            period_start = (date(stated.year - 1, stated.month, stated.day) + timedelta(days=1)
                            if kind is PeriodKind.ANNUAL and not (stated.month == 2 and stated.day == 29)
                            else None)
        period_end = stated
        if year is None:
            year = stated.year
        if kind is PeriodKind.UNKNOWN:
            reasons.append("a bare date: the end is stated, flow versus instant is not"
                           if is_flow is None else
                           "the end is stated; the length of the period is not established")

    confidence = 0.0
    if kind is not PeriodKind.UNKNOWN:
        confidence += 0.4
    if year is not None:
        confidence += 0.3
    if is_flow is not None:
        confidence += 0.2
    if period_end is not None:
        confidence += 0.1

    ambiguous = kind is PeriodKind.UNKNOWN or year is None
    if ambiguous and not reasons:
        reasons.append("neither a period type nor a year could be established")

    return PeriodResult(
        raw=raw, kind=kind, year=year, ordinal=ordinal,
        period_end=period_end, period_start=period_start,
        confidence=round(min(confidence, 1.0), 3),
        is_flow=is_flow, ambiguous=ambiguous, reasons=tuple(reasons),
    )
