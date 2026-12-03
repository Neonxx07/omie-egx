"""The financial-statement provider contract.

Separate from ``DailyBarProvider`` on purpose. A daily bar and a reported
financial figure are different kinds of observation: one is dense, dated and
revised only by corporate action; the other is sparse, covers a *period*
rather than a day, arrives late, and gets restated. Widening ``DailyQuote``
to carry both would make every field optional and every consumer defensive.

**An observation is what one provider said, not what is true.** Reconciliation
happens later, across providers, and it can only happen if each side arrives
with its own attribution intact. So there is no merging here, and no field
that blends two sources.

**Nothing is inferred that the source did not state.** ``unit_scale`` is
``None`` when the provider does not say, and ``unit_scale_reason`` records
why — because the alternative, assuming thousands, is how a balance sheet
ends up out by three orders of magnitude with no error raised anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Protocol, runtime_checkable

from egxdata.providers.base import ProviderStatus, now_utc

__all__ = [
    "ConsolidationBasis",
    "FinancialObservation",
    "FinancialsResult",
    "FinancialStatementProvider",
    "PeriodType",
    "ValuePresence",
]


class PeriodType(Enum):
    """What span an observation covers.

    ``QUARTER_END`` deliberately does not say whether the figure is the
    quarter standing alone or the year to that date. Mubasher's labels do not
    distinguish them, and guessing would silently halve or double every
    interim income figure.
    """

    ANNUAL = "annual"
    QUARTER_END = "quarter_end"
    UNKNOWN = "unknown"


class ConsolidationBasis(Enum):
    """Consolidated or standalone — and the honest third option.

    ``UNKNOWN`` is the common case for a vendor page. The Atlas filing states
    ``القوائم المالية المستقلة`` (standalone) on its title page; Mubasher
    states nothing, so its observations cannot claim either.
    """

    CONSOLIDATED = "consolidated"
    STANDALONE = "standalone"
    UNKNOWN = "unknown"


class ValuePresence(Enum):
    """Why a value is what it is. ``0.0`` is a number; absence is not.

    Kept explicit because ``value or default`` is the single most common way
    a real zero becomes a missing value. See ``docs/design/``.
    """

    REPORTED = "reported"
    """A number the source carried, including ``0.0``."""

    NULL_IN_SOURCE = "null_in_source"
    """The source carried the field with an explicit null."""

    NOT_PRESENT = "not_present"
    """The source did not carry the field at all for this period."""


@dataclass(frozen=True)
class FinancialObservation:
    """One reported figure, from one provider, for one period.

    Every identity, period and provenance field travels with the number. A
    consumer that has the value has the citation.
    """

    # -- identity -----------------------------------------------------------
    canonical_symbol: str
    isin: str | None
    """From OMIE's registry, never from the provider — Mubasher publishes no
    ISIN. ``None`` where the registry has none."""

    provider: str
    provider_symbol: str
    provider_security_id: str | None = None

    # -- period -------------------------------------------------------------
    period_label: str = ""
    """The provider's own words, verbatim and untranslated."""

    period_year: str = ""
    period_type: PeriodType = PeriodType.UNKNOWN
    period_end: date | None = None
    """Derived from label + year + the provider's stated fiscal year start.
    ``None`` when it cannot be derived without guessing."""

    period_start: date | None = None
    """``None`` whenever the provider does not distinguish a standalone
    quarter from a year-to-date figure — see ``period_bounds_note``."""

    period_bounds_note: str = ""

    # -- what was reported --------------------------------------------------
    statement_type: str = ""
    """The provider's section name, verbatim: ``Balance Sheet`` etc."""

    field_label: str = ""
    """The provider's line label, verbatim."""

    value: float | None = None
    presence: ValuePresence = ValuePresence.NOT_PRESENT
    consolidation: ConsolidationBasis = ConsolidationBasis.UNKNOWN

    # -- units --------------------------------------------------------------
    currency: str | None = None
    unit_scale: int | None = None
    """Multiplier to reach whole currency units. ``None`` means the source did
    not state one — it does **not** mean 1."""

    unit_scale_reason: str = ""

    # -- provenance ---------------------------------------------------------
    source_url: str = ""
    source_reference: str = ""
    """Where inside the response this came from, e.g.
    ``periods[1].sections[0].records[2].values['2024']``."""

    retrieved_at: datetime = field(default_factory=now_utc)
    ingestion_run_id: str = ""
    raw_record_reference: str = ""
    """Path of the raw capture this was parsed from."""

    def __post_init__(self) -> None:
        if self.retrieved_at.tzinfo is None:
            raise ValueError(
                f"retrieved_at for {self.canonical_symbol} {self.field_label!r} is "
                "naive; every timestamp in this system is timezone-aware"
            )
        if self.presence is ValuePresence.REPORTED and self.value is None:
            raise ValueError(
                f"{self.canonical_symbol} {self.field_label!r} is marked REPORTED "
                "with value None. A reported figure has a number; use "
                "NULL_IN_SOURCE or NOT_PRESENT instead."
            )
        if self.presence is not ValuePresence.REPORTED and self.value is not None:
            raise ValueError(
                f"{self.canonical_symbol} {self.field_label!r} carries a value but "
                f"is marked {self.presence.value}. That combination is a lie about "
                "where the number came from."
            )
        if self.unit_scale is None and not self.unit_scale_reason:
            raise ValueError(
                f"{self.canonical_symbol} {self.field_label!r} has no unit_scale and "
                "no reason. An unstated scale must say it is unstated, so that a "
                "consumer cannot mistake it for 1."
            )

    @property
    def is_usable_number(self) -> bool:
        """A number exists. Says nothing about whether its scale is known."""
        return self.presence is ValuePresence.REPORTED

    def key(self) -> tuple[str, str, str, str, str, str]:
        """What makes this observation unique within one provider."""
        return (
            self.provider,
            self.canonical_symbol,
            self.period_label,
            self.period_year,
            self.statement_type,
            self.field_label,
        )

    def summary(self) -> dict[str, object]:
        return {
            "canonical_symbol": self.canonical_symbol,
            "isin": self.isin,
            "provider": self.provider,
            "provider_symbol": self.provider_symbol,
            "period_label": self.period_label,
            "period_year": self.period_year,
            "period_type": self.period_type.value,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "statement_type": self.statement_type,
            "field_label": self.field_label,
            "value": self.value,
            "presence": self.presence.value,
            "consolidation": self.consolidation.value,
            "currency": self.currency,
            "unit_scale": self.unit_scale,
            "unit_scale_reason": self.unit_scale_reason,
            "source_url": self.source_url,
            "source_reference": self.source_reference,
            "retrieved_at": self.retrieved_at.isoformat(),
            "ingestion_run_id": self.ingestion_run_id,
            "raw_record_reference": self.raw_record_reference,
        }


@dataclass(frozen=True)
class FinancialsResult:
    """What one provider returned for one company, and how it went.

    A provider never raises for an expected condition — same rule as
    ``ProviderResult``. A company that fails is a result with a status, never
    a gap in the output.
    """

    provider: str
    canonical_symbol: str
    status: ProviderStatus
    observations: tuple[FinancialObservation, ...] = ()
    detail: str = ""
    source_url: str = ""
    attempts: int = 0
    http_status: int | None = None

    @property
    def ok(self) -> bool:
        return self.status.usable

    @property
    def n(self) -> int:
        return len(self.observations)

    def periods(self) -> tuple[tuple[str, str], ...]:
        seen: list[tuple[str, str]] = []
        for observation in self.observations:
            pair = (observation.period_label, observation.period_year)
            if pair not in seen:
                seen.append(pair)
        return tuple(seen)

    def summary(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "canonical_symbol": self.canonical_symbol,
            "status": self.status.value,
            "observations": self.n,
            "periods": len(self.periods()),
            "detail": self.detail,
            "source_url": self.source_url,
            "attempts": self.attempts,
            "http_status": self.http_status,
        }


@runtime_checkable
class FinancialStatementProvider(Protocol):
    """Every source of reported financial figures looks like this.

    ``configured`` is separate from fetching so that provider health can be
    reported without making a request — and for a public source the honest
    answer is simply ``True``, with no credential involved.
    """

    name: str

    @property
    def configured(self) -> bool: ...

    def fetch_financials(self, canonical: str) -> FinancialsResult: ...
