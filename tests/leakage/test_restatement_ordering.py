"""Leakage tests for financials: restatement invisibility and deterministic
"first reported" ordering (docs/BRIEF.md §2: "Tests that a restatement is
invisible before its own knowledge_date.").
"""

from datetime import date, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from core.domain import FinancialStatement
from core.store import BitemporalStore
from core.types import Currency, EntityRef

ENTITY = EntityRef(ticker="COMI", venue="EGX")
PERIOD = "2024-Q4"
EFFECTIVE_DATE = date(2024, 12, 31)


def statement(knowledge_date: datetime, net_income: float) -> FinancialStatement:
    return FinancialStatement(
        entity=ENTITY,
        fiscal_period=PERIOD,
        effective_date=EFFECTIVE_DATE,
        knowledge_date=knowledge_date,
        currency=Currency.EGP,
        line_items={"net_income": net_income},
    )


def test_restatement_is_invisible_before_its_own_knowledge_date() -> None:
    store = BitemporalStore()
    original = statement(datetime(2025, 1, 20, 9, 0), 1_000_000.0)
    restated = statement(datetime(2025, 4, 1, 9, 0), 950_000.0)
    store.seed_financials([original, restated])

    just_before_restatement = store.all_versions(ENTITY, PERIOD, asof=datetime(2025, 3, 31, 0, 0))
    on_restatement_day = store.all_versions(ENTITY, PERIOD, asof=datetime(2025, 4, 1, 9, 0))

    assert [s.line_items["net_income"] for s in just_before_restatement] == [1_000_000.0]
    assert [s.line_items["net_income"] for s in on_restatement_day] == [1_000_000.0, 950_000.0]


def test_restatement_is_invisible_one_minute_before_its_knowledge_timestamp() -> None:
    """The timestamp migration (ADR 0013) exists precisely so that a same-day
    restatement is still correctly ordered by time of day, not just date."""
    store = BitemporalStore()
    original = statement(datetime(2025, 4, 1, 9, 0), 1_000_000.0)
    restated_same_day = statement(datetime(2025, 4, 1, 16, 30), 950_000.0)
    store.seed_financials([original, restated_same_day])

    one_minute_before = store.all_versions(ENTITY, PERIOD, asof=datetime(2025, 4, 1, 16, 29))
    at_publication = store.all_versions(ENTITY, PERIOD, asof=datetime(2025, 4, 1, 16, 30))

    assert [s.line_items["net_income"] for s in one_minute_before] == [1_000_000.0]
    assert [s.line_items["net_income"] for s in at_publication] == [1_000_000.0, 950_000.0]


def test_as_first_reported_survives_multiple_restatements() -> None:
    store = BitemporalStore()
    store.seed_financials(
        [
            statement(datetime(2025, 1, 20, 9, 0), 1_000_000.0),
            statement(datetime(2025, 4, 1, 9, 0), 950_000.0),
            statement(datetime(2025, 7, 1, 9, 0), 900_000.0),
        ]
    )

    first = store.as_first_reported(ENTITY, PERIOD, asof=datetime(2025, 2, 1, 0, 0))
    assert first is not None
    assert first.line_items["net_income"] == 1_000_000.0
    # Even long after two restatements, "first reported" still means the
    # original filing, not the most recent or most-corrected figure.
    first_after_all_restatements = store.as_first_reported(ENTITY, PERIOD, asof=datetime(2026, 1, 1, 0, 0))
    assert first_after_all_restatements is not None
    assert first_after_all_restatements.line_items["net_income"] == 1_000_000.0


def test_as_first_reported_is_none_before_anything_is_known() -> None:
    store = BitemporalStore()
    store.seed_financials([statement(datetime(2025, 1, 20, 9, 0), 1_000_000.0)])

    assert store.as_first_reported(ENTITY, PERIOD, asof=datetime(2024, 12, 31, 0, 0)) is None


knowledge_offsets_st = st.integers(min_value=0, max_value=3)  # small range: forces frequent ties
values_st = st.floats(min_value=-1e9, max_value=1e9, allow_nan=False, allow_infinity=False)


@given(
    versions=st.lists(
        st.tuples(knowledge_offsets_st, values_st),
        min_size=2,
        max_size=6,
    )
)
@settings(max_examples=300)
def test_as_first_reported_is_deterministic_even_with_tied_knowledge_dates(
    versions: list[tuple[int, float]],
) -> None:
    store = BitemporalStore()
    statements = [
        statement(datetime.combine(EFFECTIVE_DATE, datetime.min.time()) + timedelta(days=offset), value)
        for offset, value in versions
    ]
    store.seed_financials(statements)

    far_future = datetime.combine(EFFECTIVE_DATE, datetime.min.time()) + timedelta(days=365)
    first_call = store.as_first_reported(ENTITY, PERIOD, asof=far_future)
    second_call = store.as_first_reported(ENTITY, PERIOD, asof=far_future)

    # Same query, same data, must return the same answer every time.
    assert first_call == second_call

    # And it must specifically be the version inserted first among every
    # version tied for the minimum knowledge_date — not merely *a* consistent
    # choice, but the one the documented tie-break rule (insertion order)
    # promises.
    min_knowledge_date = min(s.knowledge_date for s in statements)
    earliest_candidates = [s for s in statements if s.knowledge_date == min_knowledge_date]
    assert first_call == earliest_candidates[0]
