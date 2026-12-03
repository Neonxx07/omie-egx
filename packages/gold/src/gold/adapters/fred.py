"""FRED (Federal Reserve Economic Data) adapter — real yields, DXY, CPI
(docs/BRIEF.md §3).

Requires a free FRED API key (register at fredaccount.stlouisfed.org).
Per §3's licensing rule, this ships code that acquires data, never the data
itself: supply your own key via the constructor or the ``FRED_API_KEY``
environment variable, and run acquisition locally.
"""

import os
from datetime import date, datetime

import requests

from core.domain import ExperimentRun, MacroObservation
from core.ingestion import CompletenessLedger
from core.store import BitemporalStore
from gold.adapters.base import run_adapter
from gold.adapters.http import HttpClient

FRED_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"

# FRED's own missing-value marker in the observations payload.
_MISSING_VALUE = "."


class FredAdapter:
    """See ``docs/data-sources/fred.md`` for the endpoint, auth, and
    redistribution terms this adapter relies on."""

    def __init__(
        self,
        api_key: str | None = None,
        session: HttpClient | None = None,
        base_url: str = FRED_OBSERVATIONS_URL,
    ) -> None:
        resolved_key = api_key or os.environ.get("FRED_API_KEY")
        if not resolved_key:
            raise ValueError(
                "FRED requires an API key: pass api_key= or set FRED_API_KEY. "
                "Register for free at https://fredaccount.stlouisfed.org/"
            )
        self._api_key = resolved_key
        self._session: HttpClient = session or requests.Session()
        self._base_url = base_url

    def fetch(self, series_id: str, start: date, end: date, unit: str) -> list[MacroObservation]:
        """Fetch one FRED series. ``knowledge_date`` comes from each
        observation's own ``realtime_start`` — the vintage it was first
        published under — never from when this call happened to run (ADR
        0018). FRED's ``.`` missing-value marker is dropped, not coerced to
        0.0."""
        response = self._session.get(
            self._base_url,
            params={
                "series_id": series_id,
                "api_key": self._api_key,
                "file_type": "json",
                "observation_start": start.isoformat(),
                "observation_end": end.isoformat(),
            },
        )
        response.raise_for_status()
        payload = response.json()

        rows = payload.get("observations", [])
        ledger = CompletenessLedger(source=f"FRED:{series_id}")
        ledger.receive(len(rows))

        observations: list[MacroObservation] = []
        for obs in rows:
            if obs["value"] == _MISSING_VALUE:
                # FRED writes "." for a period with no published value. A
                # legitimate absence, but previously an unrecorded `continue`:
                # the run reported fewer observations than it received and
                # nothing said why (ADR 0034).
                ledger.reject(
                    "fred_missing_value_sentinel",
                    f"{obs.get('date')}: value is the missing-value sentinel {_MISSING_VALUE!r}",
                    obs,
                )
                continue
            observations.append(
                MacroObservation(
                    series_id=series_id,
                    source="FRED",
                    effective_date=date.fromisoformat(obs["date"]),
                    knowledge_date=datetime.fromisoformat(obs["realtime_start"]),
                    value=float(obs["value"]),
                    unit=unit,
                )
            )
            ledger.accept()

        ledger.verify()
        self.last_completeness = ledger.summary()
        return observations

    def run(self, store: BitemporalStore, series_id: str, start: date, end: date, unit: str) -> ExperimentRun:
        """Fetch, seed into ``store``, and log an ``ExperimentRun`` — every
        adapter run goes through this, never a bare ``fetch`` + manual
        seed (docs/BRIEF.md §1; ADR 0019)."""
        return run_adapter(
            store,
            model_id="gold.fred_adapter",
            parameters={
                "series_id": series_id,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "unit": unit,
            },
            fetch=lambda: self.fetch(series_id, start, end, unit),
        )
