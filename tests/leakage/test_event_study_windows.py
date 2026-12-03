"""Leakage coverage for the event study's estimation and event windows.

An event study is the most attractive place in this system for look-ahead to
hide. The estimation window sits before the event, so it *looks* safe by
construction — but it is fitted at some ``asof``, and if that fit could see
prices published later than ``asof`` the resulting beta would encode the
future and every abnormal return computed from it would be contaminated.

The attack here is the one that matters: run a study, then add data that was
not public at ``asof``, and require the answer not to move by a single bit.
"""

from datetime import date, datetime, time, timedelta

import pytest

from core.domain import Bar
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from eventstudy.engine import NoUsableEvents, run_event_study
from eventstudy.events import BetaMethod, Event, EventStudyConfig

BENCHMARK = EntityRef(ticker="EGX30", venue="EGX")
SECURITY = EntityRef(ticker="COMI", venue="EGX")
EGX_WEEKDAYS = frozenset({6, 0, 1, 2, 3})

CONFIG = EventStudyConfig(
    estimation_start=-120,
    estimation_end=-21,
    event_start=-2,
    event_end=5,
    beta_method=BetaMethod.DIMSON,
    min_estimation_observations=30,
)


def trading_days(start: date, count: int) -> list[date]:
    days: list[date] = []
    day = start
    while len(days) < count:
        if day.weekday() in EGX_WEEKDAYS:
            days.append(day)
        day += timedelta(days=1)
    return days


def bar(entity: EntityRef, day: date, close: float, knowledge: date | None = None) -> Bar:
    return Bar(
        entity=entity,
        effective_date=day,
        knowledge_date=knowledge or day,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=50_000,
        currency=Currency.EGP,
        halt_flag=False,
        limit_hit=False,
        source="TEST",
    )


DAYS = trading_days(date(2024, 1, 1), 200)
EVENT_INDEX = 150
EVENT_DAY = DAYS[EVENT_INDEX]


def seeded_store() -> BitemporalStore:
    store = BitemporalStore()
    store.seed_bars([bar(BENCHMARK, day, 1000.0 * (1.0 + 0.001 * i)) for i, day in enumerate(DAYS)])
    store.seed_bars([bar(SECURITY, day, 50.0 * (1.0 + 0.0012 * i)) for i, day in enumerate(DAYS)])
    return store


def one_event() -> list[Event]:
    return [
        Event(
            event_id="E1",
            event_type="regular_dividend",
            timestamp=datetime.combine(EVENT_DAY, time(11, 0)),
            scheduled=True,
            entity=SECURITY,
        )
    ]


ASOF = DAYS[EVENT_INDEX + 5]


def test_adding_data_published_after_asof_does_not_move_the_result() -> None:
    """The core leakage assertion, end to end: identical to the bit."""
    store = seeded_store()
    baseline = run_event_study(store, one_event(), BENCHMARK, ASOF, CONFIG)

    # Plant prices that were not public at ASOF: later sessions, and a
    # revision-shaped bar for a day already inside the estimation window.
    store.seed_bars(
        [bar(BENCHMARK, DAYS[EVENT_INDEX + 6 + i], 9_999.0) for i in range(10)]
        + [bar(SECURITY, DAYS[EVENT_INDEX + 6 + i], 9_999.0) for i in range(10)]
        + [bar(SECURITY, DAYS[EVENT_INDEX - 50], 9_999.0, knowledge=DAYS[EVENT_INDEX + 8])]
    )

    after = run_event_study(store, one_event(), BENCHMARK, ASOF, CONFIG)

    assert after.caar == baseline.caar
    assert after.n_events == baseline.n_events
    assert after.per_event[0].model.beta == baseline.per_event[0].model.beta
    assert after.per_event[0].model.alpha == baseline.per_event[0].model.alpha


def test_estimation_window_beta_ignores_a_later_published_revision() -> None:
    """A revision to a bar *inside* the estimation window, published after
    ``asof``, must not reach the regression. If it did, the fitted beta
    would encode information the market did not have."""
    store = seeded_store()
    baseline = run_event_study(store, one_event(), BENCHMARK, ASOF, CONFIG)

    store.seed_bars(
        [bar(SECURITY, DAYS[EVENT_INDEX - 60], 1.0, knowledge=DAYS[EVENT_INDEX + 9])]
    )
    after = run_event_study(store, one_event(), BENCHMARK, ASOF, CONFIG)

    assert after.per_event[0].model.beta == baseline.per_event[0].model.beta

    # Once that revision *is* public, the beta is allowed to change --
    # otherwise the filter would be ignoring data rather than time-gating it.
    later = run_event_study(store, one_event(), BENCHMARK, DAYS[EVENT_INDEX + 12], CONFIG)
    assert later.per_event[0].model.beta != baseline.per_event[0].model.beta


def test_an_event_window_that_has_not_finished_is_refused_not_truncated() -> None:
    """At an ``asof`` before t+5, the window is incomplete. Reporting a
    shortened CAR beside complete ones would silently mix window lengths."""
    store = seeded_store()
    too_early = DAYS[EVENT_INDEX + 2]

    with pytest.raises(NoUsableEvents) as excinfo:
        run_event_study(store, one_event(), BENCHMARK, too_early, CONFIG)

    assert any("event window" in exclusion.reason for exclusion in excinfo.value.excluded)


def test_no_bar_used_anywhere_has_a_knowledge_date_after_asof() -> None:
    """Belt and braces: inspect what the store hands back at ``asof`` and
    confirm the invariant directly, not only through the engine's output."""
    store = seeded_store()
    store.seed_bars([bar(SECURITY, DAYS[EVENT_INDEX - 40], 7.0, knowledge=DAYS[EVENT_INDEX + 9])])

    for entity in (SECURITY, BENCHMARK):
        for visible in store.bars_asof(entity, asof=ASOF):
            assert visible.knowledge_date <= ASOF


def test_a_future_event_cannot_be_studied() -> None:
    """An event whose t=0 lies beyond the data has no windows at all."""
    store = seeded_store()
    future = [
        Event(
            event_id="FUTURE",
            event_type="regular_dividend",
            timestamp=datetime.combine(DAYS[-1] + timedelta(days=30), time(11, 0)),
            scheduled=True,
            entity=SECURITY,
        )
    ]

    with pytest.raises(NoUsableEvents):
        run_event_study(store, future, BENCHMARK, ASOF, CONFIG)


def test_estimation_window_never_overlaps_the_event_window() -> None:
    """Configuration-level guard: fitting the normal-return model on the
    event it is meant to measure would absorb the effect into alpha."""
    with pytest.raises(ValueError, match="estimation window must end before"):
        EventStudyConfig(estimation_start=-100, estimation_end=-5, event_start=-10, event_end=10)
