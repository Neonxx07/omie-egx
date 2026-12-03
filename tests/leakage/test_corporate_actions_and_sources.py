"""Leakage coverage for corporate actions, adjustment and multi-source data.

Corporate actions open a leakage channel the price tables do not. A split
ratio is *known* on its effective date but an adjusted price series built
with it reaches backwards: every historical price is restated. If the
adjustment used an action that was not yet public, the whole pre-event
series would silently encode the future.

Multi-source ingestion opens a second channel: a value that only one vendor
has must not appear in a query positioned before that vendor was consulted.
"""

from datetime import date, datetime, timedelta

from hypothesis import example, given, settings
from hypothesis import strategies as st

from core.domain import Bar, CorporateAction, CorporateActionType
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from egxdata.adjustment import AdjustmentStatus, verify_adjustment

COMI = EntityRef(ticker="COMI", venue="EGX")

_DATE_MIN = date(2015, 1, 1)
_DATE_MAX = date(2027, 1, 1)
dates_st = st.dates(min_value=_DATE_MIN, max_value=_DATE_MAX)
offsets_st = st.one_of(
    st.integers(min_value=-3, max_value=3),
    st.integers(min_value=-2000, max_value=2000),
)


def bar(day: date, close: float, source_known: date | None = None) -> Bar:
    return Bar(
        entity=COMI,
        effective_date=day,
        knowledge_date=source_known or day,
        open=close, high=close, low=close, close=close,
        volume=1000, currency=Currency.EGP, halt_flag=False, limit_hit=False, source="TEST",
    )


def split(effective: date, ratio: float, known: datetime | None = None) -> CorporateAction:
    return CorporateAction(
        entity=COMI,
        action_type=CorporateActionType.STOCK_SPLIT,
        effective_date=effective,
        knowledge_date=known or datetime.combine(effective, datetime.min.time()),
        source="YAHOO",
        ratio_or_amount=ratio,
    )


# ---- corporate actions obey the asof filter ---------------------------


@given(effective_date=dates_st, announce_lag=st.integers(min_value=0, max_value=45), asof_offset=offsets_st)
@example(effective_date=date(2025, 12, 17), announce_lag=0, asof_offset=0)
@example(effective_date=date(2025, 12, 17), announce_lag=0, asof_offset=-1)
@settings(max_examples=250)
def test_a_corporate_action_is_invisible_before_its_knowledge_date(
    effective_date: date, announce_lag: int, asof_offset: int
) -> None:
    known = datetime.combine(effective_date, datetime.min.time()) + timedelta(days=announce_lag)
    asof = known + timedelta(days=asof_offset)

    store = BitemporalStore()
    store.seed_corporate_actions([split(effective_date, 1.1, known=known)])

    visible = store.corporate_actions_asof(COMI, asof=asof)

    assert all(a.knowledge_date <= asof for a in visible)
    assert (len(visible) == 1) == (known <= asof)


def test_a_later_announced_action_cannot_retroactively_adjust_earlier_prices() -> None:
    """The channel that makes corporate actions different from prices: an
    adjustment reaches *backwards* through the whole series. If a
    not-yet-public action were used, every historical price would encode it.
    """
    store = BitemporalStore()
    # SYNTHETIC closes with the real event's shape: the 1.1 factor's drop
    # plus a small genuine move on the ex-date.
    store.seed_bars([bar(date(2025, 12, 16), 110.00), bar(date(2025, 12, 17), 97.00)])
    store.seed_corporate_actions(
        [split(date(2025, 12, 17), 1.1, known=datetime(2025, 12, 17))]
    )

    before = store.corporate_actions_asof(COMI, asof=datetime(2025, 12, 16, 23, 59))
    on_the_day = store.corporate_actions_asof(COMI, asof=datetime(2025, 12, 17))

    assert before == [], "the action must not be usable for adjustment before it was known"
    assert len(on_the_day) == 1

    # An adjustment built from what was visible the day before sees no
    # action, so the raw jump is still present and still detectable.
    report = verify_adjustment(store.bars_asof(COMI, asof=date(2025, 12, 17)), before)
    assert report.checks == []


def test_adjustment_verification_only_sees_actions_visible_at_asof() -> None:
    """A verifier fed future actions would report a series as correctly
    adjusted when, at that moment, nobody could have adjusted it."""
    store = BitemporalStore()
    store.seed_bars([bar(date(2025, 6, 2), 100.0), bar(date(2025, 6, 3), 50.0)])
    store.seed_corporate_actions(
        [split(date(2025, 6, 3), 2.0, known=datetime(2025, 8, 1))]
    )

    early = verify_adjustment(
        store.bars_asof(COMI, asof=date(2025, 6, 30)),
        store.corporate_actions_asof(COMI, asof=datetime(2025, 6, 30)),
    )
    later = verify_adjustment(
        store.bars_asof(COMI, asof=date(2025, 8, 31)),
        store.corporate_actions_asof(COMI, asof=datetime(2025, 8, 31)),
    )

    assert early.checks == [], "no action was public yet, so nothing to verify"
    assert len(later.checks) == 1
    assert later.checks[0].status is AdjustmentStatus.UNADJUSTED


# ---- multi-source ingestion ------------------------------------------


def test_a_second_source_added_later_does_not_change_earlier_queries() -> None:
    """Ingesting Yahoo after EODHD must not alter what a query positioned
    before the Yahoo run would have returned. Otherwise the store's history
    depends on when someone happened to run an adapter."""
    store = BitemporalStore()
    store.seed_bars([bar(date(2025, 3, 3), 100.0), bar(date(2025, 3, 4), 101.0)])
    baseline = store.bars_asof(COMI, asof=date(2025, 3, 4))

    # Yahoo supplies an extra historical session, but it describes a day
    # whose knowledge_date is its own date -- not the date we fetched it.
    store.seed_bars([bar(date(2025, 3, 5), 102.0)])

    assert store.bars_asof(COMI, asof=date(2025, 3, 4)) == baseline
    assert len(store.bars_asof(COMI, asof=date(2025, 3, 5))) == 3


def test_a_vendor_backfill_dated_in_the_past_is_still_gated_by_knowledge_date() -> None:
    """Yahoo supplies 25 years of history. Backfilling it must not make
    those prices visible to a query positioned before we had them, if the
    ingestion records when they became available."""
    store = BitemporalStore()
    fetched_on = date(2026, 8, 17)
    store.seed_bars([bar(date(2005, 4, 1), 12.0, source_known=fetched_on)])

    assert store.bars_asof(COMI, asof=date(2005, 4, 1)) == []
    assert len(store.bars_asof(COMI, asof=fetched_on)) == 1


# ---- survivorship ------------------------------------------------------


def test_a_universe_built_from_todays_survivors_reports_a_smaller_past() -> None:
    """The survivorship channel, made concrete. A company listed in 2015 and
    delisted in 2020 belongs in a 2018 universe. Building that universe from
    a list of *today's* names silently omits it — and the omission is
    invisible unless the delisted name is in the store at all.
    """
    store = BitemporalStore()
    survivor = EntityRef(ticker="COMI", venue="EGX")
    delisted = EntityRef(ticker="GONE", venue="EGX")

    from core.domain import UniverseMembership

    store.seed_universe(
        [
            UniverseMembership(
                entity=survivor, listed_from=date(2010, 1, 1), knowledge_date=date(2010, 1, 1),
                delisted_at=None, delisting_reason=None, delisting_return=None,
                sector=None, suspended_at=None, suspension_reason=None,
            ),
            UniverseMembership(
                entity=delisted, listed_from=date(2015, 1, 1), knowledge_date=date(2015, 1, 1),
                delisted_at=None, delisting_reason=None, delisting_return=None,
                sector=None, suspended_at=None, suspension_reason=None,
            ),
            UniverseMembership(
                entity=delisted, listed_from=date(2015, 1, 1), knowledge_date=date(2020, 6, 1),
                delisted_at=date(2020, 6, 1), delisting_reason="regulatory_delisting",
                delisting_return=-1.0,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            ),
        ]
    )

    in_2018 = {m.entity.ticker for m in store.universe_asof("EGX", asof=date(2018, 1, 1))}
    today = {m.entity.ticker for m in store.universe_asof("EGX", asof=date(2026, 8, 17))}

    assert in_2018 == {"COMI", "GONE"}
    assert today == {"COMI"}
    assert len(in_2018) > len(today), (
        "a correct historical universe is LARGER than today's; any construction that "
        "cannot reproduce this is survivorship-biased"
    )
