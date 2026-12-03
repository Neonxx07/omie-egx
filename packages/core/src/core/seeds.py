"""Committed structural-break seed rows (docs/BRIEF.md §5).

The brief specifies these to month precision except the 2011 closure; the
exact day within each month below is filled in from public record (CBE
announcement dates), not invented. Verify against a primary source before
using for anything beyond fixture-driven development.
"""

from datetime import date

from core.domain import StructuralBreak

STRUCTURAL_BREAKS: list[StructuralBreak] = [
    StructuralBreak(
        description=(
            "EGX closed ~8 weeks (2011 uprising); fell sharply on reopening. "
            "Do NOT interpolate across this gap."
        ),
        starts=date(2011, 1, 27),
        ends=date(2011, 3, 23),
        knowledge_date=date(2011, 1, 27),
    ),
    StructuralBreak(
        description="EGP float",
        starts=date(2016, 11, 3),
        knowledge_date=date(2016, 11, 3),
    ),
    StructuralBreak(
        description="EGP devaluation",
        starts=date(2022, 3, 21),
        knowledge_date=date(2022, 3, 21),
    ),
    StructuralBreak(
        description="EGP devaluation",
        starts=date(2022, 10, 27),
        knowledge_date=date(2022, 10, 27),
    ),
    StructuralBreak(
        description="EGP devaluation",
        starts=date(2023, 1, 11),
        knowledge_date=date(2023, 1, 11),
    ),
    StructuralBreak(
        description="EGP devaluation",
        starts=date(2024, 3, 6),
        knowledge_date=date(2024, 3, 6),
    ),
]
