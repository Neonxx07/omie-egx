"""Leakage coverage for vendor-ingested price bars (Phase 4a).

The EODHD adapter writes into the existing ``bars`` table, so no new table
was added — but a new *ingestion path* was, and it imputes
``knowledge_date`` rather than reading it from the vendor. That imputation
is the thing to attack: if it were wrong, every EGX bar would become visible
before it existed and the whole point-in-time guarantee would be void for
real data while remaining intact for fixtures.

ADR 0020 recorded that a table once went a whole phase without leakage
coverage. This is the same lapse prevented in the same change that
introduces the path.
"""

from datetime import date, timedelta

from hypothesis import example, given, settings
from hypothesis import strategies as st

from core.credentials import Secret
from core.store import BitemporalStore
from core.types import EntityRef
from egxdata.adapters.eodhd import EodhdAdapter

COMI = EntityRef(ticker="COMI", venue="EGX")
KEY = Secret("test-key-not-a-real-credential")

_DATE_MIN = date(2015, 1, 1)
_DATE_MAX = date(2027, 1, 1)
dates_st = st.dates(min_value=_DATE_MIN, max_value=_DATE_MAX)
# Weighted toward the boundary, as ADR 0014 established for this suite: an
# off-by-one in an asof filter only shows up when asof lands on or beside
# the knowledge_date.
offsets_st = st.one_of(
    st.integers(min_value=-3, max_value=3),
    st.integers(min_value=-2000, max_value=2000),
)


class StubSession:
    """Returns a fixed payload without touching the network."""

    def __init__(self, payload: list[dict[str, object]]) -> None:
        self.payload = payload

    def get(
        self,
        url: str,
        params: dict[str, str] | None = None,
        *,
        timeout: float | tuple[float | None, float | None] | None = None,
    ) -> object:
        payload = self.payload

        class _Response:
            status_code = 200

            def raise_for_status(self) -> None:
                pass

            def json(self) -> list[dict[str, object]]:
                return payload

        return _Response()


def ingest(payload: list[dict[str, object]]) -> BitemporalStore:
    store = BitemporalStore()
    adapter = EodhdAdapter(api_key=KEY, session=StubSession(payload))
    adapter.run(store, "COMI", date(2015, 1, 1), date(2027, 1, 1))
    return store


@given(bar_date=dates_st, asof_offset=offsets_st)
@example(bar_date=date(2025, 6, 2), asof_offset=0)
@example(bar_date=date(2025, 6, 2), asof_offset=-1)
@example(bar_date=date(2025, 6, 2), asof_offset=1)
@settings(max_examples=300)
def test_an_ingested_bar_is_invisible_before_its_own_date(bar_date: date, asof_offset: int) -> None:
    """An end-of-day print is knowable at that day's close and not before.
    Whatever date the vendor returns, a query positioned earlier must see
    nothing."""
    store = ingest([{"date": bar_date.isoformat(), "close": 45.6, "volume": 1000}])

    asof = bar_date + timedelta(days=asof_offset)
    visible = store.bars_asof(COMI, asof=asof)

    assert all(b.knowledge_date <= asof for b in visible)
    assert (len(visible) == 1) == (bar_date <= asof)


def test_ingesting_a_future_dated_bar_does_not_make_it_visible_today() -> None:
    """The planted-future case for the ingestion path: a vendor returning a
    bar dated beyond the query date -- through a vendor bug, a timezone
    error, or a bad symbol -- must not surface it."""
    store = ingest(
        [
            {"date": "2025-06-02", "close": 45.6, "volume": 1000},
            {"date": "2026-01-15", "close": 99.9, "volume": 1000},
        ]
    )

    visible = store.bars_asof(COMI, asof=date(2025, 6, 2))

    assert [b.effective_date for b in visible] == [date(2025, 6, 2)]
    assert all(b.close != 99.9 for b in visible)


def test_a_later_ingestion_run_cannot_backdate_visibility() -> None:
    """Re-running acquisition later must not make old bars visible earlier
    than they were. knowledge_date comes from the bar, never from when the
    pipeline happened to run -- the mistake ADR 0018 exists to prevent for
    macro data, checked here for prices."""
    store = BitemporalStore()
    adapter = EodhdAdapter(
        api_key=KEY,
        session=StubSession([{"date": "2025-06-02", "close": 45.6, "volume": 1000}]),
    )

    adapter.run(store, "COMI", date(2025, 1, 1), date(2025, 12, 31))
    adapter.run(store, "COMI", date(2025, 1, 1), date(2025, 12, 31))

    assert store.bars_asof(COMI, asof=date(2025, 6, 1)) == []
    # Both runs wrote the row; visibility is still governed by the bar's own
    # date, and the duplicate is a separate (documented) reconciliation gap.
    assert len(store.bars_asof(COMI, asof=date(2025, 6, 2))) == 2


def test_every_ingestion_run_is_logged_even_when_it_writes_nothing() -> None:
    """An empty vendor response is a run that happened and must be counted."""
    store = ingest([])

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].result["bars_written"] == 0
