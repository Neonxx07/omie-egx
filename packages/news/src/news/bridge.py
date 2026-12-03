"""From read items to ``eventstudy.events.Event`` — only after validation.

An item becomes an event only when its ``event_type`` claim is ``accepted``
and it names exactly one security through an accepted ISIN (or is
market-wide: a rate decision, a CPI release, a fuel-price change). Anything
ambiguous is returned with the reason, never forced into an event.

**Which time is ``Event.timestamp``.** ``published_at`` when the source is
authoritative *and* the timestamp parsed with a known offset — then it is
when the market could know. Otherwise ``first_seen_at``, OMIE's own
knowledge time, which cannot look ahead. The basis is recorded, with
``first_seen_at``, ``event_at`` and ``effective_at`` (from dated claims with a
role), all in ``metadata``.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.types import EntityRef
from eventstudy.events import Event

from news.model import Claim, ClaimStatus, NewsItem, NewsSource
from news.reader import Gazetteer

__all__ = ["MARKET_WIDE", "Bridged", "to_event"]

MARKET_WIDE = frozenset({"rate_decision", "cpi_release", "fuel_price_change"})
#: Claims kept for research, but not equity events for the event engine.
NOT_EQUITY = frozenset({"bond_coupon"})
SCHEDULED = frozenset({"rate_decision", "cpi_release", "financial_results"})


@dataclass(frozen=True)
class Bridged:
    event: Event | None
    reason: str


def _accepted(claims: list[Claim], fld: str) -> list[Claim]:
    return [c for c in claims if c.field == fld and c.status is ClaimStatus.ACCEPTED]


def to_event(item: NewsItem, claims: list[Claim], source: NewsSource,
             gazetteer: Gazetteer, *, cluster_keys: tuple[str, ...] = ()) -> Bridged:
    types = _accepted(claims, "event_type")
    if len(types) != 1:
        ambiguous = [c for c in claims if c.field == "event_type" and c.status is ClaimStatus.AMBIGUOUS]
        return Bridged(None, "event type ambiguous" if ambiguous else "no accepted event type")
    etype = str(types[0].value)

    if etype in NOT_EQUITY:
        return Bridged(None, f"{etype} is not an equity event")
    isins = sorted({str(c.value) for c in _accepted(claims, "isin")})
    entity: EntityRef | None = None
    if etype not in MARKET_WIDE:
        if len(isins) != 1:
            return Bridged(None, f"needs exactly one accepted ISIN, found {len(isins)}")
        issuer = gazetteer.by_isin.get(isins[0])
        if issuer is None:
            return Bridged(None, "ISIN not in the equity listing master")
        entity = EntityRef(ticker=issuer.ticker, venue="EGX")

    verified = source.authoritative and item.published_at is not None
    timestamp = item.published_at if verified and item.published_at else item.first_seen_at
    dated = {c.role: c.value for c in _accepted(claims, "date") if c.role}
    return Bridged(Event(
        event_id=f"news:{item.key}:v{item.version}",
        event_type=etype,
        timestamp=timestamp,
        scheduled=etype in SCHEDULED,
        entity=entity,
        metadata={
            "timestamp_basis": ("published_at (authoritative source, stated time)" if verified
                                else "first_seen_at (OMIE knowledge time)"),
            "published_at": item.published_at.isoformat() if item.published_at else None,
            "timezone_basis": item.timezone_basis,
            "first_seen_at": item.first_seen_at.isoformat(),
            "event_at": dated.get("event"),
            "effective_at": dated.get("effective"),
            "isin": isins[0] if isins else None,
            "source": item.source, "url": item.url, "content_sha256": item.content_sha256,
            "item_version": item.version, "cluster": list(cluster_keys),
            "statement_kind": str(types[0].kind.value),
        },
    ), "ok")
