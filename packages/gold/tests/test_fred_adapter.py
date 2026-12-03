from datetime import date, datetime

import pytest

from core.store import BitemporalStore
from gold.adapters.fred import FredAdapter


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._payload


class FakeSession:
    """Records the request and returns a canned FRED-shaped payload --
    never touches the network, per docs/data-sources/fred.md and ADR 0019."""

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.last_url: str | None = None
        self.last_params: dict | None = None

    def get(self, url: str, params: dict | None = None) -> FakeResponse:
        self.last_url = url
        self.last_params = params
        return FakeResponse(self.payload)


FRED_PAYLOAD = {
    "observations": [
        {"realtime_start": "2025-01-16", "realtime_end": "9999-12-31", "date": "2025-01-15", "value": "1.85"},
        {"realtime_start": "2025-01-17", "realtime_end": "9999-12-31", "date": "2025-01-16", "value": "."},
        {"realtime_start": "2025-01-18", "realtime_end": "9999-12-31", "date": "2025-01-17", "value": "1.90"},
    ]
}


def test_fetch_parses_observations_and_uses_realtime_start_as_knowledge_date() -> None:
    session = FakeSession(FRED_PAYLOAD)
    adapter = FredAdapter(api_key="test-key", session=session)

    observations = adapter.fetch("DFII10", date(2025, 1, 1), date(2025, 1, 31), unit="percent")

    assert [o.effective_date for o in observations] == [date(2025, 1, 15), date(2025, 1, 17)]
    assert [o.knowledge_date for o in observations] == [
        datetime(2025, 1, 16),
        datetime(2025, 1, 18),
    ]
    assert [o.value for o in observations] == [1.85, 1.90]
    assert all(o.source == "FRED" and o.series_id == "DFII10" and o.unit == "percent" for o in observations)


def test_fetch_drops_fred_missing_value_marker_not_coerces_to_zero() -> None:
    session = FakeSession(FRED_PAYLOAD)
    adapter = FredAdapter(api_key="test-key", session=session)

    observations = adapter.fetch("DFII10", date(2025, 1, 1), date(2025, 1, 31), unit="percent")

    assert date(2025, 1, 16) not in [o.effective_date for o in observations]


def test_fetch_sends_api_key_and_date_range_as_params() -> None:
    session = FakeSession(FRED_PAYLOAD)
    adapter = FredAdapter(api_key="secret-key", session=session)

    adapter.fetch("CPIAUCSL", date(2025, 1, 1), date(2025, 1, 31), unit="index")

    assert session.last_params is not None
    assert session.last_params["series_id"] == "CPIAUCSL"
    assert session.last_params["api_key"] == "secret-key"
    assert session.last_params["observation_start"] == "2025-01-01"
    assert session.last_params["observation_end"] == "2025-01-31"


def test_missing_api_key_raises_with_no_network_call() -> None:
    with pytest.raises(ValueError, match="FRED_API_KEY"):
        FredAdapter(api_key=None, session=FakeSession(FRED_PAYLOAD))


def test_api_key_falls_back_to_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRED_API_KEY", "env-key")
    session = FakeSession(FRED_PAYLOAD)

    adapter = FredAdapter(session=session)
    adapter.fetch("DFII10", date(2025, 1, 1), date(2025, 1, 31), unit="percent")

    assert session.last_params is not None
    assert session.last_params["api_key"] == "env-key"


def test_run_seeds_the_store_and_always_logs_a_run() -> None:
    store = BitemporalStore()
    session = FakeSession(FRED_PAYLOAD)
    adapter = FredAdapter(api_key="test-key", session=session)

    run = adapter.run(store, "DFII10", date(2025, 1, 1), date(2025, 1, 31), unit="percent")

    written = store.macro_observations_asof("DFII10", asof=datetime(2026, 1, 1))
    assert len(written) == 2

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].run_id == run.run_id
    assert logged[0].model_id == "gold.fred_adapter"
    assert logged[0].result == {"observations_written": 2}
    assert logged[0].parameters["series_id"] == "DFII10"
