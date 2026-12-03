"""Property-based leakage tests (docs/BRIEF.md §2).

The single invariant under test, for every table in the bitemporal registry:
an asof query must never return a fact whose knowledge_date is later than
asof. Each property test derives the *expected* answer independently in
plain Python and compares it against ``BitemporalStore``'s actual output —
it does not re-derive the store's own WHERE clause, so a bug in the SQL (an
off-by-one, a missing filter, a wrong comparison operator) shows up as a
mismatch rather than being tautologically confirmed.

Strategy design note (this file was audited for exactly this): ``asof`` is
generated as an *offset relative to* the fact's own knowledge_date/listing
date, not sampled independently over a wide absolute range. Independent
sampling makes the interesting case — asof landing exactly on, or one day
either side of, the boundary — vanishingly rare, so an off-by-one bug
(``<`` vs ``<=``) could hide almost indefinitely. Small offsets (mostly
-5..5 days) are combined with a wide range for general coverage, and the
exact-tie case is additionally pinned with ``@example`` so it runs every
time regardless of what Hypothesis happens to draw.
"""

from datetime import date, datetime, timedelta

from hypothesis import example, given, settings
from hypothesis import strategies as st

from core.domain import Bar, CorporateAction, CorporateActionType, UniverseMembership
from core.seeds import STRUCTURAL_BREAKS
from core.store import BitemporalStore
from core.types import Currency, EntityRef

ENTITY = EntityRef(ticker="COMI", venue="EGX")
_SEEDED_BREAK_KNOWLEDGE_DATES = [brk.knowledge_date for brk in STRUCTURAL_BREAKS]
_DATE_MIN = date(2015, 1, 1)
_DATE_MAX = date(2027, 1, 1)
dates_st = st.dates(min_value=_DATE_MIN, max_value=_DATE_MAX)

# Ties/near-boundary offsets get much higher weight than a uniform draw over
# the full date range would give them, by construction: one_of splits
# probability mass ~evenly between the two branches regardless of range size.
_near_offsets_st = st.integers(min_value=-5, max_value=5)
_wide_offsets_st = st.integers(min_value=-4000, max_value=4000)
adversarial_offsets_st = st.one_of(_near_offsets_st, _wide_offsets_st)


@given(effective_date=dates_st, knowledge_offset=adversarial_offsets_st, asof_offset=adversarial_offsets_st)
@example(effective_date=date(2020, 1, 1), knowledge_offset=0, asof_offset=0)
@example(effective_date=date(2020, 1, 1), knowledge_offset=0, asof_offset=-1)
@example(effective_date=date(2020, 1, 1), knowledge_offset=0, asof_offset=1)
@settings(max_examples=400)
def test_bars_asof_never_leaks_a_future_knowledge_date(
    effective_date: date, knowledge_offset: int, asof_offset: int
) -> None:
    knowledge_date = effective_date + timedelta(days=knowledge_offset)
    asof = knowledge_date + timedelta(days=asof_offset)
    store = BitemporalStore()
    store.seed_bars(
        [
            Bar(
                entity=ENTITY,
                effective_date=effective_date,
                knowledge_date=knowledge_date,
                open=10.0,
                high=11.0,
                low=9.0,
                close=10.5,
                volume=1234,
                currency=Currency.EGP,
                halt_flag=False,
                limit_hit=False,
                source="TEST",
            )
        ]
    )

    result = store.bars_asof(ENTITY, asof=asof)
    expected_visible = knowledge_date <= asof

    assert all(b.knowledge_date <= asof for b in result)
    assert (len(result) == 1) == expected_visible
    if expected_visible:
        assert result[0].effective_date == effective_date
        assert result[0].knowledge_date == knowledge_date


@given(
    listed_from=dates_st,
    listing_knowledge_offset=st.integers(min_value=0, max_value=10),
    delisted_offset=st.integers(min_value=1, max_value=800) | st.none(),
    delisting_knowledge_offset=adversarial_offsets_st.filter(lambda n: n >= 0),
    asof_offset=adversarial_offsets_st,
)
@example(
    listed_from=date(2020, 1, 1),
    listing_knowledge_offset=0,
    delisted_offset=100,
    delisting_knowledge_offset=0,
    asof_offset=0,
)
@settings(max_examples=400)
def test_universe_asof_never_leaks_a_future_listing_or_delisting(
    listed_from: date,
    listing_knowledge_offset: int,
    delisted_offset: int | None,
    delisting_knowledge_offset: int,
    asof_offset: int,
) -> None:
    listing_knowledge_date = listed_from + timedelta(days=listing_knowledge_offset)
    delisted_at = None if delisted_offset is None else listed_from + timedelta(days=delisted_offset)
    # A delisting is only knowable once it happens (or is announced) — model
    # its knowledge_date relative to the delisting itself, not the listing.
    row_knowledge_date = (
        listing_knowledge_date
        if delisted_at is None
        else delisted_at + timedelta(days=delisting_knowledge_offset)
    )
    asof = row_knowledge_date + timedelta(days=asof_offset)

    store = BitemporalStore()
    store.seed_universe(
        [
            UniverseMembership(
                entity=ENTITY,
                listed_from=listed_from,
                knowledge_date=row_knowledge_date,
                delisted_at=delisted_at,
                delisting_reason=None if delisted_at is None else "regulatory_delisting",
                delisting_return=None if delisted_at is None else -1.0,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            )
        ]
    )

    result = store.universe_asof("EGX", asof=asof)

    row_known = row_knowledge_date <= asof
    expected_currently_listed = row_known and listed_from <= asof and (delisted_at is None or delisted_at > asof)

    assert all(m.knowledge_date <= asof for m in result)
    assert (len(result) == 1) == expected_currently_listed


@given(
    listed_from=dates_st,
    listing_knowledge_offset=st.integers(min_value=1, max_value=60),
    asof_offset=st.integers(min_value=-30, max_value=30),
)
@example(listed_from=date(2020, 1, 1), listing_knowledge_offset=10, asof_offset=0)
@settings(max_examples=200)
def test_universe_asof_excludes_a_known_but_not_yet_effective_listing(
    listed_from: date, listing_knowledge_offset: int, asof_offset: int
) -> None:
    """A future listing can be announced (and thus known) well before
    ``listed_from`` itself arrives — e.g. an upcoming IPO. The row is known,
    but the entity isn't part of the universe until its listing actually
    takes effect. This isolates that from "not yet known" entirely: here
    ``knowledge_date`` is always *before* ``listed_from``.
    """
    knowledge_date = listed_from - timedelta(days=listing_knowledge_offset)
    asof = listed_from + timedelta(days=asof_offset)

    store = BitemporalStore()
    store.seed_universe(
        [
            UniverseMembership(
                entity=ENTITY,
                listed_from=listed_from,
                knowledge_date=knowledge_date,
                delisted_at=None,
                delisting_reason=None,
                delisting_return=None,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            )
        ]
    )

    result = store.universe_asof("EGX", asof=asof)
    expected_listed = listed_from <= asof  # always known (knowledge_date < listed_from <= ... ), so this is the only gate

    assert (len(result) == 1) == expected_listed


@given(
    listed_from=dates_st,
    delisted_offset=st.integers(min_value=1, max_value=800),
    delisting_knowledge_offset=adversarial_offsets_st.filter(lambda n: n >= 0),
    asof_offset=adversarial_offsets_st,
)
@example(
    listed_from=date(2020, 1, 1),
    delisted_offset=100,
    delisting_knowledge_offset=0,
    asof_offset=0,
)
@settings(max_examples=400)
def test_universe_asof_uses_the_latest_known_row_not_a_union_of_all_visible_rows(
    listed_from: date,
    delisted_offset: int,
    delisting_knowledge_offset: int,
    asof_offset: int,
) -> None:
    """Two rows for the same entity: the original listing (never delisted)
    and a later amendment recording the delisting once it became known. A
    query must use whichever row is most recently known as of ``asof``, not
    treat both as independent facts to OR together — that bug let a stale
    "no delisting on record yet" row keep an entity in the universe forever,
    even long after its delisting was public knowledge.
    """
    delisted_at = listed_from + timedelta(days=delisted_offset)
    delisting_knowledge_date = delisted_at + timedelta(days=delisting_knowledge_offset)
    asof = delisting_knowledge_date + timedelta(days=asof_offset)

    store = BitemporalStore()
    store.seed_universe(
        [
            UniverseMembership(
                entity=ENTITY,
                listed_from=listed_from,
                knowledge_date=listed_from,
                delisted_at=None,
                delisting_reason=None,
                delisting_return=None,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            ),
            UniverseMembership(
                entity=ENTITY,
                listed_from=listed_from,
                knowledge_date=delisting_knowledge_date,
                delisted_at=delisted_at,
                delisting_reason="regulatory_delisting",
                delisting_return=-1.0,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            ),
        ]
    )

    result = store.universe_asof("EGX", asof=asof)

    delisting_known = delisting_knowledge_date <= asof
    expected_currently_listed = listed_from <= asof and (not delisting_known or delisted_at > asof)

    assert (len(result) == 1) == expected_currently_listed


@given(
    effective_date=dates_st,
    knowledge_offset=adversarial_offsets_st,
    knowledge_minute_of_day=st.integers(min_value=0, max_value=23 * 60 + 59),
    asof_offset_minutes=st.integers(min_value=-5, max_value=5) | st.integers(min_value=-100_000, max_value=100_000),
)
@example(effective_date=date(2020, 1, 1), knowledge_offset=0, knowledge_minute_of_day=16 * 60 + 30, asof_offset_minutes=0)
@settings(max_examples=400)
def test_corporate_actions_asof_never_leaks_a_future_knowledge_date(
    effective_date: date, knowledge_offset: int, knowledge_minute_of_day: int, asof_offset_minutes: int
) -> None:
    knowledge_date = datetime.combine(effective_date, datetime.min.time()) + timedelta(
        days=knowledge_offset, minutes=knowledge_minute_of_day
    )
    asof = knowledge_date + timedelta(minutes=asof_offset_minutes)
    store = BitemporalStore()
    store.seed_corporate_actions(
        [
            CorporateAction(
                entity=ENTITY,
                action_type=CorporateActionType.REGULAR_DIVIDEND,
                effective_date=effective_date,
                knowledge_date=knowledge_date,
                source="MCDR",
                ratio_or_amount=0.5,
            )
        ]
    )

    result = store.corporate_actions_asof(ENTITY, asof=asof)
    expected_visible = knowledge_date <= asof

    assert all(a.knowledge_date <= asof for a in result)
    assert (len(result) == 1) == expected_visible


_structural_break_range_st = st.dates(min_value=date(2005, 1, 1), max_value=_DATE_MAX)


@given(asof=_structural_break_range_st)
@example(asof=date(2011, 1, 26))
@example(asof=date(2011, 1, 27))
@example(asof=date(2016, 11, 2))
@example(asof=date(2016, 11, 3))
@example(asof=date(2022, 3, 20))
@example(asof=date(2022, 3, 21))
@example(asof=date(2022, 10, 26))
@example(asof=date(2022, 10, 27))
@example(asof=date(2023, 1, 10))
@example(asof=date(2023, 1, 11))
@example(asof=date(2024, 3, 5))
@example(asof=date(2024, 3, 6))
@settings(max_examples=200)
def test_structural_breaks_asof_never_leaks_a_future_knowledge_date(asof: date) -> None:
    store = BitemporalStore()

    result = store.structural_breaks_asof(asof=asof)

    assert all(b.knowledge_date <= asof for b in result)
    expected_count = sum(1 for brk in _SEEDED_BREAK_KNOWLEDGE_DATES if brk <= asof)
    assert len(result) == expected_count
