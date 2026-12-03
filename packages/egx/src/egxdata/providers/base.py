"""The provider contract: one shape for every source of EGX daily bars.

Providers differ in what they carry, what they cost, whether they are
configured, and how they fail. The contract exists so the rest of the system
can ask all of them the same question and get an answer it can reason about
— including "no", which is a normal answer here rather than an exception.

**A provider never raises for an expected condition.** No API key, a rate
limit, an unsupported symbol, a truncated response: each is a `ProviderResult`
with a status and a detail string. Only genuine programming errors propagate.
This is what makes requirement 9 — keep working when one provider is
unavailable — a property of the type rather than of every call site
remembering a try/except.

**Nothing here fills a gap.** A provider that cannot supply a field leaves it
`None`. A provider that returns fewer rows than asked reports `INCOMPLETE`
and hands back what it got. Interpolation, forward-fill and "close enough"
substitution are absent by construction, because the one place they would be
written is here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Protocol, Sequence, runtime_checkable


class ProviderStatus(Enum):
    """Why a provider returned what it returned."""

    OK = "ok"
    NOT_CONFIGURED = "not_configured"
    """No credential. Expected and not an error — Alpha Vantage, Finnhub and
    EGID are all optional by design."""

    RATE_LIMITED = "rate_limited"
    SYMBOL_UNSUPPORTED = "symbol_unsupported"
    """The provider answered and does not carry this security. A *verified
    absence*, worth recording rather than retrying."""

    INCOMPLETE = "incomplete"
    """Some rows came back, fewer than the window implies. Returned with the
    rows, never discarded."""

    TRANSPORT_ERROR = "transport_error"
    """The request did not complete: DNS, connection, TLS, a reset."""

    TIMEOUT = "timeout"
    """The request was delivered and no response arrived in time. Distinct
    from TRANSPORT_ERROR because a timeout is often the server choosing not
    to answer, which is worth pacing against rather than retrying hard."""

    INVALID_RESPONSE = "invalid_response"
    """A response arrived and is not what this provider serves — an HTML
    error page where JSON was expected, a sign-in interstitial, an empty
    body. Retrying the same request is unlikely to help."""

    SCHEMA_ERROR = "schema_error"
    """The response parsed, and its shape is not the one this adapter knows.
    Distinct from INVALID_RESPONSE because it means *the source changed*, and
    the fix is to re-read the source rather than to retry."""

    NOT_PERMITTED = "not_permitted"
    """Blocked by terms or by an access control. Distinct from a transport
    error because retrying is pointless and the fix is not technical."""

    @property
    def usable(self) -> bool:
        return self in (ProviderStatus.OK, ProviderStatus.INCOMPLETE)


@dataclass(frozen=True)
class DailyQuote:
    """One canonical daily record, before reconciliation.

    Every optional field is optional because some provider genuinely does not
    carry it — Yahoo has no turnover, Finnhub has no trade count. ``None``
    means absent and is preserved all the way to storage.
    """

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

    source: str
    retrieved_at: datetime

    def __post_init__(self) -> None:
        if self.retrieved_at.tzinfo is None:
            raise ValueError(
                f"retrieved_at for {self.symbol}@{self.on} is naive. Every "
                "timestamp in this system is timezone-aware; a naive one "
                "cannot be compared with the aware timestamps the document "
                "and macro layers produce."
            )

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "security_id": self.security_id,
            "exchange": self.exchange,
            "date": self.on.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "adjusted_close": self.adjusted_close,
            "volume": self.volume,
            "turnover": self.turnover,
            "trades": self.trades,
            "source": self.source,
            "retrieved_at": self.retrieved_at.isoformat(),
        }


@dataclass(frozen=True)
class ProviderResult:
    """What one provider returned for one request, and how it went."""

    provider: str
    status: ProviderStatus
    quotes: tuple[DailyQuote, ...] = ()
    detail: str = ""
    requested: tuple[date, date] | None = None

    @property
    def ok(self) -> bool:
        return self.status.usable

    @property
    def n(self) -> int:
        return len(self.quotes)

    def summary(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "status": self.status.value,
            "rows": self.n,
            "detail": self.detail,
            "requested": (
                [self.requested[0].isoformat(), self.requested[1].isoformat()]
                if self.requested
                else None
            ),
        }


def now_utc() -> datetime:
    """One place, so no call site reaches for the naive `utcnow()` that has
    already caused two timezone bugs in this repository."""
    return datetime.now(timezone.utc)


@runtime_checkable
class DailyBarProvider(Protocol):
    """Every source of daily bars looks like this.

    ``configured`` is separate from ``fetch_daily`` on purpose: the service
    needs to report what is *available* without making a request, so
    ``omie-data status`` can be run offline.
    """

    name: str

    @property
    def configured(self) -> bool: ...

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult: ...


@dataclass
class ProviderRegistry:
    """The providers this installation has, in deterministic priority order.

    Priority decides which value is *presented* when providers disagree. It
    never decides which is *true*, and it never causes the loser to be
    discarded: reconciliation keeps every source and marks the row disputed.
    """

    providers: list[DailyBarProvider] = field(default_factory=list)

    def add(self, provider: DailyBarProvider) -> "ProviderRegistry":
        if any(p.name == provider.name for p in self.providers):
            raise ValueError(f"provider {provider.name!r} is already registered")
        self.providers.append(provider)
        return self

    def configured(self) -> list[DailyBarProvider]:
        return [p for p in self.providers if p.configured]

    def names(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.providers)

    def priority_of(self, name: str) -> int:
        for index, provider in enumerate(self.providers):
            if provider.name == name:
                return index
        return len(self.providers)

    def fetch_all(
        self, canonical: str, start: date, end: date
    ) -> list[ProviderResult]:
        """Ask every configured provider. One failing never stops the others.

        Deliberately not short-circuiting on the first success: the point of
        holding several providers is corroboration, and a fallback chain that
        stops at the first answer can never disagree with itself.
        """
        results: list[ProviderResult] = []
        for provider in self.providers:
            if not provider.configured:
                results.append(
                    ProviderResult(
                        provider=provider.name,
                        status=ProviderStatus.NOT_CONFIGURED,
                        detail="no credential configured for this provider",
                        requested=(start, end),
                    )
                )
                continue
            try:
                results.append(provider.fetch_daily(canonical, start, end))
            except Exception as error:  # noqa: BLE001 - a provider must not take the run down
                results.append(
                    ProviderResult(
                        provider=provider.name,
                        status=ProviderStatus.TRANSPORT_ERROR,
                        detail=f"{type(error).__name__}: {error}",
                        requested=(start, end),
                    )
                )
        return results


def missing_dates(
    have: Sequence[date], start: date, end: date, weekend: tuple[int, ...] = (4, 5)
) -> tuple[date, ...]:
    """Dates in the window we hold nothing for, excluding the EGX weekend.

    **Not "missing trading days".** `exchange_calendars` carries no XCAI
    calendar, so this cannot tell an Eid closure from a genuine gap. It is
    used to decide what to *request*, where over-asking is harmless, and
    never to assert that a session existed.
    """
    held = set(have)
    out: list[date] = []
    current = start
    while current <= end:
        if current.weekday() not in weekend and current not in held:
            out.append(current)
        current = date.fromordinal(current.toordinal() + 1)
    return tuple(out)
