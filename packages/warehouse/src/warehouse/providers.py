"""Provider abstraction, and the official EGX BFF provider.

The shape is borrowed from `7ashraf/borsa` — a protocol, normalized response
models, symbol normalization, provider attribution, health checks. The
implementation is not: ADR 0039 records why borsa's catalogue (a stale
survivor-only scrape) and its fallback strategy (try candidate tickers until
one answers) are both unusable here.

**The EGX BFF has priority for EGX-native data.** It is the exchange's own
frontend service, so for listings, index history and investor flows it is not
one opinion among several — it is the source the others are derived from.
Yahoo, Alpha Vantage and Finnhub remain supplemental, and none of them is
allowed to be the canonical EGX price.

## On the transport, and what is not attempted

The frontend calls `/api/bff/egx/{endpoint}` with `x-egx-bff-request: 1`.
Requests from outside a browser context are rejected by EGX's F5 appliance —
sometimes as a TCP reset, sometimes as HTTP 200 carrying a "Request Rejected"
page with a support ID (`docs/EGX_DATA_DISCOVERY.md`).

This provider therefore **does not fetch by default**. It builds requests,
normalizes responses, and reports its own reachability honestly. Nothing here
spoofs a browser User-Agent, replays a captured session, or varies a request
to find one the appliance permits: ADR 0026 disqualified another package for
the first of those, and the rule cannot apply only to other people's code.

The working path is the one already used for the index history: the operator
obtains a response, and this normalizes it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Protocol, Sequence, runtime_checkable

BFF_PATH = "/api/bff/egx/{endpoint}"
BFF_HEADER = "x-egx-bff-request"

#: Headers the frontend sends. Recorded because they are part of the
#: documented request shape, not because varying them is a way in.
GET_HEADERS = {"Accept": "application/json", BFF_HEADER: "1"}
POST_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    BFF_HEADER: "1",
}


class Reachability(Enum):
    NOT_ATTEMPTED = "not_attempted"
    OK = "ok"
    BLOCKED = "blocked"
    """Rejected by the edge appliance. Retrying does not help and the fix is
    not technical."""

    ERROR = "error"


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    reachable: Reachability
    detail: str
    supports: tuple[str, ...] = ()

    def summary(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "reachable": self.reachable.value,
            "detail": self.detail,
            "supports": list(self.supports),
        }


@dataclass(frozen=True)
class SecurityRecord:
    """Canonical identity. ISIN first — a symbol is a provider's name for a
    security and changes; the identity does not."""

    isin: str | None
    canonical_symbol: str | None
    provider: str
    provider_symbol: str
    company_name: str | None = None
    company_name_ar: str | None = None
    sector: str | None = None
    currency: str | None = None
    market: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None

    def summary(self) -> dict[str, object]:
        return {
            "isin": self.isin,
            "canonical_symbol": self.canonical_symbol,
            "provider": self.provider,
            "provider_symbol": self.provider_symbol,
            "company_name": self.company_name,
            "company_name_ar": self.company_name_ar,
            "sector": self.sector,
            "currency": self.currency,
            "market": self.market,
            "valid_from": self.valid_from.isoformat() if self.valid_from else None,
            "valid_to": self.valid_to.isoformat() if self.valid_to else None,
        }


@runtime_checkable
class MarketDataProvider(Protocol):
    """What every provider must offer. Deliberately small.

    A provider that cannot do something returns an empty result with a
    reason, rather than raising or being absent from the protocol. That is
    what lets the registry treat a fully-featured vendor and a
    discovery-only service the same way.
    """

    name: str
    priority: int

    def health(self) -> ProviderHealth: ...

    def securities(self) -> Sequence[SecurityRecord]: ...


@dataclass
class EGXBFFProvider:
    """The Egyptian Exchange's own frontend service.

    Priority 0: for EGX-native data this is the source, not a source.
    """

    name: str = "egx_bff"
    priority: int = 0
    base_url: str = "https://www.egx.com.eg"
    allow_network: bool = False
    """Off by default. The appliance rejects non-browser clients, and a
    provider that retried anyway would be attempting to find a request shape
    it permits — which is the thing this project does not do."""

    #: Endpoints confirmed against the live frontend. Only confirmed ones:
    #: a name found by scanning a bundle is a string, not an endpoint.
    STATIC_ENDPOINTS: tuple[str, ...] = (
        "financial-statements-filter", "financial-statements-paged",
        "global-autocomplete", "global-search", "index-data",
        "investor-statistics", "market-status", "market-summaries",
        "market-watch", "news-detail", "news-search", "price-volume-points",
    )
    RUNTIME_ENDPOINTS: tuple[str, ...] = (
        "indices-summary", "index-since-inception", "egx30-weights",
        "egx30-usd-now", "gold-market-watch", "silver-market-watch",
    )

    def url(self, endpoint: str) -> str:
        return self.base_url + BFF_PATH.format(endpoint=endpoint)

    def endpoints(self) -> tuple[str, ...]:
        return tuple(sorted(self.STATIC_ENDPOINTS + self.RUNTIME_ENDPOINTS))

    def request_shape(self, endpoint: str, method: str = "GET") -> dict[str, object]:
        """The documented request, for a person to issue or a collector to
        replay. Building it is not making it."""
        return {
            "method": method.upper(),
            "url": self.url(endpoint),
            "headers": dict(POST_HEADERS if method.upper() == "POST" else GET_HEADERS),
        }

    def paged_body(self, page_number: int, page_size: int) -> dict[str, int]:
        """The POST body for paged endpoints.

        `pageNumber` and `pageSize` go in the **body**, not the query string —
        established against `index-since-inception`. See
        ``docs/EGX_PAGINATION.md`` for why the response's own `totalPages`
        must not be trusted.
        """
        return {"pageNumber": page_number, "pageSize": page_size}

    def health(self) -> ProviderHealth:
        if not self.allow_network:
            return ProviderHealth(
                provider=self.name,
                reachable=Reachability.NOT_ATTEMPTED,
                detail=(
                    "network disabled by default. EGX's edge appliance rejects "
                    "non-browser clients; responses are obtained by the operator "
                    "and normalized locally, as the index history was."
                ),
                supports=self.endpoints(),
            )
        return ProviderHealth(
            provider=self.name,
            reachable=Reachability.NOT_ATTEMPTED,
            detail=(
                "allow_network is set, but no fetch implementation is provided. "
                "Attempting request shapes until the appliance permits one is "
                "exactly what this project does not do (ADR 0026)."
            ),
            supports=self.endpoints(),
        )

    def securities(self) -> Sequence[SecurityRecord]:
        """Empty until a response is supplied. Never a guess."""
        return ()


@dataclass
class ProviderRegistry:
    """Providers in priority order, with EGX BFF first for EGX data."""

    providers: list[MarketDataProvider] = field(default_factory=list)

    def add(self, provider: MarketDataProvider) -> "ProviderRegistry":
        if any(p.name == provider.name for p in self.providers):
            raise ValueError(f"provider {provider.name!r} already registered")
        self.providers.append(provider)
        self.providers.sort(key=lambda p: (p.priority, p.name))
        return self

    def health(self) -> list[ProviderHealth]:
        return [p.health() for p in self.providers]


def default_registry() -> ProviderRegistry:
    return ProviderRegistry().add(EGXBFFProvider())
