"""D1: load EGX market-watch snapshots into the whole-market end-of-day table.

    .venv/bin/python tools/omie_eod.py            # load what is new, report coverage
    .venv/bin/python tools/omie_eod.py --report   # also print every session's coverage

Reads the repository warehouse and the scheduled capture's staging warehouse
(~/Library/Application Support/OMIE/egx_data). Writes ``egx_data/silver/eod_prices/``
(append-only), ``egx_data/manifests/eod_load_<date>.json``, one dated universe file per
session (``silver/eod_prices/universe/``) and one run record per attempt in
``egx_data/manifests/eod_runs.jsonl``. Every run ends in one state: success, partial,
failed, no_expected_session or awaiting_source (``warehouse.eod.run_state``). Exit code 0
for success / no session expected / awaiting the source, 1 partial, 2 failed. No network.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from warehouse.eod import (
    CAIRO,
    NORMALIZATION_VERSION,
    PROVIDER,
    expected_session,
    load_eod,
    run_state,
    universe,
)
from warehouse.staging import default_staging_root

ROOT = Path(__file__).resolve().parent.parent / "egx_data"


def equities(root: Path) -> set[str]:
    files = glob.glob(str(root / "silver" / "securities" / "**" / "*.parquet"), recursive=True)
    if not files:
        return set()
    table = pl.concat([pl.read_parquet(f, columns=["isin", "security_type"]) for f in files],
                      how="vertical_relaxed")
    return set(table.filter(pl.col("security_type") == "equity")["isin"].drop_nulls().to_list())


def securities_master(root: Path) -> pl.DataFrame | None:
    path = root / "silver" / "securities" / "securities.parquet"
    return pl.read_parquet(path) if path.exists() else None


def _known_gaps(path: Path, missed: list[str]) -> tuple[list[str], list[str]]:
    """(known before this run, newly missed). A missed session is new once, then known."""
    try:
        known = set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        known = set()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(known | set(missed)), indent=1), encoding="utf-8")
    return sorted(known), sorted(set(missed) - known)


def load(argv: list[str] | None = None) -> dict[str, Any]:
    """One load run; returns its run record (also appended to ``manifests/eod_runs.jsonl``)."""
    parser = argparse.ArgumentParser(description="Load EGX end-of-day prices. No network.")
    parser.add_argument("--report", action="store_true", help="print every session's coverage")
    parser.add_argument("--trigger", default="manual", choices=("manual", "scheduled"),
                        help="who started the run (recorded)")
    args = parser.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass

    started = datetime.now(timezone.utc)
    record: dict[str, Any] = {
        "started_at": started.isoformat(timespec="seconds"), "trigger": args.trigger,
        "provider": PROVIDER, "normalization_version": NORMALIZATION_VERSION,
        "expected_session": expected_session(started).isoformat()}
    report = None
    latest: date | None = None
    table = pl.DataFrame()
    new_gaps: list[str] = []
    error = None
    try:
        roots = [ROOT, default_staging_root() / "egx_data"]
        silver = ROOT / "silver" / "eod_prices"
        report = load_eod([r for r in roots if r.exists()], silver, equities=equities(ROOT))
        stamp = datetime.now(CAIRO).strftime("%Y-%m-%dT%H%M")
        manifest = ROOT / "manifests" / f"eod_load_{stamp}.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(report.summary(), indent=1), encoding="utf-8")
        record["manifest"] = str(manifest.relative_to(ROOT))

        print(f"snapshots read {report.snapshots_read}; skipped {len(report.snapshots_skipped)}; "
              f"rows added {report.rows_added}; duplicates {report.duplicates}; "
              f"revisions {report.revisions}"
              + (f"; same ISIN twice in a snapshot {report.duplicate_in_snapshot}"
                 if report.duplicate_in_snapshot else ""))
        for cov in report.coverage if args.report else report.coverage[-3:]:
            state = "complete" if cov.complete else f"PARTIAL ({cov.rows} rows of {cov.total_count})"
            print(f"  {cov.session}: {cov.rows} traded securities, {state}; "
                  f"{len(cov.not_traded)} of the {cov.listed_before} listed before did not trade"
                  + (f"; departed {', '.join(cov.departed)}" if cov.departed else ""))
        if report.flagged:
            print("  flags: " + ", ".join(f"{k} {v}" for k, v in sorted(report.flagged.items())))
        if report.missed_sessions:
            print(f"  sessions not held (missed or holiday): {', '.join(report.missed_sessions)}; "
                  f"{report.recovered_closes} close-only values recovered apart")
        print(f"manifest: {manifest}")

        known, new_gaps = _known_gaps(silver / "known_gaps.json", report.missed_sessions)
        if known:
            print(f"  known gaps (sessions lost earlier): {', '.join(known)}")
        table_path = silver / "eod_prices.parquet"
        if table_path.exists():
            table = pl.read_parquet(table_path)
            newest = table["session"].max()
            latest = newest if isinstance(newest, date) else None
        if latest is not None:
            # One dated universe file per session held; never rewritten.
            folder = silver / "universe"
            target = folder / f"universe_{latest}.parquet"
            if not target.exists():
                folder.mkdir(parents=True, exist_ok=True)
                universe(table, securities_master(ROOT), latest).write_parquet(target)
                print(f"universe: {target.name}")
        record.update({
            "rows_added": report.rows_added, "duplicates": report.duplicates,
            "revisions": report.revisions, "sessions_loaded": report.sessions_loaded,
            "coverage": [{"session": c.session, "rows": c.rows, "total_count": c.total_count,
                          "complete": c.complete} for c in report.coverage],
            "newly_missed": new_gaps, "flagged": report.flagged,
            "latest_capture": report.latest_capture})
    except Exception as exc:  # noqa: BLE001 - a failed run is recorded, not lost
        error = f"{type(exc).__name__}: {exc}"[:300]
    finished = datetime.now(timezone.utc)
    state, reason = run_state(report, latest, finished, new_gaps=new_gaps, error=error)
    record.update({"finished_at": finished.isoformat(timespec="seconds"),
                   "latest_held": latest.isoformat() if latest else None,
                   "state": state, "reason": reason})
    runs = ROOT / "manifests" / "eod_runs.jsonl"
    runs.parent.mkdir(parents=True, exist_ok=True)
    with runs.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")
    print(f"RESULT: {state.upper()} - {reason}")
    return record


def journal_hold(record: dict[str, Any]) -> str | None:
    """Why the forward journal must not run after this load, or None.

    It waits when the load failed, or when the newest session held was cut short (rows
    fewer than EGX's totalCount): signals and marks are never computed from a part-market
    session. Any other state is fine: the journal only reads sessions already held.
    """
    if record.get("state") == "failed":
        return f"load failed: {record.get('reason')}"
    latest = record.get("latest_held")
    for cov in record.get("coverage") or []:
        if cov.get("session") == latest and not cov.get("complete"):
            return f"session {latest} was cut short ({cov.get('rows')} of {cov.get('total_count')} rows)"
    return None


#: Exit codes: 0 when nothing is wrong (success, no session expected, waiting for EGX).
EXIT = {"success": 0, "no_expected_session": 0, "awaiting_source": 0, "partial": 1, "failed": 2}


def main(argv: list[str] | None = None) -> int:
    return EXIT[load(argv)["state"]]


if __name__ == "__main__":
    sys.exit(main())
