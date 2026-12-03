"""The listed universe, as observed — not as asserted.

``market-watch`` lists every security EGX quotes, with its ISIN, sector,
currency and index memberships. It is the obvious universe source, and it has
one property that decides how it may be stored: **it lists only what is
listed today.** A company that delisted last year is not in it.

ADR 0041 records why that matters. A universe built from a current list omits
exactly the companies that failed, and the bias is one-directional and
concentrated in the events this project studies. So this module does not
build "the universe". It records **observations**: security *X* was quoted on
session *S*, with these attributes. Each daily capture adds a dated
observation, and a company that stops appearing stops being observed — which
is evidence, not a deletion.

Two tables come out:

``silver/securities/observations.parquet``
    one row per (isin, observed_session). The point-in-time record.
``silver/securities/securities.parquet``
    one row per ISIN, its latest attributes plus first and last session
    observed. A convenience view over the observations, **survivor-biased by
    construction** until the observations span the period being studied.

**The session date comes from ``writeTime``, never ``lastTradeDate``.**
`EGX_ENDPOINT_INVENTORY.md` measured ``lastTradeDate`` lagging the prices by
one trading session. It is kept, renamed ``last_trade_date_reported``, so
nobody mistakes it for the session the row describes.

Nothing is inferred. A ticker is derived only from a Reuters code of the form
``XXXX.CA``; anything else leaves it null. A currency is mapped only from the
two labels EGX actually uses; anything else is null with the label kept.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from warehouse.layout import Warehouse

__all__ = [
    "INDEX_FLAGS",
    "UniverseResult",
    "build_universe",
    "normalize_market_watch",
    "session_from_write_time",
    "ticker_from_reuters",
]

SOURCE_NAME = "EGX BFF market-watch"

#: EGX's index-membership flags, as (source field, column). ``Y``/``N`` map
#: to booleans; an absent flag stays null, because "not stated" is not "not a
#: member".
INDEX_FLAGS: tuple[tuple[str, str], ...] = (
    ("case30", "in_egx30"),
    ("egx30Cap", "in_egx30_capped"),
    ("egx50", "in_egx50"),
    ("egx70", "in_egx70"),
    ("egx100", "in_egx100"),
    ("egx20", "in_egx20"),
    ("egxSp", "in_egx_sp"),
    ("djeg20", "in_djeg20"),
    ("tamayuz", "in_tamayuz"),
    ("shariah", "in_shariah"),
)

#: The currency labels EGX uses in ``curr``, and nothing else.
CURRENCY_LABELS = {"Egyptian Pound": "EGP", "US Dollar ($)": "USD"}

#: ``symbolType`` codes observed in market-watch.
SECURITY_TYPES = {"C": "equity", "B": "bond"}


def session_from_write_time(write_time: object) -> date | None:
    """``202610071534`` -> 2026-10-07. None for anything malformed."""
    text = str(write_time or "")
    if len(text) < 8 or not text[:8].isdigit():
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except ValueError:
        return None


def ticker_from_reuters(code: object) -> str | None:
    """``COMI.CA`` -> ``COMI``. Anything not of that shape -> None.

    EGX's data carries at least one code with a trailing dot (``NDRL.CA.``),
    which is tolerated; a bond's code (``EGBKRSK01CV``) is not a ticker and
    gets none.
    """
    text = str(code or "").strip().rstrip(".")
    if not text.endswith(".CA"):
        return None
    ticker = text[:-3]
    return ticker if ticker.isalnum() and ticker.isupper() else None


def _flag(value: object) -> bool | None:
    if value == "Y":
        return True
    if value == "N":
        return False
    return None


def _num(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def normalize_market_watch(
    rows: list[dict[str, Any]], capture_date: str, run_id: str
) -> list[dict[str, Any]]:
    """Source rows to observation records. Pure; no I/O, no polars.

    A row without an ISIN or without a readable ``writeTime`` is dropped here
    and **counted by the caller** — it cannot be keyed, and keying it on
    something else would invent an identity or a date.
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        isin = str(row.get("isin") or "").strip()
        session = session_from_write_time(row.get("writeTime"))
        if not isin or session is None:
            continue
        label = row.get("curr")
        record: dict[str, Any] = {
            "isin": isin,
            "observed_session": session,
            "ticker": ticker_from_reuters(row.get("reuters")),
            "reuters_code": row.get("reuters"),
            "sec_id": row.get("secId"),
            "name_en": row.get("name"),
            "name_ar": row.get("nameA"),
            "sector_en": row.get("sector"),
            "sector_ar": row.get("sectorA"),
            "security_type": SECURITY_TYPES.get(str(row.get("symbolType") or "")),
            "symbol_type_reported": row.get("symbolType"),
            "market_code": row.get("marketCode"),
            "currency": CURRENCY_LABELS.get(str(label)) if label else None,
            "currency_label": label,
            "market_cap_reported": _num(row.get("mc")),
            "net_profit_reported": _num(row.get("netProfit")),
            "last_trade_date_reported": str(row.get("lastTradeDate") or "")[:10] or None,
            "capture_date": capture_date,
            "source": SOURCE_NAME,
            "ingestion_run_id": run_id,
        }
        for source_field, column in INDEX_FLAGS:
            record[column] = _flag(row.get(source_field))
        out.append(record)
    return out


@dataclass(frozen=True)
class UniverseResult:
    captures_read: int
    observations: int
    securities: int
    equities: int
    sessions: tuple[str, ...]
    dropped_rows: int
    observations_path: str
    securities_path: str

    def summary(self) -> dict[str, object]:
        return {
            "captures_read": self.captures_read,
            "observations": self.observations,
            "securities": self.securities,
            "equities": self.equities,
            "sessions": list(self.sessions),
            "dropped_rows": self.dropped_rows,
            "observations_path": self.observations_path,
            "securities_path": self.securities_path,
        }


def _captures(warehouse: Warehouse) -> list[tuple[str, Path]]:
    daily = warehouse.raw / "daily"
    if not daily.is_dir():
        return []
    return sorted(
        (p.parent.name, p) for p in daily.glob("*/market-watch.json") if p.is_file()
    )


def build_universe(warehouse: Warehouse, run_id: str | None = None) -> UniverseResult:
    """Every market-watch capture -> observations -> latest-per-ISIN.

    Rebuilt from all raw captures each time rather than appended to, so the
    silver tables are always a pure function of raw and a corrected parser
    reprocesses history without a migration.
    """
    import polars as pl

    from warehouse.manifest import DatasetManifest, now_iso
    from warehouse.validation.security_schemas import (
        validate_securities,
        validate_security_observations,
    )

    run_id = run_id or uuid.uuid4().hex[:12]
    captures = _captures(warehouse)
    if not captures:
        raise FileNotFoundError(
            f"no market-watch captures under {warehouse.raw / 'daily'}; "
            "run `omie-warehouse daily` (or --import-staged) first"
        )

    records: list[dict[str, Any]] = []
    dropped = 0
    for capture_date, path in captures:
        document = json.loads(path.read_text(encoding="utf-8"))
        rows = (document.get("data") or {}).get("data") or []
        normalized = normalize_market_watch(rows, capture_date, run_id)
        dropped += len(rows) - len(normalized)
        records.extend(normalized)

    observations = (
        pl.DataFrame(records, infer_schema_length=None)
        # The same session can be captured twice (a re-run, a weekend capture
        # of Thursday's close). Keep the latest capture of each session.
        .sort(["isin", "observed_session", "capture_date"])
        .unique(subset=["isin", "observed_session"], keep="last", maintain_order=True)
    )
    observations = validate_security_observations(observations)

    spans = observations.group_by("isin").agg(
        pl.col("observed_session").min().alias("first_observed_session"),
        pl.col("observed_session").max().alias("last_observed_session"),
        pl.len().alias("sessions_observed"),
    )
    securities = (
        observations.sort("observed_session")
        .group_by("isin", maintain_order=True)
        .last()
        .join(spans, on="isin")
        .drop("observed_session")
        .sort("isin")
    )
    securities = validate_securities(securities)

    obs_path = warehouse.silver_security_observations()
    sec_path = warehouse.silver_securities()
    for frame, target in ((observations, obs_path), (securities, sec_path)):
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".parquet.tmp")
        frame.write_parquet(temporary)
        temporary.replace(target)

    sessions = tuple(sorted({str(s) for s in observations["observed_session"].to_list()}))
    equities = int((securities["security_type"] == "equity").sum())
    notes = [
        "SURVIVOR-BIASED until observations span the study period: market-watch "
        "lists only securities quoted on the capture day. A company that "
        "delisted before the first capture is absent, not filtered (ADR 0041).",
        f"{len(sessions)} session(s) observed, {sessions[0]} .. {sessions[-1]}. "
        "observed_session is taken from writeTime; lastTradeDate lags it by one "
        "session and is kept only as last_trade_date_reported.",
        "market_cap_reported is as published; its currency is not stated for "
        "USD-quoted securities and is not inferred.",
    ]
    if dropped:
        notes.append(f"{dropped} source row(s) had no ISIN or no readable writeTime "
                     "and could not be keyed.")
    for name, frame, path in (
        ("security_observations", observations, obs_path),
        ("securities", securities, sec_path),
    ):
        DatasetManifest(
            dataset=name, source=SOURCE_NAME, layer="silver", path=str(path),
            rows=frame.height, validated=True, ingestion_run_id=run_id,
            collected_at=now_iso(), first_date=sessions[0], last_date=sessions[-1],
            duplicates=0, columns=tuple(frame.columns), notes=tuple(notes),
        ).write(warehouse.manifests)

    return UniverseResult(
        captures_read=len(captures), observations=observations.height,
        securities=securities.height, equities=equities, sessions=sessions,
        dropped_rows=dropped, observations_path=str(obs_path),
        securities_path=str(sec_path),
    )
