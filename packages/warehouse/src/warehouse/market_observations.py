"""Land provider market observations in the warehouse.

Silver holds **quoted state with its freshness attached**. It deliberately
does *not* go into ``silver/daily_prices``: that dataset is keyed by
``(isin, trade_date)``, and an observation whose provider states no date has
no trade_date to key on. Writing one there would require inventing the date,
which is the exact error this pipeline exists to prevent.

So undated observations live in ``silver/market_observations``, partitioned
by provider, carrying ``market_date = null`` and a ``delay_class`` that says
why. Promotion into ``daily_prices`` is a separate, deliberate step that
happens only once a date has been *established* against a reference.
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
    "COLUMNS",
    "MarketObservationValidationError",
    "SILVER_SUBDIR",
    "market_observations_to_frame",
    "write_market_bronze",
    "write_market_raw",
    "write_market_silver",
]

SILVER_SUBDIR = "market_observations"
BRONZE_SUBDIR = "prices"
RAW_SUBDIR = "marketdata"

COLUMNS: tuple[str, ...] = (
    "canonical_symbol", "isin", "provider", "provider_symbol", "provider_name_raw",
    "market_date", "provider_timestamp", "retrieved_at", "delay_class", "delay_note",
    "open", "high", "low", "last", "previous_close", "change", "change_percent",
    "volume", "turnover", "trades", "vwap",
    "best_bid_price", "best_bid_quantity", "best_ask_price", "best_ask_quantity",
    "last_trade_quantity",
    "currency", "source_url", "source_reference",
    "ingestion_run_id", "raw_record_reference",
    "quality_flags",
)

_SCHEMA: dict[str, Any] = {
    "canonical_symbol": pl.Utf8, "isin": pl.Utf8, "provider": pl.Utf8,
    "provider_symbol": pl.Utf8, "provider_name_raw": pl.Utf8,
    "market_date": pl.Date, "provider_timestamp": pl.Utf8, "retrieved_at": pl.Utf8,
    "delay_class": pl.Utf8, "delay_note": pl.Utf8,
    "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "last": pl.Float64,
    "previous_close": pl.Float64, "change": pl.Float64, "change_percent": pl.Float64,
    "volume": pl.Float64, "turnover": pl.Float64, "trades": pl.Float64, "vwap": pl.Float64,
    "best_bid_price": pl.Float64, "best_bid_quantity": pl.Float64,
    "best_ask_price": pl.Float64, "best_ask_quantity": pl.Float64,
    "last_trade_quantity": pl.Float64,
    "currency": pl.Utf8, "source_url": pl.Utf8, "source_reference": pl.Utf8,
    "ingestion_run_id": pl.Utf8, "raw_record_reference": pl.Utf8,
    "quality_flags": pl.Utf8,
}


class MarketObservationValidationError(AssertionError):
    """A structural problem in observations about to be written.

    Structural only. A provider's own OHLC inconsistency is **flagged, not
    rejected** — it is a true fact about that provider, and dropping the row
    would hide it.
    """


@dataclass(frozen=True)
class WriteReport:
    layer: str
    path: Path
    rows: int

    def summary(self) -> dict[str, object]:
        return {"layer": self.layer, "path": str(self.path), "rows": self.rows}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_market_raw(
    warehouse: Warehouse, provider: str, body: str, request_meta: dict[str, Any]
) -> WriteReport:
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    directory = warehouse.raw / RAW_SUBDIR / provider
    directory.mkdir(parents=True, exist_ok=True)
    page = directory / f"{digest[:16]}.html"
    page.write_text(body, encoding="utf-8")
    (directory / f"{digest[:16]}.request.json").write_text(
        json.dumps({**request_meta, "sha256": digest, "captured_at": _now()},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return WriteReport("raw", page, 1)


def write_market_bronze(
    warehouse: Warehouse, provider: str, rows: list[dict[str, Any]], raw_reference: str
) -> WriteReport:
    directory = warehouse.bronze / BRONZE_SUBDIR / provider
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "snapshot.json"
    path.write_text(
        json.dumps(
            {"provider": provider, "captured_at": _now(),
             "raw_record_reference": raw_reference, "rows": rows},
            ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return WriteReport("bronze", path, len(rows))


def validate(observations: Sequence[Any]) -> None:
    if not observations:
        raise MarketObservationValidationError("refusing to write zero observations")
    seen: dict[tuple[str, str, str], int] = {}
    for index, observation in enumerate(observations):
        if not observation.provider:
            raise MarketObservationValidationError(f"row {index} has no provider")
        if not observation.canonical_symbol:
            raise MarketObservationValidationError(f"row {index} has no canonical_symbol")
        key = (
            observation.provider,
            observation.canonical_symbol,
            observation.market_date.isoformat() if observation.market_date else "undated",
        )
        if key in seen:
            raise MarketObservationValidationError(
                f"duplicate observation for {key}: rows {seen[key]} and {index}"
            )
        seen[key] = index
    providers = {o.provider for o in observations}
    if len(providers) != 1:
        raise MarketObservationValidationError(
            f"a single silver file holds one provider; got {sorted(providers)}"
        )


def market_observations_to_frame(observations: Sequence[Any]) -> pl.DataFrame:
    """Typed frame, with each provider's own inconsistencies flagged in place."""
    validate(observations)
    rows = []
    for observation in observations:
        summary = observation.summary()
        problems = observation.ohlc_consistent()
        rows.append(
            {
                **{k: summary.get(k) for k in COLUMNS if k != "quality_flags"},
                "market_date": observation.market_date,
                "quality_flags": "; ".join(problems) if problems else None,
            }
        )
    return pl.DataFrame(rows, schema=_SCHEMA).select(COLUMNS)


def write_market_silver(
    warehouse: Warehouse, provider: str, observations: Sequence[Any]
) -> WriteReport:
    frame = market_observations_to_frame(observations)
    directory = warehouse.silver / SILVER_SUBDIR / f"provider={provider}"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "snapshot.parquet"
    frame.write_parquet(path)
    return WriteReport("silver", path, frame.height)
