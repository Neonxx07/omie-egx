"""D6: bring the EGX30 history up to date from EGX's own index endpoint.

    .venv/bin/python tools/omie_index_refresh.py

One POST per index (CASE30 = EGX30 in EGP, CASE30USD = EGX30 in USD, EGX30_TR = EGX30
total return) to EGX's ``index-since-inception``, page 1 of 100 (newest first); an index
not held yet is backfilled once, all pages of 500 (count from ``totalCount``). The raw answer is kept unchanged in
``egx_data/index_history/refresh/<date>/<index>.json`` (+ .meta.json; never overwritten),
finished sessions are appended to ``silver/index_daily`` (``warehouse.index_refresh``), and
the history is checked against the nightly ``index-data`` snapshots where both exist.
Run nightly by the Eye. Exit 1 when an index could not be refreshed or a check disagrees.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import polars as pl  # noqa: E402

from warehouse.egx_http import HttpFetcher  # noqa: E402
from warehouse.eod import index_closes  # noqa: E402
from warehouse.index_refresh import append_index_rows, page_rows  # noqa: E402
from warehouse.staging import default_staging_root  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
URL = "https://beta.egx.com.eg/api/bff/egx/index-since-inception?indexName={name}"
#: EGX30 in EGP, EGX30 in USD, and EGX30 total return (EGX's ``EGX30_TR``; dividends
#: reinvested; history from 2009). The first run of an index not held yet backfills it.
INDEXES = ("CASE30", "CASE30USD", "EGX30_TR")
BACKFILL_PAGE = 500


def _keep_raw(name: str, body: str, captured: datetime, size: int = 100, page: int = 1) -> Path:
    folder = ROOT / "index_history" / "refresh" / captured.date().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    stem = name.lower() + ("" if page == 1 else f".p{page}")
    path, n = folder / f"{stem}.json", 2
    while path.exists():                                   # never overwrite a capture
        path, n = folder / f"{stem}.v{n}.json", n + 1
    path.write_text(body, encoding="utf-8")
    meta = {"captured_at": captured.isoformat(timespec="seconds"), "url": URL.format(name=name),
            "body": {"pageNumber": page, "pageSize": size},
            "sha256": hashlib.sha256(body.encode()).hexdigest()}
    path.with_name(path.name[:-5] + ".meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return path


def main() -> int:
    try:
        os.nice(10)
    except OSError:
        pass
    silver = ROOT / "silver" / "index_daily"
    problems: list[str] = []
    with HttpFetcher() as fetcher:
        for name in INDEXES:
            captured = datetime.now(timezone.utc)
            held = pl.read_parquet(silver / "index_daily.parquet", columns=["index_name"])
            backfill = name not in set(held["index_name"].to_list())
            size = BACKFILL_PAGE if backfill else 100
            status, body, _ = fetcher.fetch(URL.format(name=name),
                                            json_body={"pageNumber": 1, "pageSize": size})
            try:
                payload = json.loads(body)
            except ValueError:
                problems.append(f"{name}: HTTP {status}, not JSON ({body[:80]!r})")
                continue
            raw = _keep_raw(name, body, captured, size)
            if backfill:
                # Page count from totalCount, never totalPages (docs/EGX_PAGINATION.md).
                total = int(payload.get("totalCount") or 0)
                for number in range(2, math.ceil(total / size) + 1):
                    time.sleep(1.0)
                    _, more, _ = fetcher.fetch(URL.format(name=name),
                                               json_body={"pageNumber": number, "pageSize": size})
                    _keep_raw(name, more, datetime.now(timezone.utc), size, number)
                    payload["data"] += json.loads(more).get("data") or []
                got = len({str(r.get("indexDay")) for r in payload["data"]})
                print(f"{name}: backfill {got} unique sessions of totalCount {total}")
                if got != total:
                    problems.append(f"{name}: backfill got {got} of {total} sessions")
            try:
                rows, intraday = page_rows(payload, name, f"refresh-{uuid.uuid4().hex[:12]}", captured)
            except ValueError as exc:
                problems.append(f"{name}: {exc}")
                continue
            report = append_index_rows(silver, rows, name)
            print(f"{name}: page {report.page_rows} rows back to {report.reaches_back_to}; "
                  f"added {len(report.added)}"
                  + (f" ({report.added[0]} to {report.added[-1]})" if report.added else "")
                  + f"; duplicates {report.duplicates}; revisions {len(report.revisions)}"
                  + (f"; intraday skipped {intraday}" if intraday else "") + f"; raw {raw.name}")
            problems += [f"{name}: {g}" for g in report.gap_before]
            if report.revisions:
                problems.append(f"{name}: EGX changed held sessions {report.revisions[:5]} (kept apart)")

    # Cross-check: the nightly index-data snapshot closes against the refreshed history.
    table = pl.read_parquet(silver / "index_daily.parquet").filter(pl.col("index_name") == "CASE30")
    history = dict(zip(table["trade_date"].to_list(), table["close"].to_list()))
    snaps = index_closes([ROOT, default_staging_root() / "egx_data"])
    both = [d for d in snaps if d in history]
    off = [d for d in both if abs(snaps[d] - float(history[d])) > 0.005]
    print(f"check vs nightly index-data snapshots: {len(both)} sessions in both, {len(off)} differ"
          + (f" ({[str(d) for d in off[:5]]})" if off else ""))
    if off:
        problems.append(f"{len(off)} sessions differ from the nightly snapshots")
    print(f"EGX30 history held: {str(table['trade_date'].min())} to {str(table['trade_date'].max())}, "
          f"{table.height} sessions")
    for p in problems:
        print("PROBLEM: " + p)
    print("RESULT: " + ("OK" if not problems else "CHECK"))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
