"""The Evidence schema and its component types (docs/BRIEF.md §1, Phase 1).

Every engine output — event study, valuation model, divergence score — is an
``Evidence`` instance. Nothing downstream is allowed to return a bare float.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any


class Currency(Enum):
    EGP = "EGP"
    USD = "USD"


@dataclass(frozen=True)
class EntityRef:
    ticker: str
    venue: str


@dataclass(frozen=True)
class Interval:
    """An uncertainty interval. Required on every Evidence — never optional."""

    lower: float
    upper: float
    level: float = 0.95

    def __post_init__(self) -> None:
        if self.lower > self.upper:
            raise ValueError("Interval.lower must be <= Interval.upper")


@dataclass(frozen=True)
class SourceRef:
    """A pointer back to the document or dataset an Evidence value traces to."""

    description: str
    url: str | None = None


class UnitKind(Enum):
    """What kind of quantity ``Evidence.value`` is.

    Exists to resolve the ambiguity in ``numeraire: Currency | None`` — None
    used to mean both "this value has no currency" (a divergence score, a
    z-score) and, indistinguishably, "nobody set this." ``MONETARY`` and
    ``RETURN`` values are required to carry a currency; ``DIMENSIONLESS`` is
    the only kind where ``numeraire=None`` is meaningful rather than an
    oversight.
    """

    MONETARY = "monetary"
    RETURN = "return"
    DIMENSIONLESS = "dimensionless"


_REQUIRES_NUMERAIRE = frozenset({UnitKind.MONETARY, UnitKind.RETURN})


@dataclass(frozen=True)
class Evidence:
    asof: date
    entity: EntityRef
    engine: str
    model_id: str
    value: float
    uncertainty: Interval
    unit_kind: UnitKind
    numeraire: Currency | None
    provenance: list[SourceRef]
    assumptions: dict[str, Any]
    n_observations: int | None

    def __post_init__(self) -> None:
        if self.unit_kind in _REQUIRES_NUMERAIRE and self.numeraire is None:
            raise ValueError(f"{self.unit_kind.value} Evidence requires a numeraire, got None")
