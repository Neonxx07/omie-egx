"""Synthetic worlds with known answers.

An event study can only be verified against data whose true abnormal return
is known by construction. These builders plant an effect of a stated size on
a stated day, so a test can assert the engine recovers it — the
"reproduces a known result" criterion in ``docs/BRIEF.md`` §9.
"""

from datetime import date, datetime, time, timedelta

import numpy as np

from core.domain import Bar
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from eventstudy.events import Event

BENCHMARK = EntityRef(ticker="EGX30", venue="EGX")

# EGX trades Sunday-Thursday. weekday(): Mon=0 .. Sun=6.
EGX_WEEKDAYS = frozenset({6, 0, 1, 2, 3})


def egx_trading_days(start: date, count: int) -> list[date]:
    days: list[date] = []
    day = start
    while len(days) < count:
        if day.weekday() in EGX_WEEKDAYS:
            days.append(day)
        day += timedelta(days=1)
    return days


def make_bar(entity: EntityRef, day: date, close: float, volume: int = 100_000) -> Bar:
    return Bar(
        entity=entity,
        effective_date=day,
        knowledge_date=day,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=volume,
        currency=Currency.EGP,
        halt_flag=False,
        limit_hit=False,
        source="TEST",
    )


class SyntheticMarket:
    """A market, some securities, and a planted event effect."""

    def __init__(
        self,
        n_days: int = 400,
        n_securities: int = 20,
        beta: float = 1.2,
        planted_effect: float = 0.05,
        event_offset: int = 320,
        seed: int = 20260416,
        trade_probability: float = 1.0,
        idiosyncratic_vol: float = 0.01,
        market_drift_from_offset: int | None = None,
        market_drift_per_day: float = 0.0,
    ) -> None:
        """``market_drift_from_offset`` starts a steady market trend at that
        index, leaving the estimation window flat. That separates the two
        periods cleanly: the estimation-window mean carries no drift, so
        whatever a specification fails to remove during the event window
        shows up undiluted in the CAAR."""
        self.rng = np.random.default_rng(seed)
        self.days = egx_trading_days(date(2023, 1, 1), n_days)
        self.beta = beta
        self.planted_effect = planted_effect
        self.event_day = self.days[event_offset]
        self.securities = [EntityRef(ticker=f"SEC{i:02d}", venue="EGX") for i in range(n_securities)]

        market_returns = self.rng.normal(0.0002, 0.009, size=n_days)
        market_returns[0] = 0.0
        if market_drift_from_offset is not None:
            market_returns[market_drift_from_offset:] += market_drift_per_day
        self.market_drift_per_day = market_drift_per_day
        self.market_returns = market_returns
        self.market_prices = 1000.0 * np.cumprod(1.0 + market_returns)

        self.security_prices: dict[str, np.ndarray] = {}
        self.security_traded: dict[str, list[bool]] = {}
        for security in self.securities:
            idiosyncratic = self.rng.normal(0.0, idiosyncratic_vol, size=n_days)
            returns = beta * market_returns + idiosyncratic
            returns[0] = 0.0
            # The planted effect: one extra abnormal return on the event day.
            returns[event_offset] += planted_effect
            self.security_prices[security.ticker] = 50.0 * np.cumprod(1.0 + returns)
            self.security_traded[security.ticker] = [
                True if trade_probability >= 1.0 else bool(self.rng.random() < trade_probability)
                for _ in range(n_days)
            ]
            # The event day itself must trade, or there is nothing to measure.
            self.security_traded[security.ticker][event_offset] = True

    def store(self, knowledge_date_shift: int = 0) -> BitemporalStore:
        store = BitemporalStore()
        store.seed_bars(
            [
                make_bar(BENCHMARK, day, float(self.market_prices[i]))
                for i, day in enumerate(self.days)
            ]
        )
        for security in self.securities:
            prices = self.security_prices[security.ticker]
            traded = self.security_traded[security.ticker]
            store.seed_bars(
                [
                    make_bar(security, day, float(prices[i]))
                    for i, day in enumerate(self.days)
                    if traded[i]
                ]
            )
        return store

    def events(self, event_type: str = "regular_dividend", hour: int = 11) -> list[Event]:
        return [
            Event(
                event_id=f"E{i:03d}",
                event_type=event_type,
                timestamp=datetime.combine(self.event_day, time(hour, 0)),
                scheduled=True,
                entity=security,
            )
            for i, security in enumerate(self.securities)
        ]

    def staggered_events(self, spread: int = 3, event_type: str = "regular_dividend") -> list[Event]:
        """Events on nearby but different days, closer to reality than a
        single shared date (which makes CARs cross-sectionally dependent)."""
        events: list[Event] = []
        for i, security in enumerate(self.securities):
            offset = self.days.index(self.event_day) + (i % spread) - spread // 2
            events.append(
                Event(
                    event_id=f"E{i:03d}",
                    event_type=event_type,
                    timestamp=datetime.combine(self.days[offset], time(11, 0)),
                    scheduled=True,
                    entity=security,
                )
            )
        return events
