"""The market-data snapshot contract.

Separate from ``DailyBarProvider`` because a snapshot is not a bar series.
``fetch_daily(canonical, start, end)`` asks for a *window*; a source that
publishes one current-state table cannot honour that, and pretending it can
would mean silently returning the same row for every date requested.

Separate from ``FinancialStatementProvider`` for the same reason in reverse:
a quote is dense and dated, a reported figure covers a period and gets
restated.

**Freshness is a first-class field, not a footnote.** A provider that states
no timestamp gets ``market_date=None`` and ``delay_class=UNDATED``, and no
consumer can mistake that for "now". This exists because DirectFN's public
page is headed "Today Traded" and carries a 15-minute-delay note while
serving a frozen snapshot 271 days old — the machinery has to be able to say
so rather than store a stale number as current.

**Microstructure fields are optional, not dropped.** Some sources carry best
bid/ask, quantities and VWAP. Where they are genuinely present they are kept;
where they are not, the *reason* is kept, so "this provider does not publish
it" stays distinguishable from "nobody looked".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Protocol, runtime_checkable

from egxdata.providers.base import ProviderStatus, now_utc

__all__ = [
    "Availability",
    "DelayClass",
    "MarketObservation",
    "MarketSnapshotProvider",
    "SnapshotResult",
    "field_availability",
]


class DelayClass(Enum):
    """How current an observation is, by the provider's own account."""

    REALTIME = "realtime"
    DELAYED = "delayed"
    """The provider states a delay and a timestamp to apply it to."""

    END_OF_DAY = "end_of_day"

    UNDATED = "undated"
    """The provider publishes no timestamp. The observation may be current or
    may be arbitrarily old — the source does not say, so nothing may assume."""

    STALE = "stale"
    """Dated, and older than the provider's own claim implies."""


class Availability(Enum):
    """What is known about one field from one provider (brief §8)."""

    ACTUALLY_CAPTURED = "actually_captured"
    DOCUMENTED_BY_PROVIDER = "documented_by_provider"
    """Named in the provider's own documentation and **not** seen in any
    response. Marketing copy is not evidence."""

    NOT_PUBLIC = "not_public"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class MarketObservation:
    """One security's traded state, from one provider, at one observation.

    Every price field is optional because providers genuinely differ in what
    they carry. ``None`` means absent and survives to storage; it is never
    filled, and never confused with zero.
    """

    canonical_symbol: str
    isin: str | None
    provider: str
    provider_symbol: str
    provider_name_raw: str | None = None
    """The company name exactly as the provider printed it."""

    # -- freshness ----------------------------------------------------------
    market_date: date | None = None
    """The session this describes. ``None`` when the provider states none."""

    provider_timestamp: datetime | None = None
    retrieved_at: datetime = field(default_factory=now_utc)
    delay_class: DelayClass = DelayClass.UNDATED
    delay_note: str = ""

    # -- prices -------------------------------------------------------------
    open: float | None = None
    high: float | None = None
    low: float | None = None
    last: float | None = None
    previous_close: float | None = None
    change: float | None = None
    change_percent: float | None = None

    # -- activity -----------------------------------------------------------
    volume: float | None = None
    turnover: float | None = None
    trades: float | None = None
    vwap: float | None = None

    # -- microstructure, where a provider genuinely publishes it ------------
    best_bid_price: float | None = None
    best_bid_quantity: float | None = None
    best_ask_price: float | None = None
    best_ask_quantity: float | None = None
    last_trade_quantity: float | None = None

    # -- provenance ---------------------------------------------------------
    currency: str | None = None
    source_url: str = ""
    source_reference: str = ""
    ingestion_run_id: str = ""
    raw_record_reference: str = ""

    def __post_init__(self) -> None:
        if self.retrieved_at.tzinfo is None:
            raise ValueError(
                f"retrieved_at for {self.canonical_symbol} is naive; every "
                "timestamp in this system is timezone-aware"
            )
        if self.market_date is None and self.delay_class not in (
            DelayClass.UNDATED,
            DelayClass.STALE,
        ):
            raise ValueError(
                f"{self.canonical_symbol} has no market_date but claims "
                f"delay_class={self.delay_class.value}. A dated freshness class "
                "requires a date; use UNDATED when the provider states none."
            )
        if self.delay_class is DelayClass.UNDATED and not self.delay_note:
            raise ValueError(
                f"{self.canonical_symbol} is UNDATED with no delay_note. An "
                "undated observation must say so in words, or a consumer will "
                "read the retrieval time as the market time."
            )

    @property
    def is_dated(self) -> bool:
        return self.market_date is not None

    def ohlc_consistent(self) -> list[str]:
        """Structural complaints about this row. Empty means nothing is wrong.

        Reports rather than rejects: a provider's own inconsistency is a
        finding about the provider, and discarding it hides that.
        """
        problems: list[str] = []
        highs = [v for v in (self.open, self.last, self.low) if v is not None]
        if self.high is not None and highs and self.high < max(highs):
            problems.append(f"high {self.high} is below another price on the row")
        lows = [v for v in (self.open, self.last, self.high) if v is not None]
        if self.low is not None and lows and self.low > min(lows):
            problems.append(f"low {self.low} is above another price on the row")
        if self.volume is not None and self.volume < 0:
            problems.append(f"negative volume {self.volume}")
        if self.turnover is not None and self.turnover < 0:
            problems.append(f"negative turnover {self.turnover}")
        for name in ("open", "high", "low", "last"):
            value = getattr(self, name)
            if value is not None and value < 0:
                problems.append(f"negative {name} {value}")
        if (
            self.best_bid_price is not None
            and self.best_ask_price is not None
            and self.best_bid_price > self.best_ask_price
        ):
            problems.append(
                f"crossed book: bid {self.best_bid_price} > ask {self.best_ask_price}"
            )
        return problems

    def implied_vwap(self) -> float | None:
        """Turnover / volume, when both exist and volume is non-zero.

        Explicitly *implied* — it is a derivation, not the provider's VWAP,
        and is never written into ``vwap``.
        """
        if self.turnover is None or self.volume in (None, 0):
            return None
        assert self.volume is not None
        return self.turnover / self.volume

    def summary(self) -> dict[str, object]:
        return {
            "canonical_symbol": self.canonical_symbol,
            "isin": self.isin,
            "provider": self.provider,
            "provider_symbol": self.provider_symbol,
            "provider_name_raw": self.provider_name_raw,
            "market_date": self.market_date.isoformat() if self.market_date else None,
            "provider_timestamp": (
                self.provider_timestamp.isoformat() if self.provider_timestamp else None
            ),
            "retrieved_at": self.retrieved_at.isoformat(),
            "delay_class": self.delay_class.value,
            "delay_note": self.delay_note,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "last": self.last,
            "previous_close": self.previous_close,
            "change": self.change,
            "change_percent": self.change_percent,
            "volume": self.volume,
            "turnover": self.turnover,
            "trades": self.trades,
            "vwap": self.vwap,
            "best_bid_price": self.best_bid_price,
            "best_bid_quantity": self.best_bid_quantity,
            "best_ask_price": self.best_ask_price,
            "best_ask_quantity": self.best_ask_quantity,
            "last_trade_quantity": self.last_trade_quantity,
            "currency": self.currency,
            "source_url": self.source_url,
            "source_reference": self.source_reference,
            "ingestion_run_id": self.ingestion_run_id,
            "raw_record_reference": self.raw_record_reference,
        }


@dataclass(frozen=True)
class SnapshotResult:
    """What one provider returned for one snapshot request."""

    provider: str
    status: ProviderStatus
    observations: tuple[MarketObservation, ...] = ()
    detail: str = ""
    source_url: str = ""
    attempts: int = 0
    http_status: int | None = None
    market_date: date | None = None
    delay_class: DelayClass = DelayClass.UNDATED

    @property
    def ok(self) -> bool:
        return self.status.usable

    @property
    def n(self) -> int:
        return len(self.observations)

    def for_symbol(self, canonical: str) -> MarketObservation | None:
        for observation in self.observations:
            if observation.canonical_symbol == canonical:
                return observation
        return None

    def summary(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "status": self.status.value,
            "observations": self.n,
            "detail": self.detail,
            "source_url": self.source_url,
            "attempts": self.attempts,
            "http_status": self.http_status,
            "market_date": self.market_date.isoformat() if self.market_date else None,
            "delay_class": self.delay_class.value,
        }


def field_availability(
    captured: dict[str, object],
    documented: tuple[str, ...],
) -> dict[str, Availability]:
    """Classify each documented field against what a response actually had.

    Guards the gap the brief names in §8: a provider's marketing page listing
    fifteen fields is not evidence that fifteen fields arrive.
    """
    out: dict[str, Availability] = {}
    for name in documented:
        if name in captured and captured[name] is not None:
            out[name] = Availability.ACTUALLY_CAPTURED
        else:
            out[name] = Availability.DOCUMENTED_BY_PROVIDER
    return out


@runtime_checkable
class MarketSnapshotProvider(Protocol):
    """A source that publishes the market's current traded state."""

    name: str

    @property
    def configured(self) -> bool: ...

    def fetch_snapshot(self) -> SnapshotResult: ...
