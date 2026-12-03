"""Raw JSON -> bronze Parquet -> silver Parquet, for the index history.

The first dataset through the new architecture, and the one that proves the
shape works end to end. The collected JSON stays exactly where it is: it is
the raw evidence, the migration only reads it.

    egx_data/index_history/case30.json          (raw, preserved)
        -> egx_data/bronze/indices/index=CASE30/data.parquet
        -> egx_data/silver/index_daily/index_daily.parquet
        -> DuckDB view

**The one transformation that is not a rename**: EGX writes ``0`` for a high
or low it never published, and this maps those to null. Measured on the
collected data — CASE30 has 1,823 such rows, all before 2005-05-12; CASE30USD
has 6,991, which is every row it has. Left as zero they are false prices that
fail ``high >= close``; as null they are an honest absence.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import polars as pl

from warehouse.layout import Warehouse
from warehouse.manifest import DatasetManifest, now_iso
from warehouse.validation.index_schemas import (
    FLAG_OHLC,
    MISSING_SENTINEL,
    validate_index_daily,
)

#: The collected files, and the logical index each represents. CASE30 and
#: CASE30USD are separate logical indexes, never two currencies of one row.
INDEX_SOURCES: dict[str, str] = {
    "CASE30": "egx_data/index_history/case30.json",
    "CASE30USD": "egx_data/index_history/case30usd.json",
}

SOURCE_NAME = "EGX BFF index-since-inception"


@dataclass(frozen=True)
class MigrationResult:
    index_name: str
    rows: int
    first_date: str
    last_date: str
    duplicates: int
    null_high: int
    null_low: int
    flagged: int
    bronze_path: str
    manifest_path: str

    def summary(self) -> dict[str, object]:
        return {
            "index": self.index_name, "rows": self.rows,
            "first_date": self.first_date, "last_date": self.last_date,
            "duplicates": self.duplicates,
            "null_high": self.null_high, "null_low": self.null_low,
            "flagged_ohlc_inconsistent": self.flagged,
            "bronze": self.bronze_path, "manifest": self.manifest_path,
        }


def _rows_of(document: dict[str, object]) -> list[dict[str, object]]:
    """The row list, whatever the collector called it."""
    for key in ("data", "rows", "items", "downloadedRows"):
        value = document.get(key)
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
    raise ValueError(
        f"no row list found; top-level keys were {sorted(document)}"
    )


def normalize_index_rows(
    rows: list[dict[str, object]], index_name: str, run_id: str
) -> pl.DataFrame:
    """Source records to the bronze schema. Renames and the 0 -> null map."""
    frame = pl.DataFrame(
        {
            "index_name": [index_name] * len(rows),
            "trade_date": [str(r.get("indexDay", ""))[:10] for r in rows],
            "open": [_f(r.get("indexOpen")) for r in rows],
            "high": [_f(r.get("high")) for r in rows],
            "low": [_f(r.get("low")) for r in rows],
            "close": [_f(r.get("indexClose")) for r in rows],
            "change": [_f(r.get("change")) for r in rows],
            "change_pct": [_f(r.get("changePer")) for r in rows],
            "source": [SOURCE_NAME] * len(rows),
            "ingestion_run_id": [run_id] * len(rows),
        }
    )
    return frame.with_columns(
        pl.col("trade_date").str.to_date("%Y-%m-%d"),
        # EGX's missing marker for the intraday extremes only. `open` and
        # `close` are left alone: a zero there would be a real anomaly and
        # should fail validation rather than be quietly hidden.
        pl.when(pl.col("high") == MISSING_SENTINEL).then(None).otherwise(pl.col("high")).alias("high"),
        pl.when(pl.col("low") == MISSING_SENTINEL).then(None).otherwise(pl.col("low")).alias("low"),
    ).sort("trade_date")


def _f(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def migrate_index(
    index_name: str,
    source_path: Path,
    warehouse: Warehouse,
    run_id: str | None = None,
) -> MigrationResult:
    """One index: read raw, normalize, validate, write bronze, write manifest.

    Validation runs **before** the write. A dataset that fails an invariant
    does not reach Parquet, so the warehouse never contains data that its own
    schema rejects.
    """
    run_id = run_id or uuid.uuid4().hex[:12]
    document = json.loads(source_path.read_text(encoding="utf-8"))
    rows = _rows_of(document)
    frame = normalize_index_rows(rows, index_name, run_id)
    validated = validate_index_daily(frame)

    target = warehouse.bronze_index_daily(index_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Atomic: write beside, then replace. A reader never sees a half file.
    temporary = target.with_suffix(".parquet.tmp")
    validated.write_parquet(temporary)
    temporary.replace(target)

    dates = validated["trade_date"].to_list()
    null_high = int(validated["high"].is_null().sum())
    null_low = int(validated["low"].is_null().sum())
    flagged = int((validated["quality_flag"] == FLAG_OHLC).sum())

    notes: list[str] = []
    if null_high:
        share = null_high / len(dates)
        notes.append(
            f"{null_high} of {len(dates)} rows ({share:.0%}) have no intraday "
            "high; EGX published 0, which this stores as null. Absent at "
            "source, not lost in transit."
        )
    if flagged:
        notes.append(
            f"{flagged} rows flagged ohlc_inconsistent: EGX's own high/low "
            "contradicts its close. Retained and flagged rather than dropped — "
            "a hole in an index series is a worse distortion than a marked row."
        )
    reported = document.get("reportedTotalPages")
    calculated = document.get("calculatedTotalPages")
    if reported is not None and calculated is not None and reported != calculated:
        notes.append(
            f"collected against EGX pagination metadata that was wrong: "
            f"totalPages reported {reported}, {calculated} required."
        )

    manifest = DatasetManifest(
        dataset=f"index_daily_{index_name.lower()}",
        source=str(document.get("source") or SOURCE_NAME),
        layer="bronze",
        path=str(target),
        rows=len(dates),
        validated=True,
        ingestion_run_id=run_id,
        collected_at=now_iso(),
        first_date=str(min(dates)),
        last_date=str(max(dates)),
        duplicates=len(dates) - len(set(dates)),
        columns=tuple(validated.columns),
        notes=tuple(notes),
    )
    manifest_path = manifest.write(warehouse.manifests)

    return MigrationResult(
        index_name=index_name, rows=len(dates),
        first_date=str(min(dates)), last_date=str(max(dates)),
        duplicates=len(dates) - len(set(dates)),
        null_high=null_high, null_low=null_low, flagged=flagged,
        bronze_path=str(target), manifest_path=str(manifest_path),
    )


def build_silver_index_daily(warehouse: Warehouse) -> Path:
    """Union every bronze index partition into the silver analytical table."""
    parts = sorted((warehouse.bronze / "indices").glob("index=*/data.parquet"))
    if not parts:
        raise FileNotFoundError(
            f"no bronze index partitions under {warehouse.bronze / 'indices'}; "
            "run the migration first"
        )
    frame = pl.concat([pl.read_parquet(p) for p in parts]).sort(
        ["index_name", "trade_date"]
    )
    validated = validate_index_daily(frame)
    target = warehouse.silver_index_daily()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    validated.write_parquet(temporary)
    temporary.replace(target)
    return target


def migrate_all_indexes(
    warehouse: Warehouse, sources: dict[str, str] | None = None
) -> list[MigrationResult]:
    results: list[MigrationResult] = []
    for index_name, relative in (sources or INDEX_SOURCES).items():
        path = Path(relative)
        if not path.exists():
            continue
        results.append(migrate_index(index_name, path, warehouse))
    if results:
        build_silver_index_daily(warehouse)
    return results
