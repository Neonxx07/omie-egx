"""``omie ingest --source fra`` — one command, and it explains itself when blocked.

An access refusal is printed as a full explanation rather than a stack trace,
because the person running this needs to know *what to go and do*, and "go and
read the terms" is a different action from "fix your network".
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from govdata.archive import DocumentArchive
from govdata.collector import collect
from govdata.http import DEFAULT_MIN_INTERVAL_SECONDS, RateLimitedFetcher
from govdata.sources.fra import fra_source

DEFAULT_ARCHIVE_ROOT = "data/gov"

#: Sources this CLI can build. FRA is the first; CBE, EGX, MCDR and CAPMAS
#: are added here as their adapters and access policies arrive.
BUILDERS = {"fra": fra_source}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="omie", description="OMIE government-document collector."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ingest = sub.add_parser("ingest", help="collect new documents from a source")
    ingest.add_argument("--source", required=True, choices=sorted(BUILDERS))
    ingest.add_argument(
        "--listing-url",
        action="append",
        default=[],
        metavar="URL",
        help=(
            "a listing page to discover documents from. Repeatable. Required, and "
            "never guessed: this collector requests no path it was not given."
        ),
    )
    ingest.add_argument("--archive", default=DEFAULT_ARCHIVE_ROOT, metavar="DIR")
    parse = sub.add_parser(
        "parse-report", help="parse an EGX Daily Report PDF you already hold"
    )
    parse.add_argument("pdf", metavar="PDF")
    parse.add_argument("--out", default="data/egx_reports", metavar="DIR")
    parse.add_argument(
        "--store", default=None, metavar="DUCKDB",
        help=(
            "also write the report's numbers into a bitemporal store as "
            "ExtractedFacts, each carrying its page and the document's SHA-256"
        ),
    )

    ingest.add_argument(
        "--min-interval",
        type=float,
        default=DEFAULT_MIN_INTERVAL_SECONDS,
        metavar="SECONDS",
        help=f"delay between requests (floor: {DEFAULT_MIN_INTERVAL_SECONDS}s)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "parse-report":
        return _parse_report(args.pdf, Path(args.out), args.store)

    if args.command != "ingest":  # pragma: no cover - argparse enforces this
        return 2

    if not args.listing_url:
        print(
            "error: --listing-url is required. This collector discovers documents only "
            "from pages you give it, and never guesses paths on a source's site.",
            file=sys.stderr,
        )
        return 2

    fetcher = RateLimitedFetcher(min_interval_seconds=args.min_interval)
    archive = DocumentArchive(Path(args.archive))
    source = BUILDERS[args.source](tuple(args.listing_url), fetcher)

    result = collect(source, archive, fetcher)

    print(f"source            {result.source}")
    print(f"discovered        {result.discovered}")
    print(f"stored (new)      {result.stored}")
    print(f"duplicate content {result.duplicates}")
    print(f"skipped (known)   {result.skipped}")
    print(f"failed            {result.failed}")
    print(f"\narchive           {archive.root}")
    print(f"provenance log    {archive.log_path}")
    return 0


def _parse_report(pdf: str, out_dir: Path, store_path: str | None = None) -> int:
    """Parse one report and write JSON + CSV beside it.

    Writes nothing to a network and reads nothing from one: this operates on a
    file the operator already has. The outputs are derived from an EGX
    document -- see docs/data-sources/egx.md before sharing them.
    """
    import csv
    import json

    from govdata.parsers.egx_daily import ReportParseError, parse_daily_report, to_csv_rows

    try:
        report = parse_daily_report(pdf)
    except (FileNotFoundError, ReportParseError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = report.provenance.trading_date.isoformat()
    json_path = out_dir / f"egx_daily_{stem}.json"
    csv_path = out_dir / f"egx_daily_{stem}_stocks.csv"

    json_path.write_text(
        json.dumps(report.to_json(), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    rows = to_csv_rows(report)
    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    facts_written = 0
    if store_path:
        # Only after the reconciliation is known to pass -- facts_from_report
        # refuses a report that failed its own check.
        from core.store import BitemporalStore

        from govdata.facts import coverage, facts_from_report

        try:
            facts = facts_from_report(report)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        store = BitemporalStore(store_path)
        store.seed_facts(facts)
        facts_written = len(facts)
        summary = coverage(facts)
        print(f"facts stored      {facts_written} across {summary.pages} pages")
        print(f"                  units: {', '.join(summary.units)}")
        print(f"store             {store_path}")

    check = report.turnover_check
    print(f"trading date      {report.provenance.trading_date}")
    print(f"sha256            {report.provenance.sha256[:16]}...")
    print(f"indices           {len(report.indices)}")
    print(f"securities        {len(report.stocks)}")
    print(f"rows accounted    {report.completeness['rows_accepted']} accepted, "
          f"{report.completeness['rows_rejected']} rejected")
    if check is not None:
        print(f"turnover check    {'PASS' if check.passed else 'FAIL'} -- {check.note}")
    print(f"\nwrote             {json_path}")
    print(f"                  {csv_path}")

    # A failed reconciliation exits non-zero: the files are still written so
    # the parse can be inspected, but nothing downstream should treat them as
    # good on the strength of the command having run.
    return 0 if (check is not None and check.passed) else 1




if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
