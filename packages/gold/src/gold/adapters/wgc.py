"""World Gold Council central-bank purchases adapter (docs/BRIEF.md §3).

**No public REST API is confirmed to exist for this data.** WGC's Gold Hub
distributes central-bank purchase data as a registered-user download
(Excel/CSV), not a documented open endpoint — unlike FRED. Per §3's
"verify before designing around it" posture, this adapter does not guess a
live URL at all: it parses a CSV the user has already obtained directly
from WGC (or a data vendor with redistribution rights) and supplies as a
local file path. See ``docs/data-sources/wgc.md``.

Expected CSV columns: ``month`` (``YYYY-MM``, the reporting period),
``tonnes`` (net purchases; negative for net sales), ``report_published``
(``YYYY-MM-DD``, when the report became public — WGC reports monthly
figures with a lag of several weeks, so this is never the same as
``month``).
"""

import csv
from datetime import date, datetime

from core.domain import ExperimentRun, MacroObservation
from core.ingestion import CompletenessLedger
from core.store import BitemporalStore
from gold.adapters.base import run_adapter

SERIES_ID = "WGC_CENTRAL_BANK_NET_PURCHASES_TONNES"


class WgcAdapter:
    def fetch_from_csv(self, path: str) -> list[MacroObservation]:
        """``knowledge_date`` is the report's own publication date
        (``report_published``), not the reporting month (``month``) and not
        a fetch timestamp — the reporting lag is the whole point (ADR
        0018)."""
        observations: list[MacroObservation] = []
        # This adapter has no skip path: a malformed row raises rather than
        # being dropped, which is already fail-loud. The ledger is here so
        # that a future `continue` added to this loop is caught by the
        # invariant rather than by whoever notices the count later (ADR 0034).
        ledger = CompletenessLedger(source=SERIES_ID)
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
        ledger.receive(len(rows))
        for row in rows:
                month = date.fromisoformat(row["month"] + "-01")
                published = datetime.combine(date.fromisoformat(row["report_published"]), datetime.min.time())
                observations.append(
                    MacroObservation(
                        series_id=SERIES_ID,
                        source="WGC",
                        effective_date=month,
                        knowledge_date=published,
                        value=float(row["tonnes"]),
                        unit="tonnes",
                    )
                )
                ledger.accept()

        ledger.verify()
        self.last_completeness = ledger.summary()
        return observations

    def run(self, store: BitemporalStore, path: str) -> ExperimentRun:
        return run_adapter(
            store,
            model_id="gold.wgc_adapter",
            parameters={"source_path": path},
            fetch=lambda: self.fetch_from_csv(path),
        )
