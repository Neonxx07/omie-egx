"""D6: keep the EGX index history (``silver/index_daily``) current from EGX itself.

The history was collected once (2026-09-20) from EGX's ``index-since-inception`` endpoint
and then stopped. EGX answers that endpoint newest first: one page of 100 sessions covers
any gap shorter than about five months. This module turns such a page into rows exactly as
the original migration did (``migrate.normalize_index_rows``) and appends them.

Rules (as ADR 0057 for prices):

* **Append-only.** A (index, session) already held with the same values is a duplicate and
  skipped; with different values it goes to ``index_daily_revisions.parquet`` beside it,
  never replacing the held row.
* **Finished sessions only.** A session is appended only when the page was captured after
  15:00 Cairo on that day (before then the last row may be intraday).
* **Provenance.** Each row carries ``source`` and ``ingestion_run_id``; the raw page is kept
  unchanged under ``index_history/refresh/<date>/`` by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

from warehouse.migrate import normalize_index_rows

__all__ = ["RefreshReport", "append_index_rows", "page_rows"]

CAIRO = ZoneInfo("Africa/Cairo")
FINAL_AT = time(15, 0)
VALUE_COLUMNS = ("open", "high", "low", "close", "change", "change_pct")
#: Two values "agree" when within this (EGX prints two decimals).
TOLERANCE = 0.005


@dataclass
class RefreshReport:
    index_name: str
    page_rows: int = 0
    added: list[str] = field(default_factory=list)
    duplicates: int = 0
    revisions: list[str] = field(default_factory=list)
    intraday_skipped: list[str] = field(default_factory=list)
    gap_before: list[str] = field(default_factory=list)   # the page does not reach the held history
    reaches_back_to: str | None = None


def page_rows(payload: object, index_name: str, run_id: str,
              captured_at: datetime) -> tuple[pl.DataFrame, list[str]]:
    """(rows of finished sessions, sessions skipped as intraday) from one answer."""
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("no rows in the answer")
    frame = normalize_index_rows([r for r in rows if isinstance(r, dict)], index_name, run_id)
    local = captured_at.astimezone(CAIRO)
    skipped: list[str] = []
    if local.time() < FINAL_AT:
        skipped = [str(d) for d in frame["trade_date"].to_list() if d == local.date()]
        frame = frame.filter(pl.col("trade_date") != local.date())
    return frame, skipped


def _same(a: dict[str, object], b: dict[str, object]) -> bool:
    for name in VALUE_COLUMNS:
        x, y = a.get(name), b.get(name)
        if (x is None) != (y is None):
            return False
        if x is not None and y is not None and abs(float(x) - float(y)) > TOLERANCE:  # type: ignore[arg-type]
            return False
    return True


def append_index_rows(silver: Path, new: pl.DataFrame, index_name: str) -> RefreshReport:
    """Append ``new`` (one index) to ``silver/index_daily.parquet``; never overwrite."""
    report = RefreshReport(index_name, page_rows=new.height)
    new = new.unique("trade_date", keep="first", maintain_order=True)   # pages can overlap
    path = silver / "index_daily.parquet"
    table = pl.read_parquet(path)
    held = {r["trade_date"]: r for r in
            table.filter(pl.col("index_name") == index_name).iter_rows(named=True)}
    last_held: date | None = max(held) if held else None
    if new.height:
        report.reaches_back_to = str(new["trade_date"].min())
    add: list[dict[str, object]] = []
    revise: list[dict[str, object]] = []
    for row in new.sort("trade_date").iter_rows(named=True):
        day = row["trade_date"]
        if day in held:
            if _same(held[day], row):
                report.duplicates += 1
            else:
                revise.append({**row, "quality_flag": "revision",
                               "replaces_run": held[day].get("ingestion_run_id")})
            continue
        add.append({**row, "quality_flag": "ok"})
    if add:
        frame = pl.DataFrame(add, schema=table.schema)
        pl.concat([table, frame], how="vertical").sort(["index_name", "trade_date"]).write_parquet(path)
        report.added = [str(r["trade_date"]) for r in add]
        first_new: date = new["trade_date"].min()  # type: ignore[assignment]
        if last_held is not None and first_new > last_held:
            report.gap_before = [f"the page starts {first_new}, after the last held session {last_held}"]
    if revise:
        rpath = silver / "index_daily_revisions.parquet"
        schema = pl.Schema([*table.schema.items(), ("replaces_run", pl.Utf8())])
        frame = pl.DataFrame(revise, schema=schema)
        old = pl.read_parquet(rpath) if rpath.exists() else pl.DataFrame(schema=schema)
        pl.concat([old, frame], how="vertical").write_parquet(rpath)
        report.revisions = [str(r["trade_date"]) for r in revise]
    return report
