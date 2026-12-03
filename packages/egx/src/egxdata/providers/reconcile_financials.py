"""Compare one reported figure against another. Never choose between them.

The output is a *verdict with arithmetic attached*, not a value. Nothing here
returns "the right number", because two providers disagreeing is information
and collapsing it to one field destroys that information. What a caller gets
is enough to decide, and a record of why.

Four things this refuses to do, each because it has gone wrong somewhere:

* **Compare across periods.** A 2026-H1 figure and a 2024-FY figure are not in
  disagreement; they are unrelated. Returned as ``UNCOMPARABLE``.
* **Treat zero as missing.** ``0.0`` is a reported number, and
  ``value or other`` is how it stops being one.
* **Compare numbers whose scale is unknown.** Mubasher states no unit. A
  1000× difference between a thousands figure and a units figure is not a
  data-quality problem, and calling it ``MISMATCH`` would be wrong.
* **Compare across consolidation bases.** Standalone and consolidated
  statements of the same company are different facts about different things.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from egxdata.providers.financials import (
    ConsolidationBasis,
    FinancialObservation,
    ValuePresence,
)

__all__ = ["Comparison", "ComparisonStatus", "compare", "compare_to_reference"]


class ComparisonStatus(Enum):
    MATCH = "match"
    MISMATCH = "mismatch"
    MISSING = "missing"
    """At least one side has no number to compare."""

    UNCOMPARABLE = "uncomparable"
    """Both sides have numbers, and comparing them would be meaningless."""


@dataclass(frozen=True)
class Comparison:
    """One field, two sources, and what can honestly be said about them."""

    field_label: str
    left_source: str
    right_source: str
    left_value: float | None
    right_value: float | None
    status: ComparisonStatus
    absolute_difference: float | None = None
    relative_difference: float | None = None
    """``|a - b| / |b|``, with the right-hand side as denominator. ``None``
    when the right side is zero — a relative difference from zero is not a
    number, and reporting ``inf`` invites a threshold comparison that is
    always true."""

    reason: str = ""
    scale_ratio: float | None = None
    """``a / b`` when both are non-zero. A value near a power of ten is the
    signature of a unit mismatch rather than a disagreement."""

    def summary(self) -> dict[str, object]:
        return {
            "field": self.field_label,
            "left_source": self.left_source,
            "right_source": self.right_source,
            "left_value": self.left_value,
            "right_value": self.right_value,
            "status": self.status.value,
            "absolute_difference": self.absolute_difference,
            "relative_difference": self.relative_difference,
            "scale_ratio": self.scale_ratio,
            "reason": self.reason,
        }


def _looks_like_scale(ratio: float, tolerance: float = 0.02) -> int | None:
    """The power of ten this ratio is within ``tolerance`` of, if any."""
    magnitude = abs(ratio)
    if magnitude == 0:
        return None
    for power in range(-6, 7):
        if power == 0:
            continue
        target = 10.0**power
        if abs(magnitude - target) <= tolerance * target:
            return power
    return None


def compare(
    left: FinancialObservation,
    right: FinancialObservation,
    *,
    relative_tolerance: float = 0.005,
    absolute_tolerance: float = 0.5,
) -> Comparison:
    """Compare two observations of the same field.

    ``relative_tolerance`` allows for rounding between sources that publish at
    different precision. ``absolute_tolerance`` covers the case where both
    numbers are tiny and a relative test becomes hypersensitive.
    """
    def verdict(
        status: ComparisonStatus,
        reason: str,
        *,
        absolute: float | None = None,
        relative: float | None = None,
        ratio: float | None = None,
    ) -> Comparison:
        """Every return goes through here, so the identity fields cannot
        drift apart between branches."""
        return Comparison(
            field_label=left.field_label or right.field_label,
            left_source=left.provider,
            right_source=right.provider,
            left_value=left.value,
            right_value=right.value,
            status=status,
            absolute_difference=absolute,
            relative_difference=relative,
            scale_ratio=ratio,
            reason=reason,
        )

    if left.period_end != right.period_end or left.period_year != right.period_year:
        return verdict(
            ComparisonStatus.UNCOMPARABLE,
            f"different periods: {left.period_label} {left.period_year} "
            f"(ends {left.period_end}) vs {right.period_label} "
            f"{right.period_year} (ends {right.period_end}). Figures from "
            "different periods are not in disagreement.",
        )

    known = {ConsolidationBasis.CONSOLIDATED, ConsolidationBasis.STANDALONE}
    if (
        left.consolidation in known
        and right.consolidation in known
        and left.consolidation is not right.consolidation
    ):
        return verdict(
            ComparisonStatus.UNCOMPARABLE,
            f"different consolidation bases: {left.consolidation.value} vs "
            f"{right.consolidation.value}. These describe different entities.",
        )

    if left.presence is not ValuePresence.REPORTED or right.presence is not ValuePresence.REPORTED:
        return verdict(
            ComparisonStatus.MISSING,
            f"{left.provider}={left.presence.value}, "
            f"{right.provider}={right.presence.value}. Absence is not zero.",
        )

    a = left.value
    b = right.value
    assert a is not None and b is not None  # guaranteed by the presence check

    absolute = abs(a - b)
    relative = absolute / abs(b) if b != 0 else None
    ratio = (a / b) if b != 0 else None

    # Unknown scale on either side makes a numeric verdict unsafe -- but only
    # when the numbers actually differ. Agreement despite an unstated unit is
    # still agreement.
    matched = absolute <= absolute_tolerance or (
        relative is not None and relative <= relative_tolerance
    )
    if matched:
        return verdict(
            ComparisonStatus.MATCH,
            (
                f"within tolerance (abs {absolute:.6g}, rel {relative:.6g})"
                if relative is not None
                else f"within tolerance (abs {absolute:.6g}; right side is zero)"
            ),
            absolute=absolute, relative=relative, ratio=ratio,
        )

    if ratio is not None:
        power = _looks_like_scale(ratio)
        if power is not None:
            return verdict(
                ComparisonStatus.UNCOMPARABLE,
                f"the values differ by a factor of about 10^{power}, which is a "
                "unit mismatch rather than a disagreement. Establish the scale "
                "for each side before comparing.",
                absolute=absolute, relative=relative, ratio=ratio,
            )

    if left.unit_scale is None or right.unit_scale is None:
        unstated = [
            o.provider for o in (left, right) if o.unit_scale is None
        ]
        return verdict(
            ComparisonStatus.UNCOMPARABLE,
            f"the values differ and the unit scale is unstated for "
            f"{', '.join(unstated)}, so the difference cannot be attributed "
            "to the figures rather than to the units.",
            absolute=absolute, relative=relative, ratio=ratio,
        )

    return verdict(
        ComparisonStatus.MISMATCH,
        f"values differ beyond tolerance: abs {absolute:.6g}"
        + (f", rel {relative:.6g}" if relative is not None else ""),
        absolute=absolute, relative=relative, ratio=ratio,
    )


def compare_to_reference(
    observations: list[FinancialObservation],
    reference: FinancialObservation,
    **kwargs: float,
) -> Comparison:
    """Compare a reference figure against whichever observation matches it.

    "Matches" means the same statement field in the same period. When nothing
    does, the verdict is ``MISSING`` with the reason — which is itself a
    finding, and the common one for a provider whose coverage is thin.
    """
    for observation in observations:
        if (
            observation.field_label == reference.field_label
            and observation.period_year == reference.period_year
            and observation.period_end == reference.period_end
        ):
            return compare(observation, reference, **kwargs)

    years = sorted({o.period_year for o in observations})
    fields = sorted({o.field_label for o in observations})
    has_field = reference.field_label in fields
    has_year = reference.period_year in years
    if not has_field and not has_year:
        reason = (
            f"{reference.field_label!r} is not a field this provider carries, and "
            f"{reference.period_year} is outside its coverage ({', '.join(years)})"
        )
    elif not has_field:
        reason = (
            f"{reference.field_label!r} is not a field this provider carries. "
            f"It carries: {', '.join(fields)}"
        )
    else:
        reason = (
            f"{reference.period_year} is outside this provider's coverage "
            f"({', '.join(years)})"
        )

    return Comparison(
        field_label=reference.field_label,
        left_source="(no matching observation)",
        right_source=reference.provider,
        left_value=None,
        right_value=reference.value,
        status=ComparisonStatus.MISSING,
        reason=reason,
    )
