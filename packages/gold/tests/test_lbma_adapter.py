from datetime import date, datetime

import pytest

from core.store import BitemporalStore
from gold.adapters.lbma import LbmaAdapter


class FakeResponse:
    def __init__(self, payload: list) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> list:
        return self._payload


class FakeSession:
    def __init__(self, payload: list) -> None:
        self.payload = payload

    def get(self, url: str, params: dict | None = None) -> FakeResponse:
        return FakeResponse(self.payload)


LBMA_PAYLOAD = [
    {"d": "2025-01-14", "v": [2050.10, 1610.20, 1890.00]},
    {"d": "2025-01-15", "v": [None, None, None]},  # a day with no fix published
    {"d": "2025-01-16", "v": [2062.05, 1622.14, 1900.32]},
    {"d": "2025-02-01", "v": [2100.00, 1650.00, 1920.00]},  # outside the requested range
]


def test_fetch_parses_usd_price_and_filters_by_date_range() -> None:
    session = FakeSession(LBMA_PAYLOAD)
    adapter = LbmaAdapter(fix="PM", session=session)

    observations = adapter.fetch(date(2025, 1, 1), date(2025, 1, 31))

    assert [o.effective_date for o in observations] == [date(2025, 1, 14), date(2025, 1, 16)]
    assert [o.value for o in observations] == [2050.10, 2062.05]
    assert all(o.source == "LBMA" and o.series_id == "LBMA_GOLD_USD_PM" for o in observations)


def test_missing_fix_day_is_skipped_not_coerced_to_zero() -> None:
    session = FakeSession(LBMA_PAYLOAD)
    adapter = LbmaAdapter(fix="PM", session=session)

    observations = adapter.fetch(date(2025, 1, 1), date(2025, 1, 31))

    assert date(2025, 1, 15) not in [o.effective_date for o in observations]


def test_knowledge_date_is_the_fix_publication_time_not_a_fetch_timestamp() -> None:
    session = FakeSession(LBMA_PAYLOAD)

    am = LbmaAdapter(fix="AM", session=session).fetch(date(2025, 1, 1), date(2025, 1, 31))
    pm = LbmaAdapter(fix="PM", session=session).fetch(date(2025, 1, 1), date(2025, 1, 31))

    assert am[0].knowledge_date == datetime(2025, 1, 14, 10, 30)
    assert pm[0].knowledge_date == datetime(2025, 1, 14, 15, 0)


def test_invalid_fix_raises() -> None:
    with pytest.raises(ValueError, match="fix must be"):
        LbmaAdapter(fix="NOON")


def test_run_seeds_the_store_and_always_logs_a_run() -> None:
    store = BitemporalStore()
    session = FakeSession(LBMA_PAYLOAD)
    adapter = LbmaAdapter(fix="PM", session=session)

    run = adapter.run(store, date(2025, 1, 1), date(2025, 1, 31))

    written = store.macro_observations_asof("LBMA_GOLD_USD_PM", asof=datetime(2026, 1, 1))
    assert len(written) == 2

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].run_id == run.run_id
    assert logged[0].model_id == "gold.lbma_adapter"
    assert logged[0].result == {"observations_written": 2}
