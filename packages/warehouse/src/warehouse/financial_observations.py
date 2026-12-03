"""Land provider financial observations in the warehouse.

    raw     the exact page bytes, plus how they were requested
    bronze  the parsed provider object, unaltered
    silver  one typed row per observation, validated

Silver holds **reported figures with their provenance**, nothing derived. No
ratio, no margin, no growth rate, and no normalised-to-units value — the
scale is not known, so a normalised column would be a guess wearing a type.
Derived analytics belong in gold, after a reference has settled the units.

The silver row is deliberately wide. Every identity, period and provenance
field rides with the number so a figure selected out of DuckDB can be traced
to a URL, a byte-range of a raw capture and a retrieval timestamp without a
join.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import polars as pl

from warehouse.layout import Warehouse

__all__ = [
    "SILVER_SUBDIR",
    "WriteReport",
    "observations_to_frame",
    "write_bronze",
    "write_raw",
    "write_silver",
]

SILVER_SUBDIR = "financial_observations"
BRONZE_SUBDIR = "financials"
RAW_SUBDIR = "financials"

#: The silver column order. Fixed so the Parquet schema is stable across runs.
COLUMNS: tuple[str, ...] = (
    "canonical_symbol", "isin", "provider", "provider_symbol", "provider_security_id",
    "period_label", "period_year", "period_type", "period_start", "period_end",
    "statement_type", "field_label",
    "value", "presence", "consolidation",
    "currency", "unit_scale", "unit_scale_reason",
    "source_url", "source_reference", "retrieved_at",
    "ingestion_run_id", "raw_record_reference",
)

_SCHEMA: dict[str, Any] = {
    "canonical_symbol": pl.Utf8,
    "isin": pl.Utf8,
    "provider": pl.Utf8,
    "provider_symbol": pl.Utf8,
    "provider_security_id": pl.Utf8,
    "period_label": pl.Utf8,
    "period_year": pl.Utf8,
    "period_type": pl.Utf8,
    "period_start": pl.Date,
    "period_end": pl.Date,
    "statement_type": pl.Utf8,
    "field_label": pl.Utf8,
    "value": pl.Float64,
    "presence": pl.Utf8,
    "consolidation": pl.Utf8,
    "currency": pl.Utf8,
    "unit_scale": pl.Int64,
    "unit_scale_reason": pl.Utf8,
    "source_url": pl.Utf8,
    "source_reference": pl.Utf8,
    "retrieved_at": pl.Utf8,
    "ingestion_run_id": pl.Utf8,
    "raw_record_reference": pl.Utf8,
}


class ObservationValidationError(AssertionError):
    """A structural problem in observations about to be written.

    Structural only: a missing provider, a duplicate key, a value present on a
    row that claims to have none. Source oddities — an unstated unit, a null
    figure — are *recorded*, never rejected, because they are what the source
    said.
    """


@dataclass(frozen=True)
class WriteReport:
    layer: str
    path: Path
    rows: int
    bytes_written: int

    def summary(self) -> dict[str, object]:
        return {
            "layer": self.layer,
            "path": str(self.path),
            "rows": self.rows,
            "bytes": self.bytes_written,
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_raw(
    warehouse: Warehouse,
    provider: str,
    symbol: str,
    body: str,
    request_meta: dict[str, Any],
) -> WriteReport:
    """The page exactly as received, plus how it was asked for.

    The digest in the filename is of the body, so an unchanged page rewrites
    the same file rather than accumulating copies of itself.
    """
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    directory = warehouse.raw / RAW_SUBDIR / provider / symbol
    directory.mkdir(parents=True, exist_ok=True)
    page = directory / f"{digest[:16]}.html"
    page.write_text(body, encoding="utf-8")
    (directory / f"{digest[:16]}.request.json").write_text(
        json.dumps(
            {**request_meta, "sha256": digest, "captured_at": _now()},
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    return WriteReport("raw", page, 1, len(body.encode("utf-8")))


def write_bronze(
    warehouse: Warehouse,
    provider: str,
    symbol: str,
    parsed: dict[str, Any],
    raw_reference: str,
) -> WriteReport:
    """The provider's own object, parsed but not reshaped."""
    directory = warehouse.bronze / BRONZE_SUBDIR / provider
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{symbol}.json"
    payload = json.dumps(
        {
            "provider": provider,
            "symbol": symbol,
            "captured_at": _now(),
            "raw_record_reference": raw_reference,
            "object": parsed,
        },
        ensure_ascii=False, indent=1,
    )
    path.write_text(payload, encoding="utf-8")
    return WriteReport("bronze", path, len(parsed.get("periods") or []), len(payload))


def validate(observations: Sequence[Any]) -> None:
    """Structural checks. Raises rather than writing something incoherent."""
    if not observations:
        raise ObservationValidationError("refusing to write zero observations")

    seen: dict[tuple[str, ...], int] = {}
    for index, observation in enumerate(observations):
        if not observation.provider:
            raise ObservationValidationError(f"row {index} has no provider")
        if not observation.canonical_symbol:
            raise ObservationValidationError(f"row {index} has no canonical_symbol")
        if not observation.field_label:
            raise ObservationValidationError(f"row {index} has no field_label")
        key = tuple(str(part) for part in observation.key())
        if key in seen:
            raise ObservationValidationError(
                f"duplicate observation for {key}: rows {seen[key]} and {index}. "
                "One provider reports one figure per (period, statement, field); "
                "two rows means the parser double-counted."
            )
        seen[key] = index

    providers = {o.provider for o in observations}
    if len(providers) != 1:
        raise ObservationValidationError(
            f"a single silver file holds one provider; got {sorted(providers)}. "
            "Blending providers in storage is what makes attribution impossible."
        )


def observations_to_frame(observations: Sequence[Any]) -> pl.DataFrame:
    """Typed frame in the fixed column order."""
    validate(observations)
    rows = []
    for observation in observations:
        summary = observation.summary()
        rows.append(
            {
                **{k: summary.get(k) for k in COLUMNS},
                "period_start": observation.period_start,
                "period_end": observation.period_end,
            }
        )
    return pl.DataFrame(rows, schema=_SCHEMA).select(COLUMNS)


def write_silver(
    warehouse: Warehouse,
    provider: str,
    symbol: str,
    observations: Sequence[Any],
) -> WriteReport:
    """One Parquet file per (provider, company). Replaces itself on rerun."""
    frame = observations_to_frame(observations)
    directory = warehouse.silver / SILVER_SUBDIR / f"provider={provider}"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{symbol}.parquet"
    frame.write_parquet(path)
    return WriteReport("silver", path, frame.height, path.stat().st_size)
