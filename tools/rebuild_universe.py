"""Rebuild the point-in-time EGX universe from official Daily Reports.

    uv run python tools/rebuild_universe.py --reports 'archive/raw/*.pdf'
    uv run python tools/rebuild_universe.py --reports 'archive/raw/*.pdf' --json

Reads reports the operator has already obtained, parses each with the
existing `govdata` parser, resolves identities through `egxdata.symbols`,
and prints what the reconstruction does and does not establish.

It fetches nothing. The reports are the operator's to obtain — see ADR 0026
and ADR 0041 — and this is the parsing half.

Every figure is labelled VERIFIED (read from a hash-identified document),
INFERRED (derived across documents) or UNKNOWN (carried, unresolved).
Nothing is filled in.
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

from egxdata.universe import (
    Confidence,
    PointInTimeUniverse,
    UniverseEventType,
    reconcile_against_registry,
    reconcile_against_store,
)

RULE = "═" * 76
THIN = "─" * 76


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", default="archive/raw/*.pdf",
                        help="glob for the daily report PDFs you have obtained")
    parser.add_argument("--store", default="omie_egx.duckdb",
                        help="store to reconcile against; skipped if absent")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--min-absences", type=int, default=5,
                        help="consecutive absences before a delisting is SUSPECTED")
    args = parser.parse_args(argv)

    paths = sorted(Path(p) for p in glob.glob(args.reports))
    universe = PointInTimeUniverse()
    failures: list[tuple[str, str]] = []

    if paths:
        from govdata.parsers.egx_daily import ReportParseError, parse_daily_report

        for path in paths:
            try:
                universe.ingest(parse_daily_report(path))
            except (ReportParseError, Exception) as error:  # noqa: B014
                # A document that will not parse is recorded, never skipped:
                # a shrinking corpus that reports success is the failure mode
                # this whole exercise exists to avoid.
                failures.append((str(path), f"{type(error).__name__}: {error}"))

    reconciliation: dict[str, object] = {"registry": reconcile_against_registry(universe)}
    if Path(args.store).exists():
        from core.store import BitemporalStore

        reconciliation["store"] = reconcile_against_store(universe, BitemporalStore(args.store))
    else:
        reconciliation["store"] = {"status": "not_run", "reason": f"{args.store} not present"}

    coverage = universe.coverage(reconciliation)

    if args.json:
        payload = dict(coverage.summary())
        payload["documents_that_failed_to_parse"] = [
            {"path": p, "error": e} for p, e in failures
        ]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0 if coverage.n_documents else 2

    print(RULE)
    print("EGX POINT-IN-TIME UNIVERSE")
    print(RULE)
    print(f"\n  {coverage.verdict()}\n")

    print(THIN)
    print("COVERAGE                                                    [VERIFIED]")
    print(THIN)
    print(f"  earliest reconstructable date : {coverage.earliest or '—'}")
    print(f"  latest reconstructable date   : {coverage.latest or '—'}")
    print(f"  report dates covered          : {coverage.n_documents}")
    print(f"  documents found               : {len(paths)}"
          + (f"   ({len(failures)} failed to parse)" if failures else ""))
    print(f"  unique securities resolved    : {coverage.unique_securities}")
    print(f"  total observations            : {coverage.total_observations}")

    print(f"\n{THIN}")
    print("UNRESOLVED                                                   [UNKNOWN]")
    print(THIN)
    print(f"  unique unresolved names       : {coverage.unique_unresolved_names}")
    print(f"  unresolved observations       : {coverage.unresolved_observations}")
    print(f"  resolution rate               : {coverage.resolution_rate:.1%}")
    for unresolved in universe.unresolved()[:10]:
        print(f"    {unresolved.raw_name[:52]:<54} {unresolved.reason[:60]}")
    if coverage.unique_unresolved_names > 10:
        print(f"    … {coverage.unique_unresolved_names - 10} more")

    events = coverage.events
    suspected = [e for e in events if e.event_type is UniverseEventType.SUSPECTED_DELISTING]
    first = [e for e in events if e.event_type is UniverseEventType.FIRST_OBSERVED]
    print(f"\n{THIN}")
    print("LISTING CHANGES                            [VERIFIED first, INFERRED delisting]")
    print(THIN)
    print(f"  first observations            : {len(first)}   [VERIFIED]")
    print(f"  suspected delistings          : {len(suspected)}   [INFERRED — never asserted]")
    for event in suspected[:10]:
        print(f"    {event.security_id or event.raw_name:<14} last seen {event.asof_date}")

    print(f"\n{THIN}")
    print("GAPS AND CONFLICTS")
    print(THIN)
    print(f"  unaccounted weekdays          : {len(coverage.unaccounted_weekdays)}   [UNKNOWN]")
    if coverage.unaccounted_weekdays:
        shown = ", ".join(d.isoformat() for d in coverage.unaccounted_weekdays[:6])
        print(f"    {shown}{' …' if len(coverage.unaccounted_weekdays) > 6 else ''}")
        print("    Not 'missing trading days': EGX has no calendar in "
              "exchange_calendars,\n    so a holiday and a collection gap are "
              "indistinguishable from here.")
    print(f"  identity conflicts            : {len(coverage.identity_conflicts)}")
    for conflict in coverage.identity_conflicts[:5]:
        print(f"    {conflict}")
    print(f"  duplicate printed names       : {len(coverage.duplicate_names)}")

    print(f"\n{THIN}")
    print("RECONCILIATION AGAINST INDEPENDENT SOURCES")
    print(THIN)
    for name, result in reconciliation.items():
        assert isinstance(result, dict)
        if result.get("status") != "run":
            print(f"  {name:<10} not run — {result.get('reason')}")
            continue
        print(f"  {name:<10} {result.get('source')}")
        for key in ("agreements", "n_in_report_not_in_store", "securities_checked",
                    "egx_securities_registered", "resolution_rate"):
            if key in result:
                print(f"    {key:<28} {result[key]}")

    if failures:
        print(f"\n{THIN}\nDOCUMENTS THAT FAILED TO PARSE\n{THIN}")
        for path, error in failures:
            print(f"  {path}\n    {error}")

    print(f"\n{THIN}")
    if coverage.n_documents == 0:
        print("Nothing was reconstructed. Obtain EGX Daily Reports and point")
        print(f"--reports at them. ADR 0041 records why this is the chosen route.")
        return 2
    print("Nothing was written to the store. This is a read-only reconstruction.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
