"""Exact order-flow measures from individual trades — never from bars.

Volume profile, point of control, value area, footprint, delta, diagonal
imbalances, exhaustion and absorption, computed from a ``TradeTape`` (and, for
absorption, a sequence of ``BookSnapshot``).

**No real data reaches these functions without a permitted source.** A tape
is built either from a ``capability.Source`` that OMIE may use and that
carries the fields the measure needs, or as an explicitly synthetic tape for
tests. As of 2026-10-17 no permitted source carries trades, so every real
tape raises ``FeatureUnavailable`` at construction: nothing here is a stand-in
for data OMIE does not have. Results from a synthetic tape say so in their
``provenance``.

**No inference.** A trade without a published aggressor side is not assigned
one (no tick rule, no Lee–Ready): sided measures raise ``MissingAggressor``.
Prices are placed on the tick grid; a price off the grid raises rather than
being rounded into a neighbouring level.

Definitions that have no single industry standard are stated in each
function's docstring and parameterised, so a result can always be reproduced
from its inputs.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from microstructure.capability import (
    AGGRESSOR_SIDE,
    BOOK_LEVELS,
    REQUIREMENTS,
    Access,
    Feature,
    FeatureUnavailable,
    Source,
)

__all__ = [
    "Aggressor",
    "BookSnapshot",
    "BookTape",
    "FootprintBar",
    "Imbalance",
    "MissingAggressor",
    "SYNTHETIC",
    "Trade",
    "TradeTape",
    "absorption",
    "cumulative_delta",
    "diagonal_imbalances",
    "exhaustion",
    "footprint",
    "point_of_control",
    "value_area",
    "volume_profile",
]

#: Provenance label carried by every result computed from a synthetic tape.
SYNTHETIC = "SYNTHETIC — test only, not market data"

_USABLE = (Access.COLLECTABLE, Access.PER_REQUEST)


class Aggressor(Enum):
    BUY = "buy"    # buyer-initiated: lifted the offer
    SELL = "sell"  # seller-initiated: hit the bid


class MissingAggressor(ValueError):
    """A sided measure was asked of trades whose aggressor side is unknown."""


@dataclass(frozen=True)
class Trade:
    time: datetime
    price: float
    size: int
    aggressor: Aggressor | None = None


@dataclass(frozen=True)
class BookSnapshot:
    """Displayed depth at one instant: (price, size) per level, best first."""

    time: datetime
    bids: tuple[tuple[float, int], ...]
    asks: tuple[tuple[float, int], ...]


@dataclass(frozen=True)
class BookTape:
    """Depth snapshots plus where they came from; gated like ``TradeTape``."""

    snapshots: tuple[BookSnapshot, ...]
    provenance: str

    @classmethod
    def from_source(cls, source: Source, snapshots: Iterable[BookSnapshot]) -> BookTape:
        if source.access not in _USABLE:
            raise FeatureUnavailable(
                f"{source.name} is {source.access.value}: OMIE may not use its depth")
        if BOOK_LEVELS not in source.fields:
            raise FeatureUnavailable(f"{source.name} publishes no order book")
        return cls(tuple(sorted(snapshots, key=lambda s: s.time)), source.name)

    @classmethod
    def synthetic(cls, snapshots: Iterable[BookSnapshot]) -> BookTape:
        return cls(tuple(sorted(snapshots, key=lambda s: s.time)), SYNTHETIC)


@dataclass(frozen=True)
class TradeTape:
    """Trades plus where they came from. Construct with ``from_source`` or
    ``synthetic``; the bare constructor is for those two only."""

    trades: tuple[Trade, ...]
    tick: float
    provenance: str
    sided: bool

    @classmethod
    def from_source(cls, source: Source, trades: Iterable[Trade], tick: float,
                    feature: Feature = Feature.VOLUME_PROFILE) -> TradeTape:
        """Admit real trades only from a permitted source with the fields
        ``feature`` needs. Raises ``FeatureUnavailable`` otherwise."""
        needed = REQUIREMENTS[feature] - {BOOK_LEVELS}
        if source.access not in _USABLE:
            raise FeatureUnavailable(
                f"{source.name} is {source.access.value}: OMIE may not use it for {feature.value}")
        missing = needed - source.fields
        if missing:
            raise FeatureUnavailable(
                f"{source.name} lacks {sorted(missing)} for {feature.value}. "
                "Not inferred from bars.")
        return cls._build(trades, tick, source.name, AGGRESSOR_SIDE in source.fields)

    @classmethod
    def synthetic(cls, trades: Iterable[Trade], tick: float) -> TradeTape:
        return cls._build(trades, tick, SYNTHETIC, sided=True)

    @classmethod
    def _build(cls, trades: Iterable[Trade], tick: float, provenance: str,
               sided: bool) -> TradeTape:
        if tick <= 0:
            raise ValueError("tick must be positive")
        ordered = tuple(sorted(trades, key=lambda t: t.time))
        for t in ordered:
            if t.size <= 0 or t.price <= 0:
                raise ValueError(f"trade with non-positive price or size: {t}")
            _level(t.price, tick)  # validates the grid
        return cls(ordered, tick, provenance, sided)


def _level(price: float, tick: float) -> int:
    """Integer tick index of ``price``; raises if it is off the grid."""
    steps = price / tick
    index = round(steps)
    if abs(steps - index) > 1e-6:
        raise ValueError(f"price {price} is not on the {tick} tick grid")
    return index


def _price(index: int, tick: float) -> float:
    return round(index * tick, 10)


def _sided(tape: TradeTape) -> None:
    if not tape.sided:
        raise MissingAggressor(f"{tape.provenance} publishes no aggressor side")
    unknown = sum(1 for t in tape.trades if t.aggressor is None)
    if unknown:
        raise MissingAggressor(
            f"{unknown} trade(s) have no aggressor side; none is inferred")


# ---------------------------------------------------------------- profile

def volume_profile(tape: TradeTape) -> dict[float, int]:
    """Shares traded at each price, ascending by price."""
    by_level: dict[int, int] = {}
    for t in tape.trades:
        k = _level(t.price, tape.tick)
        by_level[k] = by_level.get(k, 0) + t.size
    return {_price(k, tape.tick): by_level[k] for k in sorted(by_level)}


def point_of_control(profile: dict[float, int]) -> float:
    """The price with the most volume.

    Ties: the tied price nearest the middle of the profile's price range;
    if still tied, the lower price. Stated because tie rules differ between
    platforms.
    """
    if not profile:
        raise ValueError("empty profile")
    top = max(profile.values())
    tied = [p for p, v in profile.items() if v == top]
    middle = (min(profile) + max(profile)) / 2
    return min(tied, key=lambda p: (abs(p - middle), p))


def value_area(profile: dict[float, int], share: float = 0.70) -> tuple[float, float]:
    """(VAL, VAH): the price range around the POC holding ``share`` of volume.

    One price level at a time from the POC: add whichever neighbour (next
    level above or below the current area) has more volume; on a tie, add
    the one above. Levels with no trades inside the range count as zero.
    """
    if not 0 < share <= 1:
        raise ValueError("share must be in (0, 1]")
    prices = sorted(profile)
    total = sum(profile.values())
    i = j = prices.index(point_of_control(profile))
    covered = profile[prices[i]]
    while covered < share * total and (i > 0 or j < len(prices) - 1):
        below = profile[prices[i - 1]] if i > 0 else -1
        above = profile[prices[j + 1]] if j < len(prices) - 1 else -1
        if above >= below:
            j += 1
            covered += profile[prices[j]]
        else:
            i -= 1
            covered += profile[prices[i]]
    return prices[i], prices[j]


# ---------------------------------------------------------------- footprint

@dataclass
class FootprintBar:
    start: datetime
    #: price -> (seller-initiated shares, buyer-initiated shares)
    levels: dict[float, tuple[int, int]] = field(default_factory=dict)
    provenance: str = ""

    @property
    def delta(self) -> int:
        """Buyer-initiated minus seller-initiated shares."""
        return sum(buy - sell for sell, buy in self.levels.values())

    @property
    def volume(self) -> int:
        return sum(sell + buy for sell, buy in self.levels.values())

    @property
    def high(self) -> float:
        return max(self.levels)

    @property
    def low(self) -> float:
        return min(self.levels)


def footprint(tape: TradeTape, bar: timedelta) -> list[FootprintBar]:
    """Bars of length ``bar`` (aligned to midnight of each trade's own date and
    clock, so the tape's timezone is the bars' timezone), each splitting the
    volume at every price into seller- and buyer-initiated shares."""
    _sided(tape)
    if bar <= timedelta(0):
        raise ValueError("bar must be positive")
    bars: dict[datetime, dict[int, list[int]]] = {}
    for t in tape.trades:
        midnight = t.time.replace(hour=0, minute=0, second=0, microsecond=0)
        start = midnight + ((t.time - midnight) // bar) * bar
        cell = bars.setdefault(start, {}).setdefault(_level(t.price, tape.tick), [0, 0])
        cell[0 if t.aggressor is Aggressor.SELL else 1] += t.size
    return [
        FootprintBar(start, {_price(k, tape.tick): (v[0], v[1]) for k, v in sorted(levels.items())},
                     tape.provenance)
        for start, levels in sorted(bars.items())
    ]


def cumulative_delta(bars: Sequence[FootprintBar]) -> list[int]:
    out, running = [], 0
    for b in bars:
        running += b.delta
        out.append(running)
    return out


@dataclass(frozen=True)
class Imbalance:
    price: float
    side: Aggressor
    aggressive: int   # buyer-initiated at price (BUY) / seller-initiated at price (SELL)
    opposite: int     # seller-initiated one tick below (BUY) / buyer-initiated one tick above (SELL)


def diagonal_imbalances(bar: FootprintBar, tick: float, ratio: float = 3.0,
                        min_volume: int = 1) -> list[Imbalance]:
    """Diagonal bid/ask imbalances, as footprint charts draw them.

    Buy imbalance at price p: buyer-initiated volume at p ≥ ``ratio`` × the
    seller-initiated volume at p − 1 tick. Sell imbalance at p:
    seller-initiated volume at p ≥ ``ratio`` × buyer-initiated at p + 1 tick.
    The aggressive side must reach ``min_volume``; an opposite of zero then
    counts as an imbalance.
    """
    if ratio <= 0:
        raise ValueError("ratio must be positive")
    levels = {_level(p, tick): v for p, v in bar.levels.items()}
    out: list[Imbalance] = []
    for k in sorted(levels):
        sell, buy = levels[k]
        below_sell = levels.get(k - 1, (0, 0))[0]
        above_buy = levels.get(k + 1, (0, 0))[1]
        if buy >= min_volume and buy >= ratio * below_sell:
            out.append(Imbalance(_price(k, tick), Aggressor.BUY, buy, below_sell))
        if sell >= min_volume and sell >= ratio * above_buy:
            out.append(Imbalance(_price(k, tick), Aggressor.SELL, sell, above_buy))
    return out


def exhaustion(bar: FootprintBar, fraction: float = 0.1,
               min_levels: int = 3) -> list[tuple[Aggressor, float]]:
    """Thin aggressive volume at a bar's extreme.

    Buying exhaustion at the high: buyer-initiated shares at the high are
    ≤ ``fraction`` × the bar's largest buyer-initiated level. Selling
    exhaustion at the low, symmetrically. Bars spanning fewer than
    ``min_levels`` prices are not judged.
    """
    if len(bar.levels) < min_levels:
        return []
    out: list[tuple[Aggressor, float]] = []
    max_buy = max(b for _, b in bar.levels.values())
    max_sell = max(s for s, _ in bar.levels.values())
    if max_buy and bar.levels[bar.high][1] <= fraction * max_buy:
        out.append((Aggressor.BUY, bar.high))
    if max_sell and bar.levels[bar.low][0] <= fraction * max_sell:
        out.append((Aggressor.SELL, bar.low))
    return out


# ---------------------------------------------------------------- absorption

@dataclass(frozen=True)
class Absorption:
    time: datetime
    price: float
    side: Aggressor      # the aggressor that was absorbed
    traded: int          # aggressive shares executed at the level
    displayed: int       # shares displayed at the level at the interval's start
    provenance: str


def absorption(tape: TradeTape, book: BookTape,
               multiple: float = 1.0) -> list[Absorption]:
    """A best level that traded more than it displayed, and still held.

    Between consecutive snapshots t0 and t1: if buyer-initiated volume at
    t0's best ask exceeds ``multiple`` × the size displayed there at t0, and
    t1's best ask is still at or below that price, sellers absorbed the
    buying (the level was replenished or hidden size was present). The bid
    side is symmetric. Synthetic and real inputs never mix.
    """
    _sided(tape)
    if (tape.provenance == SYNTHETIC) != (book.provenance == SYNTHETIC):
        raise ValueError("synthetic and real inputs cannot be combined")
    snaps = book.snapshots
    out: list[Absorption] = []
    trades = list(tape.trades)
    for t0, t1 in zip(snaps, snaps[1:]):
        window = [t for t in trades if t0.time <= t.time < t1.time]
        for side, levels0, levels1 in ((Aggressor.BUY, t0.asks, t1.asks),
                                       (Aggressor.SELL, t0.bids, t1.bids)):
            if not levels0 or not levels1:
                continue
            price, shown = levels0[0]
            k = _level(price, tape.tick)
            traded = sum(t.size for t in window
                         if t.aggressor is side and _level(t.price, tape.tick) == k)
            held = (_level(levels1[0][0], tape.tick) <= k if side is Aggressor.BUY
                    else _level(levels1[0][0], tape.tick) >= k)
            if traded > multiple * shown and held:
                origin = (tape.provenance if tape.provenance == book.provenance
                          else f"{tape.provenance} + {book.provenance}")
                out.append(Absorption(t0.time, price, side, traded, shown, origin))
    return out
