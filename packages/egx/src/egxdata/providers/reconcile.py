"""Validation and reconciliation: from many providers to one canonical row.

Distinct from ``egxdata.reconcile``, which compares bars *already stored*
from two sources to find corporate-action artifacts and stale padding. That
one audits history; this one decides what gets written in the first place.

Two providers quoting the same security on the same day will disagree. The
disagreement is information — it is how the 2026-08-24 split-artifact audit
found 138 bad adjustments — so the one thing this layer must never do is pick
a winner and discard the loser.

    raw provider data -> normalized -> validation -> reconciliation -> canonical

**Priority decides what is presented, never what is true.** A reconciled row
carries every contributing source, the value each gave, and a status saying
whether they agreed. A row where Yahoo and Finnhub differ by 4% is not a
Yahoo row; it is a `DISPUTED` row that happens to show Yahoo's number, and
anything downstream can see that.

**Confidence is a measurement, not a feeling.** It is the share of
contributing sources whose close sits within tolerance of the presented
value. One source gives 1.0 for agreement and `SINGLE_SOURCE` for status —
the two are reported separately precisely so that unanimity-of-one is not
mistaken for corroboration.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Iterable, Sequence

from egxdata.providers.base import DailyQuote

#: Relative difference above which two providers are treated as disagreeing.
#: 50bp is wide enough to absorb rounding and fixing-time convention, narrow
#: enough that a split-adjustment artifact -- which moves a price by a whole
#: ratio -- cannot hide inside it.
DEFAULT_TOLERANCE = 0.005

#: EGX trades Sunday to Thursday.
EGX_WEEKEND = (4, 5)


class ValidationCode(Enum):
    OHLC_ORDER = "ohlc_order"
    NON_POSITIVE_PRICE = "non_positive_price"
    NEGATIVE_VOLUME = "negative_volume"
    NON_FINITE = "non_finite"
    DUPLICATE_ROW = "duplicate_row"
    MISSING_CLOSE = "missing_close"
    WEEKEND_DATE = "weekend_date"
    FUTURE_DATE = "future_date"


@dataclass(frozen=True)
class ValidationIssue:
    code: ValidationCode
    symbol: str
    on: date
    source: str
    detail: str

    def summary(self) -> dict[str, object]:
        return {
            "code": self.code.value,
            "symbol": self.symbol,
            "date": self.on.isoformat(),
            "source": self.source,
            "detail": self.detail,
        }


def validate_quote(quote: DailyQuote, today: date | None = None) -> list[ValidationIssue]:
    """Rules that a single row must satisfy to be usable.

    A failing row is **flagged, not corrected**. There is no repair path here
    on purpose: the only honest repair for an impossible OHLC is to go back to
    the source, and a layer that quietly fixed it would erase the evidence
    that the source is unreliable.
    """
    issues: list[ValidationIssue] = []

    def add(code: ValidationCode, detail: str) -> None:
        issues.append(
            ValidationIssue(code, quote.symbol, quote.on, quote.source, detail)
        )

    prices = {"open": quote.open, "high": quote.high, "low": quote.low, "close": quote.close}
    for label, value in prices.items():
        if value is None:
            continue
        if not math.isfinite(value):
            add(ValidationCode.NON_FINITE, f"{label} is {value!r}")
        elif value <= 0.0:
            add(ValidationCode.NON_POSITIVE_PRICE, f"{label}={value!r}")

    if quote.close is None:
        add(ValidationCode.MISSING_CLOSE, "no close; the row cannot anchor a return")

    low, high = quote.low, quote.high
    if low is not None and high is not None and low > high:
        add(ValidationCode.OHLC_ORDER, f"low {low} exceeds high {high}")
    for label in ("open", "close"):
        value = prices[label]
        if value is None or low is None or high is None:
            continue
        if not (low <= value <= high):
            add(ValidationCode.OHLC_ORDER, f"{label} {value} outside [{low}, {high}]")

    if quote.volume is not None and quote.volume < 0:
        add(ValidationCode.NEGATIVE_VOLUME, f"volume={quote.volume}")

    if quote.on.weekday() in EGX_WEEKEND:
        add(
            ValidationCode.WEEKEND_DATE,
            f"{quote.on.isoformat()} is a {quote.on.strftime('%A')}; EGX trades Sun-Thu",
        )
    if today is not None and quote.on > today:
        add(ValidationCode.FUTURE_DATE, f"{quote.on.isoformat()} is after {today.isoformat()}")

    return issues


def validate(
    quotes: Iterable[DailyQuote], today: date | None = None
) -> tuple[tuple[DailyQuote, ...], tuple[ValidationIssue, ...]]:
    """Validate a batch, including cross-row duplicate detection.

    A duplicate is `(symbol, date, source)`: the same provider giving two rows
    for one day. The first is kept and the second reported — never merged,
    because two different values for one day from one source means the fetch
    is wrong, and averaging them would hide that.
    """
    clean: list[DailyQuote] = []
    issues: list[ValidationIssue] = []
    seen: dict[tuple[str, date, str], DailyQuote] = {}

    for quote in quotes:
        key = (quote.symbol, quote.on, quote.source)
        if key in seen:
            issues.append(
                ValidationIssue(
                    ValidationCode.DUPLICATE_ROW, quote.symbol, quote.on, quote.source,
                    f"{quote.source} returned {quote.on.isoformat()} more than once; "
                    f"kept close={seen[key].close!r}, dropped close={quote.close!r}",
                )
            )
            continue
        seen[key] = quote
        row_issues = validate_quote(quote, today)
        issues.extend(row_issues)
        if not row_issues:
            clean.append(quote)

    return tuple(clean), tuple(issues)


class ReconciliationStatus(Enum):
    CONFIRMED = "confirmed"
    """Two or more sources agree on the close within tolerance."""

    SINGLE_SOURCE = "single_source"
    """Exactly one source. Not wrong, not corroborated. Kept distinct from
    CONFIRMED so nothing downstream can mistake one provider for consensus."""

    DISPUTED = "disputed"
    """Sources disagree beyond tolerance. The row is kept, every value is
    kept, and the disagreement is named."""


@dataclass(frozen=True)
class SourceValue:
    source: str
    close: float | None
    relative_difference: float | None


@dataclass(frozen=True)
class ReconciledBar:
    """One canonical row, and the full account of how it was arrived at."""

    symbol: str
    security_id: str | None
    exchange: str
    on: date

    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adjusted_close: float | None
    volume: float | None
    turnover: float | None
    trades: float | None

    presented_source: str
    sources: tuple[str, ...]
    status: ReconciliationStatus
    confidence: float
    contributions: tuple[SourceValue, ...]

    @property
    def disputed(self) -> bool:
        return self.status is ReconciliationStatus.DISPUTED

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "date": self.on.isoformat(),
            "open": self.open, "high": self.high, "low": self.low,
            "close": self.close, "adjusted_close": self.adjusted_close,
            "volume": self.volume, "turnover": self.turnover, "trades": self.trades,
            "presented_source": self.presented_source,
            "sources": list(self.sources),
            "validation_status": self.status.value,
            "confidence": round(self.confidence, 4),
            "contributions": [
                {"source": c.source, "close": c.close,
                 "relative_difference": None if c.relative_difference is None
                 else round(c.relative_difference, 6)}
                for c in self.contributions
            ],
        }


def _relative(a: float, b: float) -> float:
    scale = max(abs(a), abs(b))
    return 0.0 if scale == 0.0 else abs(a - b) / scale


def reconcile(
    quotes: Sequence[DailyQuote],
    priority: Sequence[str],
    tolerance: float = DEFAULT_TOLERANCE,
) -> tuple[ReconciledBar, ...]:
    """Collapse per-provider rows into canonical rows, preserving provenance.

    ``priority`` orders which source's values are *presented*. It has no
    bearing on the status: a high-priority source that disagrees with two
    others still produces a `DISPUTED` row.

    Fields the presented source lacks are **not** backfilled from another
    provider. Mixing Yahoo's close with Finnhub's volume would create a row
    that no source ever reported, and which therefore cannot be checked
    against anything. A field absent from the presented source stays absent.
    """
    rank = {name: i for i, name in enumerate(priority)}
    grouped: dict[tuple[str, date], list[DailyQuote]] = defaultdict(list)
    for quote in quotes:
        grouped[(quote.symbol, quote.on)].append(quote)

    out: list[ReconciledBar] = []
    for (symbol, on), rows in sorted(grouped.items()):
        rows.sort(key=lambda q: (rank.get(q.source, len(rank)), q.source))
        presented = rows[0]

        closes = [(r.source, r.close) for r in rows]
        reference = presented.close
        contributions = tuple(
            SourceValue(
                source=source,
                close=close,
                relative_difference=(
                    None if close is None or reference is None
                    else _relative(reference, close)
                ),
            )
            for source, close in closes
        )

        comparable = [c for c in contributions if c.relative_difference is not None]
        if len(rows) == 1:
            status = ReconciliationStatus.SINGLE_SOURCE
            confidence = 1.0
        elif comparable and all(
            c.relative_difference is not None and c.relative_difference <= tolerance
            for c in comparable
        ):
            status = ReconciliationStatus.CONFIRMED
            confidence = 1.0
        else:
            status = ReconciliationStatus.DISPUTED
            agreeing = sum(
                1 for c in comparable
                if c.relative_difference is not None and c.relative_difference <= tolerance
            )
            confidence = agreeing / len(comparable) if comparable else 0.0

        out.append(
            ReconciledBar(
                symbol=symbol,
                security_id=presented.security_id,
                exchange=presented.exchange,
                on=on,
                open=presented.open, high=presented.high, low=presented.low,
                close=presented.close, adjusted_close=presented.adjusted_close,
                volume=presented.volume, turnover=presented.turnover,
                trades=presented.trades,
                presented_source=presented.source,
                sources=tuple(r.source for r in rows),
                status=status,
                confidence=confidence,
                contributions=contributions,
            )
        )
    return tuple(out)
