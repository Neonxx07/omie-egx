"""Collect provider financial statements into the warehouse.

One company at a time, through the layers, with the provider's status carried
all the way out. A company that fails appears in the report with a reason —
it never silently drops out of the run, because a shorter list of successes
looks exactly like a smaller market.

Deliberately not a universe crawl. ``--from-registry`` collects the handful of
securities whose provider mapping OMIE has actually verified, which is three.
Widening that is a decision about access terms and rate, not a flag.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from egxdata.providers.base import ProviderStatus
from egxdata.providers.financials import FinancialsResult
from egxdata.providers.mubasher import MubasherFinancialsProvider

from warehouse.financial_observations import (
    ObservationValidationError,
    write_bronze,
    write_raw,
    write_silver,
)
from warehouse.layout import Warehouse

__all__ = ["CollectionOutcome", "CollectionReport", "collect_one", "collect_many"]


@dataclass(frozen=True)
class CollectionOutcome:
    symbol: str
    status: str
    observations: int = 0
    periods: int = 0
    detail: str = ""
    http_status: int | None = None
    attempts: int = 0
    raw_path: str | None = None
    bronze_path: str | None = None
    silver_path: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == ProviderStatus.OK.value

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "status": self.status,
            "observations": self.observations,
            "periods": self.periods,
            "detail": self.detail,
            "http_status": self.http_status,
            "attempts": self.attempts,
            "raw_path": self.raw_path,
            "bronze_path": self.bronze_path,
            "silver_path": self.silver_path,
        }


@dataclass
class CollectionReport:
    provider: str
    run_id: str
    started_at: str
    outcomes: list[CollectionOutcome] = field(default_factory=list)

    @property
    def collected(self) -> int:
        return sum(1 for o in self.outcomes if o.ok)

    @property
    def failed(self) -> list[CollectionOutcome]:
        return [o for o in self.outcomes if not o.ok]

    def summary(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "run_id": self.run_id,
            "started_at": self.started_at,
            "requested": len(self.outcomes),
            "collected": self.collected,
            "failed": len(self.failed),
            "outcomes": [o.summary() for o in self.outcomes],
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def collect_one(
    warehouse: Warehouse,
    provider: Any,
    symbol: str,
    run_id: str,
    *,
    keep_raw: bool = True,
) -> CollectionOutcome:
    """Fetch one company and land it in raw, bronze and silver."""
    result: FinancialsResult = provider.fetch_financials(symbol)

    if not result.ok:
        return CollectionOutcome(
            symbol=symbol,
            status=result.status.value,
            detail=result.detail,
            http_status=result.http_status,
            attempts=result.attempts,
        )

    raw_path = bronze_path = None
    raw_reference = ""
    page = getattr(provider, "last_page_body", None)
    parsed = getattr(provider, "last_parsed_object", None)

    if keep_raw and page:
        raw = write_raw(
            warehouse, provider.name, result.canonical_symbol, page,
            {
                "url": result.source_url,
                "http_status": result.http_status,
                "attempts": result.attempts,
                "run_id": run_id,
                "authenticated": False,
            },
        )
        raw_path = str(raw.path)
        raw_reference = raw_path

    if parsed is not None:
        bronze = write_bronze(
            warehouse, provider.name, result.canonical_symbol, parsed, raw_reference
        )
        bronze_path = str(bronze.path)

    stamped = [
        _with_run(observation, run_id, raw_reference) for observation in result.observations
    ]
    try:
        silver = write_silver(warehouse, provider.name, result.canonical_symbol, stamped)
    except ObservationValidationError as error:
        return CollectionOutcome(
            symbol=result.canonical_symbol,
            status=ProviderStatus.SCHEMA_ERROR.value,
            detail=str(error),
            http_status=result.http_status,
            attempts=result.attempts,
            raw_path=raw_path,
            bronze_path=bronze_path,
        )

    return CollectionOutcome(
        symbol=result.canonical_symbol,
        status=result.status.value,
        observations=result.n,
        periods=len(result.periods()),
        http_status=result.http_status,
        attempts=result.attempts,
        raw_path=raw_path,
        bronze_path=bronze_path,
        silver_path=str(silver.path),
    )


def _with_run(observation: Any, run_id: str, raw_reference: str) -> Any:
    """Stamp the ingestion run onto an observation without mutating it."""
    from dataclasses import replace

    return replace(observation, ingestion_run_id=run_id, raw_record_reference=raw_reference)


def collect_many(
    warehouse: Warehouse,
    symbols: Sequence[str],
    *,
    provider: Any | None = None,
    min_interval: float = 5.0,
    run_id: str | None = None,
) -> CollectionReport:
    """Collect several companies, serially and paced."""
    engine = provider or MubasherFinancialsProvider(min_interval=min_interval)
    report = CollectionReport(
        provider=engine.name,
        run_id=run_id or uuid.uuid4().hex[:12],
        started_at=_now(),
    )
    for symbol in symbols:
        report.outcomes.append(collect_one(warehouse, engine, symbol, report.run_id))
    _write_manifest(warehouse, report)
    return report


def _write_manifest(warehouse: Warehouse, report: CollectionReport) -> Path:
    warehouse.manifests.mkdir(parents=True, exist_ok=True)
    path = warehouse.manifests / f"financial_observations_{report.provider}.json"
    path.write_text(
        json.dumps(
            {
                **report.summary(),
                "finished_at": _now(),
                "notes": [
                    "Reported values only. No value here has been rescaled.",
                    "unit_scale is null for every Mubasher row; the source states "
                    "no unit and its scale differs between periods of one company.",
                    "Collected without authentication; a signed-in session was "
                    "verified to return byte-identical data on 2026-09-24.",
                ],
            },
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    return path
