"""One table for what every agent sees, so the blend reads evidence, not code paths.

A finding is a sentence built from figures, the source those figures came from,
and the day the market could know it. The blend may only use findings whose
``known_at`` has passed (no look-ahead). The table is keyed by a stable id, so a
re-run updates a finding instead of duplicating it.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import polars as pl

__all__ = ["KINDS", "TIERS", "Finding", "finding_id", "read_findings", "validate", "write_findings"]

KINDS = ("fundamental", "event", "movement", "macro")
TIERS = ("direct", "indirect", "none")

#: Fixed types keep a table written today identical to one written tomorrow.
SCHEMA = {
    "finding_id": pl.Utf8,
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "agent": pl.Utf8,
    "kind": pl.Utf8,
    "check": pl.Utf8,
    "claim": pl.Utf8,
    "figures_json": pl.Utf8,
    "period_to": pl.Date,
    "known_at": pl.Date,
    "source": pl.Utf8,
    "source_sha256": pl.Utf8,
    "evidence_tier": pl.Utf8,
    "first_written_at": pl.Utf8,
    "last_written_at": pl.Utf8,
}

TABLE = Path("silver") / "findings" / "findings.parquet"


@dataclass(frozen=True)
class Finding:
    isin: str
    ticker: str
    agent: str          # e.g. "fundamentals"
    kind: str           # one of KINDS
    check: str          # short id, e.g. "cfo_below_net_income_2y"
    claim: str          # one plain-English sentence built from the figures
    figures: Mapping[str, float]   # from data only
    period_to: date | None
    known_at: date      # when the market could know it
    source: str         # table or file the figures came from
    source_sha256: str  # sha256 of the source rows/file ("" if not available)
    evidence_tier: str  # one of TIERS


def finding_id(f: Finding) -> str:
    """Stable id from what the finding is about, so a re-run updates rather than duplicates."""
    period = f.period_to.isoformat() if f.period_to is not None else ""
    return hashlib.sha256(f"{f.isin}|{f.agent}|{f.check}|{period}".encode()).hexdigest()[:16]


def validate(f: Finding) -> None:
    """Refuse a finding the blend could not read honestly."""
    if f.kind not in KINDS:
        raise ValueError(f"{f.isin} {f.check}: unknown kind {f.kind!r}")
    if f.evidence_tier not in TIERS:
        raise ValueError(f"{f.isin} {f.check}: unknown evidence tier {f.evidence_tier!r}")
    if not f.claim.strip():
        raise ValueError(f"{f.isin} {f.check}: the claim is empty")
    if f.period_to is not None and f.known_at < f.period_to:
        raise ValueError(f"{f.isin} {f.check}: known_at {f.known_at} is before period_to {f.period_to}")
    for name, value in f.figures.items():
        if not math.isfinite(value):
            raise ValueError(f"{f.isin} {f.check}: figure {name!r} is {value!r}, not a finite number")


def _typed(frame: pl.DataFrame) -> pl.DataFrame:
    """Read any older table into today's columns, so a missing column is null, not an error."""
    for column, dtype in SCHEMA.items():
        if column not in frame.columns:
            frame = frame.with_columns(pl.lit(None, dtype=dtype).alias(column))
    return frame.select([pl.col(column).cast(dtype).alias(column) for column, dtype in SCHEMA.items()])


def _write(frame: pl.DataFrame, path: Path) -> None:
    """Write atomically: a crash cannot leave a half-written table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.write_parquet(temporary)
    os.replace(temporary, path)


def write_findings(root: Path, findings: Sequence[Finding], *, now: datetime) -> dict[str, int]:
    """Add new findings and update known ones; the first write of a finding is kept."""
    unique: dict[str, Finding] = {}
    for f in findings:
        validate(f)
        unique[finding_id(f)] = f

    path = root / TABLE
    existing = _typed(pl.read_parquet(path)) if path.exists() else pl.DataFrame(schema=SCHEMA)
    rows = {str(row["finding_id"]): row for row in existing.to_dicts()}
    stamp = now.isoformat()
    added = updated = 0
    for fid, f in unique.items():
        row = {
            "finding_id": fid,
            "isin": f.isin,
            "ticker": f.ticker,
            "agent": f.agent,
            "kind": f.kind,
            "check": f.check,
            "claim": f.claim,
            "figures_json": json.dumps(dict(f.figures), sort_keys=True, allow_nan=False),
            "period_to": f.period_to,
            "known_at": f.known_at,
            "source": f.source,
            "source_sha256": f.source_sha256,
            "evidence_tier": f.evidence_tier,
            "first_written_at": stamp,
            "last_written_at": stamp,
        }
        if fid in rows:
            row["first_written_at"] = rows[fid].get("first_written_at") or stamp
            updated += 1
        else:
            added += 1
        rows[fid] = row

    _write(pl.DataFrame(list(rows.values()), schema=SCHEMA), path)
    return {"added": added, "updated": updated}


def read_findings(root: Path, *, as_of: date | None = None) -> pl.DataFrame:
    """The findings table, hiding anything the market could not know by ``as_of``."""
    path = root / TABLE
    if not path.exists():
        return pl.DataFrame(schema=SCHEMA)
    frame = _typed(pl.read_parquet(path))
    if as_of is not None:
        frame = frame.filter(pl.col("known_at") <= as_of)
    return frame
