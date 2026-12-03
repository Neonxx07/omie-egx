"""Compare two market observations of the same security. Never pick a winner.

Same posture as ``reconcile_financials``: a verdict with arithmetic attached,
and no field in which a blended value could be expressed.

The distinction this module exists for is **date before price**. DirectFN's
public table is undated and, when dated externally, turns out to be nine
months old. Comparing its numbers against a current EGX quote and calling the
difference a mismatch would be nonsense — the two describe different
sessions. So an undated or differently-dated pair is ``UNCOMPARABLE`` and the
price arithmetic is never reached.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from egxdata.providers.marketdata import MarketObservation

__all__ = ["FieldComparison", "MarketComparison", "MarketStatus", "compare_market"]

#: The fields worth comparing across providers, in report order.
COMPARED_FIELDS: tuple[str, ...] = (
    "open", "high", "low", "last", "volume", "turnover", "vwap",
)


class MarketStatus(Enum):
    MATCH = "match"
    ROUNDING_DIFFERENCE = "rounding_difference"
    TIMESTAMP_DIFFERENCE = "timestamp_difference"
    """Both sides have numbers; they describe different sessions."""

    MISMATCH = "mismatch"
    MISSING = "missing"
    UNCOMPARABLE = "uncomparable"
    """Dates cannot be established, so no numeric verdict is possible."""


@dataclass(frozen=True)
class FieldComparison:
    field: str
    left_value: float | None
    right_value: float | None
    status: MarketStatus
    absolute_difference: float | None = None
    relative_difference: float | None = None
    reason: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "field": self.field,
            "left_value": self.left_value,
            "right_value": self.right_value,
            "status": self.status.value,
            "absolute_difference": self.absolute_difference,
            "relative_difference": self.relative_difference,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class MarketComparison:
    canonical_symbol: str
    left_source: str
    right_source: str
    left_market_date: str | None
    right_market_date: str | None
    fields: tuple[FieldComparison, ...]
    overall: MarketStatus
    reason: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "canonical_symbol": self.canonical_symbol,
            "left_source": self.left_source,
            "right_source": self.right_source,
            "left_market_date": self.left_market_date,
            "right_market_date": self.right_market_date,
            "overall": self.overall.value,
            "reason": self.reason,
            "fields": [f.summary() for f in self.fields],
        }


def _compare_one(
    name: str,
    a: float | None,
    b: float | None,
    *,
    relative_tolerance: float,
    rounding_tolerance: float,
) -> FieldComparison:
    if a is None or b is None:
        absent = [s for s, v in (("left", a), ("right", b)) if v is None]
        return FieldComparison(
            name, a, b, MarketStatus.MISSING,
            reason=f"no value on the {' and '.join(absent)} side",
        )
    absolute = abs(a - b)
    relative = absolute / abs(b) if b != 0 else None
    if absolute == 0:
        return FieldComparison(name, a, b, MarketStatus.MATCH, 0.0, 0.0, "identical")
    if absolute <= rounding_tolerance:
        return FieldComparison(
            name, a, b, MarketStatus.ROUNDING_DIFFERENCE, absolute, relative,
            f"differs by {absolute:.6g}, within the rounding tolerance",
        )
    if relative is not None and relative <= relative_tolerance:
        return FieldComparison(
            name, a, b, MarketStatus.ROUNDING_DIFFERENCE, absolute, relative,
            f"differs by {relative:.4%}, within the relative tolerance",
        )
    return FieldComparison(
        name, a, b, MarketStatus.MISMATCH, absolute, relative,
        f"differs by {absolute:.6g}"
        + (f" ({relative:.4%})" if relative is not None else ""),
    )


def compare_market(
    left: MarketObservation,
    right: MarketObservation,
    *,
    relative_tolerance: float = 0.001,
    rounding_tolerance: float = 0.005,
) -> MarketComparison:
    """Compare two observations, refusing to compare prices across sessions."""
    left_date = left.market_date.isoformat() if left.market_date else None
    right_date = right.market_date.isoformat() if right.market_date else None

    def blank(status: MarketStatus, reason: str) -> MarketComparison:
        fields = tuple(
            FieldComparison(
                name, getattr(left, name, None), getattr(right, name, None),
                status, reason=reason,
            )
            for name in COMPARED_FIELDS
        )
        return MarketComparison(
            canonical_symbol=left.canonical_symbol or right.canonical_symbol,
            left_source=left.provider, right_source=right.provider,
            left_market_date=left_date, right_market_date=right_date,
            fields=fields, overall=status, reason=reason,
        )

    if left.market_date is None or right.market_date is None:
        undated = [o.provider for o in (left, right) if o.market_date is None]
        return blank(
            MarketStatus.UNCOMPARABLE,
            f"{', '.join(undated)} states no market date, so it cannot be "
            "established whether these describe the same session. Date the "
            "observation against a reference before comparing prices.",
        )

    if left.market_date != right.market_date:
        return blank(
            MarketStatus.TIMESTAMP_DIFFERENCE,
            f"different sessions: {left_date} vs {right_date}. Prices from "
            "different days are not in disagreement.",
        )

    fields = tuple(
        _compare_one(
            name, getattr(left, name, None), getattr(right, name, None),
            relative_tolerance=relative_tolerance,
            rounding_tolerance=rounding_tolerance,
        )
        for name in COMPARED_FIELDS
    )
    statuses = {f.status for f in fields if f.status is not MarketStatus.MISSING}
    if MarketStatus.MISMATCH in statuses:
        overall = MarketStatus.MISMATCH
    elif MarketStatus.ROUNDING_DIFFERENCE in statuses:
        overall = MarketStatus.ROUNDING_DIFFERENCE
    elif statuses == {MarketStatus.MATCH}:
        overall = MarketStatus.MATCH
    else:
        overall = MarketStatus.MISSING

    return MarketComparison(
        canonical_symbol=left.canonical_symbol,
        left_source=left.provider, right_source=right.provider,
        left_market_date=left_date, right_market_date=right_date,
        fields=fields, overall=overall,
        reason=f"same session ({left_date}); {len(fields)} fields compared",
    )
