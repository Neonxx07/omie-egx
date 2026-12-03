"""Which order-flow features the data can support — enforced, not just written down.

ATAS-style analysis (footprint, delta, imbalances, volume profile, absorption)
is built from **individual trades with their aggressor side** and from the
**order book**. Daily bars cannot produce any of it: a day's open, high, low,
close and volume do not say at what prices the volume traded, or who
initiated each trade. Inferring those from daily OHLCV would fabricate data,
so this module makes the dependency explicit and refuses features whose
fields no permitted source supplies.

Every source below was checked on 2026-10-17
(``docs/data-sources/mubasher-orderflow.md``). ``access`` records whether
OMIE may collect it, not just whether it exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__ = [
    "Access",
    "Feature",
    "FeatureUnavailable",
    "REQUIREMENTS",
    "SOURCES",
    "Source",
    "assess",
    "require",
]

# ---- fields ---------------------------------------------------------------
TRADE_PRICE = "trade_price"          # price of one execution
TRADE_SIZE = "trade_size"            # shares in one execution
TRADE_TIME = "trade_time"            # timestamp of one execution
AGGRESSOR_SIDE = "aggressor_side"    # buyer- or seller-initiated, as published
BOOK_LEVELS = "book_levels"          # Level-2 bids/asks with sizes, with updates
DAILY_CLOSE = "daily_close"
DAILY_VOLUME = "daily_volume"
DAILY_VALUE = "daily_value"
DAILY_HIGH_LOW = "daily_high_low"
DAILY_TRADE_COUNT = "daily_trade_count"
SHARE_FLOWS_BY_INVESTOR = "share_flows_by_investor"  # shares only, by nationality/type
LISTED_SHARES = "listed_shares"      # shares listed, per security (snapshot)


class Access(Enum):
    COLLECTABLE = "collectable"            # OMIE may collect it automatically
    PER_REQUEST = "per_request"            # research use, one question at a time
    VIEW_ONLY = "view_only"                # a person may view it; no export or API
    DISALLOWED = "disallowed"              # exists, but automated collection is not permitted
    LICENCE_NOT_HELD = "licence_not_held"  # offered under a paid licence OMIE does not hold
    UNVERIFIED = "unverified"              # claimed by the provider; schema/provenance not verified


@dataclass(frozen=True)
class Source:
    name: str
    fields: frozenset[str]
    access: Access
    evidence: str


SOURCES: tuple[Source, ...] = (
    Source("EGX BFF price-volume-points",
           frozenset({DAILY_CLOSE, DAILY_VOLUME}), Access.COLLECTABLE,
           "daily close + volume per security, 2005→; ADR 0046"),
    Source("EGX BFF market-watch",
           frozenset({DAILY_CLOSE, DAILY_VOLUME, DAILY_VALUE, DAILY_HIGH_LOW, DAILY_TRADE_COUNT}),
           Access.COLLECTABLE,
           "daily snapshot per security, captured from 2026-10-08 only; ADR 0046"),
    Source("EGX BFF investor-statistics",
           frozenset(), Access.COLLECTABLE,
           "buy/sell by investor type for shares + T-bills + bonds combined — "
           "carries no share-only flows (verified 2026-10-17)"),
    Source("ESTHMR investor_flows",
           frozenset({SHARE_FLOWS_BY_INVESTOR}), Access.PER_REQUEST,
           "share-only daily flows by nationality and type, ~31-60 sessions; "
           "research use, no bulk reproduction; NOT persisted by OMIE until "
           "ESTHMR's terms clearly permit that storage (owner decision 2026-10-17)"),
    Source("Mubasher public intraday chart file",
           frozenset(), Access.COLLECTABLE,
           "1 row = time, open, high, low, close, volume (bars, not trades), "
           "15-minute delayed"),
    Source("Mubasher Trade Egypt app",
           frozenset(), Access.VIEW_ONLY,
           "lists real-time data and 'market depth'; no Time & Sales, export or "
           "API listed; requires a brokerage account"),
    Source("EGX BFF stock-info",
           frozenset({LISTED_SHARES}), Access.COLLECTABLE,
           "per-security listing master (listed shares, listing date, P/E, "
           "yield), one session behind; daily from 2026-10-18; ADR 0046"),
    Source("EGID licensed feed",
           frozenset({BOOK_LEVELS, DAILY_CLOSE, DAILY_VOLUME}), Access.LICENCE_NOT_HELD,
           "EGX's own vendor; 'Level 2 ... full market depth (order book)'; trade-by-"
           "trade and aggressor side not stated; no public price (egidegypt.com, 2026-10-17)"),
    Source("EGX.news / RapidAPI 'EGX Live'",
           frozenset({TRADE_TIME, TRADE_PRICE, TRADE_SIZE, BOOK_LEVELS}), Access.UNVERIFIED,
           "claims 'execution prints' and 'Level 2 order book queues'; names no "
           "upstream or EGX/EGID licence; anonymous operator; API schema not "
           "readable; public sample is 1-minute bars (2026-10-17)"),
)


class Feature(Enum):
    VOLUME_PROFILE = "volume profile"
    POC = "point of control"
    VALUE_AREA = "value area (VAH/VAL)"
    FOOTPRINT = "footprint"
    DELTA = "delta (aggressor buy − sell volume)"
    IMBALANCE = "bid/ask imbalance"
    ABSORPTION = "absorption"
    EXHAUSTION = "exhaustion"
    DAILY_LIQUIDITY = "daily liquidity (Amihud, Roll, zero-trading days)"
    INVESTOR_FLOWS = "share flows by investor type (market level)"


_TRADES = frozenset({TRADE_TIME, TRADE_PRICE, TRADE_SIZE})
_SIDED_TRADES = _TRADES | {AGGRESSOR_SIDE}

#: The fields each feature needs, and nothing weaker. Volume profile needs
#: execution prices and sizes: a bar's volume cannot be placed at prices
#: without assuming how it was distributed.
REQUIREMENTS: dict[Feature, frozenset[str]] = {
    Feature.VOLUME_PROFILE: _TRADES,
    Feature.POC: _TRADES,
    Feature.VALUE_AREA: _TRADES,
    Feature.FOOTPRINT: _SIDED_TRADES,
    Feature.DELTA: _SIDED_TRADES,
    Feature.IMBALANCE: _SIDED_TRADES,
    Feature.ABSORPTION: _SIDED_TRADES | {BOOK_LEVELS},
    # Exhaustion is read from the footprint alone (thin aggressive volume at a
    # bar's extreme); absorption needs the book to know what was displayed.
    Feature.EXHAUSTION: _SIDED_TRADES,
    Feature.DAILY_LIQUIDITY: frozenset({DAILY_CLOSE, DAILY_VOLUME}),
    Feature.INVESTOR_FLOWS: frozenset({SHARE_FLOWS_BY_INVESTOR}),
}

_USABLE = (Access.COLLECTABLE, Access.PER_REQUEST)


@dataclass(frozen=True)
class Assessment:
    feature: Feature
    available: bool
    source: str | None
    missing: frozenset[str]

    def summary(self) -> dict[str, object]:
        return {"feature": self.feature.value, "available": self.available,
                "source": self.source, "missing": sorted(self.missing)}


class FeatureUnavailable(RuntimeError):
    """The data a feature needs is not supplied by any permitted source."""


def assess(sources: tuple[Source, ...] = SOURCES) -> list[Assessment]:
    """For every feature: is one permitted source complete for it, and if
    not, which fields does even the closest source lack?"""
    out: list[Assessment] = []
    for feature, needed in REQUIREMENTS.items():
        usable = [s for s in sources if s.access in _USABLE]
        complete = next((s for s in usable if needed <= s.fields), None)
        if complete:
            out.append(Assessment(feature, True, complete.name, frozenset()))
            continue
        closest = min(usable, key=lambda s: len(needed - s.fields), default=None)
        missing = needed - (closest.fields if closest else frozenset())
        out.append(Assessment(feature, False, None, frozenset(missing)))
    return out


def require(feature: Feature, sources: tuple[Source, ...] = SOURCES) -> str:
    """The name of a permitted source for ``feature``, or raise saying why not."""
    for a in assess(sources):
        if a.feature is feature:
            if a.available and a.source:
                return a.source
            raise FeatureUnavailable(
                f"{feature.value} needs {sorted(REQUIREMENTS[feature])}; no permitted "
                f"source supplies {sorted(a.missing)}. Not inferred from daily bars."
            )
    raise KeyError(feature)
