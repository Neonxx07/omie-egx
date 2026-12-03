"""Leakage tests for macro_observations (docs/BRIEF.md §2).

This table landed in Phase 3a, after the rest of this suite was written, so
it had no leakage coverage at all until now — the bitemporal discipline was
implemented for it but unverified by the suite that exists specifically to
verify it. See ADR 0020.

The revision case matters more here than anywhere else in the store: FRED
revises CPI/GDP-style series routinely and publishes with a lag, and the
gold macro-state model (Phase 3b) reads exactly this data. A revision
leaking backwards would silently improve every historical estimate the
model makes.
"""

from datetime import date, datetime, timedelta

from hypothesis import example, given, settings
from hypothesis import strategies as st

from core.domain import MacroObservation
from core.store import BitemporalStore

SERIES = "CPIAUCSL"
_DATE_MIN = date(2015, 1, 1)
_DATE_MAX = date(2027, 1, 1)
dates_st = st.dates(min_value=_DATE_MIN, max_value=_DATE_MAX)

# Same adversarial shape as test_no_future_knowledge.py: asof is generated
# as an offset from the fact's own knowledge_date, weighted toward the
# boundary, so an off-by-one can't hide.
_near_st = st.integers(min_value=-5, max_value=5)
_wide_st = st.integers(min_value=-4000, max_value=4000)
offsets_st = st.one_of(_near_st, _wide_st)


def observation(effective: date, knowledge: datetime, value: float) -> MacroObservation:
    return MacroObservation(
        series_id=SERIES,
        source="FRED",
        effective_date=effective,
        knowledge_date=knowledge,
        value=value,
        unit="index",
    )


@given(effective_date=dates_st, publication_lag_days=st.integers(min_value=0, max_value=60), asof_offset=offsets_st)
@example(effective_date=date(2020, 1, 1), publication_lag_days=13, asof_offset=0)
@example(effective_date=date(2020, 1, 1), publication_lag_days=13, asof_offset=-1)
@settings(max_examples=300)
def test_macro_observation_is_invisible_before_its_publication_lag_elapses(
    effective_date: date, publication_lag_days: int, asof_offset: int
) -> None:
    """A macro series describes a period but becomes public later. Between
    the two, an asof query must see nothing — this is the publication-lag
    hole the bitemporal split exists to close."""
    knowledge_date = datetime.combine(effective_date, datetime.min.time()) + timedelta(days=publication_lag_days)
    asof = knowledge_date + timedelta(days=asof_offset)

    store = BitemporalStore()
    store.seed_macro_observations([observation(effective_date, knowledge_date, 310.0)])

    result = store.macro_observations_asof(SERIES, asof=asof)
    expected_visible = knowledge_date <= asof

    assert all(o.knowledge_date <= asof for o in result)
    assert (len(result) == 1) == expected_visible


def test_a_revision_does_not_leak_backwards_onto_the_original_vintage() -> None:
    """The planted-future case for macro data: January's CPI is first
    published in February at 310.3 and revised in March to 310.1. A query
    positioned between the two must see 310.3 — the number the world
    actually had — never the revised figure."""
    store = BitemporalStore()
    store.seed_macro_observations(
        [
            observation(date(2025, 1, 1), datetime(2025, 2, 12, 13, 30), 310.3),
            observation(date(2025, 1, 1), datetime(2025, 3, 12, 13, 30), 310.1),
        ]
    )

    between_vintages = store.macro_observations_asof(SERIES, asof=datetime(2025, 3, 1))
    after_revision = store.macro_observations_asof(SERIES, asof=datetime(2025, 4, 1))

    assert [o.value for o in between_vintages] == [310.3]
    assert [o.value for o in after_revision] == [310.3, 310.1]


@given(
    n_revisions=st.integers(min_value=1, max_value=5),
    asof_offset_days=st.integers(min_value=-400, max_value=400),
)
@settings(max_examples=200)
def test_only_vintages_already_published_are_ever_visible(n_revisions: int, asof_offset_days: int) -> None:
    """However many times a value is revised, an asof query sees exactly the
    prefix of vintages published by then — never a later one, and never a
    gap in the middle."""
    effective = date(2025, 1, 1)
    first_publication = datetime(2025, 2, 12)
    vintages = [
        (first_publication + timedelta(days=30 * i), 310.0 - 0.1 * i) for i in range(n_revisions + 1)
    ]

    store = BitemporalStore()
    store.seed_macro_observations([observation(effective, k, v) for k, v in vintages])

    asof = first_publication + timedelta(days=asof_offset_days)
    result = store.macro_observations_asof(SERIES, asof=asof)

    expected = [v for k, v in vintages if k <= asof]
    assert [o.value for o in result] == expected


def test_quarterly_data_with_a_long_reporting_lag_stays_invisible_through_the_quarter() -> None:
    """WGC central-bank purchases are quarterly and published weeks after
    the quarter ends (docs/data-sources/wgc.md). Q3's figure must not be
    visible at any point during Q3 itself — the failure mode that would make
    the gold model look prescient about central-bank behaviour."""
    store = BitemporalStore()
    store.seed_macro_observations(
        [
            MacroObservation(
                series_id="WGC_CENTRAL_BANK_NET_PURCHASES_TONNES",
                source="WGC",
                effective_date=date(2022, 7, 1),
                knowledge_date=datetime(2022, 11, 1),
                value=399.3,
                unit="tonnes",
            )
        ]
    )

    for asof_day in (date(2022, 7, 1), date(2022, 8, 15), date(2022, 9, 30), date(2022, 10, 31)):
        visible = store.macro_observations_asof(
            "WGC_CENTRAL_BANK_NET_PURCHASES_TONNES", asof=datetime.combine(asof_day, datetime.min.time())
        )
        assert visible == [], f"Q3 central-bank figure leaked at {asof_day}"

    assert len(store.macro_observations_asof("WGC_CENTRAL_BANK_NET_PURCHASES_TONNES", asof=datetime(2022, 11, 1))) == 1
