"""LBMA gold reference price adapter (docs/BRIEF.md §3).

**Endpoint verification status: UNCONFIRMED.** The default URL below is a
JSON feed commonly referenced by public gold-price tooling, believed to be
accurate as of this writing, but it has not been independently verified
against LBMA's own published terms of use for this project — the same
posture `docs/BRIEF.md` §3 takes toward `egxapi.com`: "Verify before
designing around it... Do not build on it until verified." See
``docs/data-sources/lbma.md``. Pass ``base_url`` explicitly once verified,
or to point at a different source entirely.
"""

from datetime import date, datetime, time

import requests

from core.domain import ExperimentRun, MacroObservation
from core.ingestion import CompletenessLedger
from core.store import BitemporalStore
from gold.adapters.base import run_adapter
from gold.adapters.http import HttpClient

# Believed public LBMA gold-price JSON feeds (AM/PM fix), unverified -- see
# module docstring. Each entry: {"d": "YYYY-MM-DD", "v": [USD, GBP, EUR]}.
LBMA_GOLD_AM_URL = "https://prices.lbma.org.uk/json/gold_am.json"
LBMA_GOLD_PM_URL = "https://prices.lbma.org.uk/json/gold_pm.json"

# The London AM/PM fix times, used only to timestamp knowledge_date -- not
# a claim of true London-local, DST-aware precision (see ADR 0018's UTC
# convention for corporate actions/financials, applied the same way here).
_AM_FIX_TIME = time(10, 30)
_PM_FIX_TIME = time(15, 0)


class LbmaAdapter:
    """Fetches the LBMA gold reference price (AM or PM fix), USD only."""

    def __init__(
        self,
        fix: str = "PM",
        session: HttpClient | None = None,
        base_url: str | None = None,
    ) -> None:
        if fix not in ("AM", "PM"):
            raise ValueError(f"fix must be 'AM' or 'PM', got {fix!r}")
        self._fix = fix
        self._session: HttpClient = session or requests.Session()
        self._base_url = base_url or (LBMA_GOLD_AM_URL if fix == "AM" else LBMA_GOLD_PM_URL)
        self._fix_time = _AM_FIX_TIME if fix == "AM" else _PM_FIX_TIME

    def fetch(self, start: date, end: date) -> list[MacroObservation]:
        """``knowledge_date`` is the fix's own publication time on its own
        effective date (the AM/PM fix is set and published same-day) — not
        a fetch timestamp (ADR 0018)."""
        response = self._session.get(self._base_url, params=None)
        response.raise_for_status()
        payload = response.json()

        ledger = CompletenessLedger(source=f"LBMA_GOLD_USD_{self._fix}")
        ledger.receive(len(payload))

        observations: list[MacroObservation] = []
        for row in payload:
            effective_date = date.fromisoformat(row["d"])
            if not (start <= effective_date <= end):
                # Outside the requested window. Still an explicit rule with a
                # count, not a silent skip: "the caller did not ask for it" and
                # "we lost it" must be distinguishable (ADR 0034).
                ledger.reject(
                    "outside_requested_window",
                    f"{effective_date.isoformat()} is outside {start.isoformat()}..{end.isoformat()}",
                    row,
                )
                continue
            usd_price = row["v"][0]
            if usd_price is None:
                # A published non-fix day (holiday). Previously an unrecorded
                # `continue`.
                ledger.reject(
                    "no_published_fix",
                    f"{effective_date.isoformat()}: USD fix is null",
                    row,
                )
                continue
            observations.append(
                MacroObservation(
                    series_id=f"LBMA_GOLD_USD_{self._fix}",
                    source="LBMA",
                    effective_date=effective_date,
                    knowledge_date=datetime.combine(effective_date, self._fix_time),
                    value=float(usd_price),
                    unit="usd_per_troy_oz",
                )
            )
            ledger.accept()

        ledger.verify()
        self.last_completeness = ledger.summary()
        return observations

    def run(self, store: BitemporalStore, start: date, end: date) -> ExperimentRun:
        return run_adapter(
            store,
            model_id="gold.lbma_adapter",
            parameters={"fix": self._fix, "start": start.isoformat(), "end": end.isoformat()},
            fetch=lambda: self.fetch(start, end),
        )
