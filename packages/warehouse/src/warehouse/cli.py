"""``omie-warehouse`` — the data platform CLI.

    omie-warehouse init                 create the layer tree
    omie-warehouse migrate indexes      raw JSON -> bronze -> silver Parquet
    omie-warehouse migrate adjusted-prices  adjusted prices + corporate-action quarantine
    omie-warehouse db rebuild           recreate DuckDB from Parquet
    omie-warehouse db status            what the database exposes
    omie-warehouse data status          every dataset, from its manifest
    omie-warehouse data validate        re-validate the Parquet datasets
    omie-warehouse providers            provider health
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
import json
from pathlib import Path

from warehouse.layout import Warehouse

# polars, duckdb and pandera are deliberately NOT imported here. They are
# imported inside the three or four commands that actually need them.
#
# The unattended `daily` command touches none of them, and importing an
# analytical stack in order to fetch eight JSON documents cost 130 MB of
# resident memory for nothing: measured 2026-10-08, the daily path alone is
# 26 MB and the full module-level import tree was 156 MB. See
# docs/RESOURCE_BUDGET.md. A test asserts this stays true.

RULE = "─" * 78


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omie-warehouse", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("egx_data"))
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create the raw/bronze/silver/gold tree")
    sub.add_parser("providers", help="provider health")

    migrate = sub.add_parser("migrate", help="migrate collected data into the warehouse")
    migrate.add_argument("what", choices=["indexes", "universe", "adjusted-prices"])

    db = sub.add_parser("db", help="DuckDB lifecycle")
    db.add_argument("action", choices=["rebuild", "status", "init"])

    collect = sub.add_parser("collect", help="collect from a provider into the warehouse")
    collect_sub = collect.add_subparsers(dest="collect_command", required=True)
    mub = collect_sub.add_parser(
        "mubasher-financials",
        help="public Mubasher financial statements (no login, paced)",
    )
    mub.add_argument("symbols", nargs="*", metavar="SYMBOL")
    mub.add_argument("--from-registry", action="store_true",
                     help="every security with a verified Mubasher mapping")
    mub.add_argument("--min-interval", type=float, default=5.0,
                     help="seconds between company requests; the floor is "
                          "mubasher.info/robots.txt Crawl-delay: 5")

    prices = collect_sub.add_parser(
        "egx-prices",
        help="daily close + volume per security from EGX price-volume-points (raw, public)",
    )
    prices.add_argument("isins", nargs="*", metavar="ISIN")
    prices.add_argument("--from-universe", action="store_true",
                        help="every equity in silver_securities (run `migrate universe` first)")
    prices.add_argument("--limit", type=int, default=None,
                        help="only the first N securities -- for a trial run")
    prices.add_argument("--refresh", action="store_true",
                        help="re-fetch securities already done today")
    prices.add_argument("--lookback-days", type=int, default=None,
                        help="days back from today (default: the whole archive)")
    prices.add_argument("--pending", action="store_true",
                        help="resume across days: skip securities whose history is already held")
    prices.add_argument("--budget", type=int, default=None,
                        help="combined EGX requests allowed today across all OMIE jobs "
                             "(default: egx_http.DAILY_REQUEST_BUDGET)")

    dfn = collect_sub.add_parser(
        "directfn-snapshot",
        help="public DirectFN EGX table (no login, paced); undated by the source",
    )
    dfn.add_argument("--min-interval", type=float, default=5.0,
                     help="seconds between requests (default 5)")

    daily = sub.add_parser(
        "daily", help="unattended daily capture of perishable EGX data (no credentials)")
    daily.add_argument("--dry-run", action="store_true",
                       help="list what would be captured and exit")
    daily.add_argument("--since", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="with --gaps: start of the window to report on")
    daily.add_argument("--gaps", action="store_true",
                       help="report days with no capture instead of capturing")
    daily.add_argument("--import-staged", action="store_true",
                       help="copy captures made by the scheduled job into this "
                            "warehouse (the scheduler runs outside ~/Documents; "
                            "see warehouse/staging.py)")
    daily.add_argument("--overwrite", action="store_true",
                       help="with --import-staged, replace days already present")
    daily.add_argument("--browser", action="store_true",
                       help="use headless Chromium (heavy). NOT a way around a "
                            "block: if plain HTTP is rejected, collection stops "
                            "(ADR 0046)")

    data = sub.add_parser("data", help="dataset status and validation")
    data.add_argument("action", choices=["status", "validate"])
    return parser


def _daily(args: argparse.Namespace, warehouse: Warehouse) -> int:
    """The unattended path. Credential-free, idempotent, always logged."""
    from datetime import date as _date, timedelta

    from warehouse.daily import capture_all, egx_sources, missing_days, reconcile

    if args.import_staged:
        from warehouse.staging import import_staged

        report = import_staged(warehouse, overwrite=args.overwrite)
        # Imported days can hold a session an earlier day's run reported lost.
        recovered = reconcile(warehouse)
        if args.json:
            print(json.dumps({**report.summary(), "recovered": recovered}, indent=2))
            return 0
        print(f"{RULE}\nIMPORTED FROM THE SCHEDULED JOB\n{RULE}")
        print(f"  staging: {report.staging_root}")
        for day in report.imported:
            print(f"  + {day}")
        if report.already_present:
            print(f"  · {len(report.already_present)} day(s) already present, left alone")
        for day, source, holder in recovered:
            print(f"  ✓ {day} {source}: not lost — the {holder} capture holds that session")
        if not report.imported:
            print("  nothing new. The scheduled job may not have run yet.")
            return 0
        print(f"\n  {len(report.imported)} day(s), {report.files} file(s)")
        return 0

    if args.gaps:
        since = args.since or (_date.today() - timedelta(days=30))
        gaps = missing_days(warehouse, since, _date.today())
        if args.json:
            print(json.dumps({"since": since.isoformat(), "missing": gaps}, indent=2))
            return 0
        print(f"{RULE}\nDAYS WITH NO CAPTURE since {since}\n{RULE}")
        for day in gaps:
            print(f"  {day}")
        print(f"\n  {len(gaps)} day(s) with no capture. EGX trades Sunday-Thursday,")
        print("  so Fridays and Saturdays are expected to be absent.")
        return 0

    if args.dry_run:
        print(f"{RULE}\nWOULD CAPTURE\n{RULE}")
        from warehouse.daily import PERISHABLE
        for name, url in egx_sources():
            mark = "PERISHABLE" if name in PERISHABLE else "replayable"
            print(f"  {name:<20} {mark:<12} {url[:70]}")
        print("\n  no credential is read; nothing is written in a dry run")
        return 0

    from warehouse.egx_http import make_fetcher

    with make_fetcher(prefer_browser=args.browser) as fetcher:
        run = capture_all(warehouse, fetcher.fetch)

    if args.json:
        print(json.dumps(run.summary(), indent=2))
        return run.exit_code

    print(f"{RULE}\nDAILY CAPTURE  {run.capture_date}\n{RULE}")
    for outcome in run.outcomes:
        rows = f"{outcome.rows} rows" if outcome.rows is not None else ""
        flag = " PERISHABLE" if outcome.perishable and not outcome.ok else ""
        print(f"  {outcome.source:<20}{outcome.status:<18}{rows:<12}{outcome.detail[:40]}{flag}")
    print(f"\n  market: {run.market_status or 'unknown'}")
    print(f"  {run.captured}/{len(run.outcomes)} captured")
    if run.perishable_lost:
        print(f"  LOST PERMANENTLY: {', '.join(o.source for o in run.perishable_lost)}")
        print("  These sources have no date parameter. Today's values cannot be re-fetched.")
    return run.exit_code


def _migrate_universe(args: argparse.Namespace, warehouse: Warehouse) -> int:
    from warehouse.universe import build_universe

    result = build_universe(warehouse)
    if args.json:
        print(json.dumps(result.summary(), indent=2))
        return 0
    print(f"{RULE}\nUNIVERSE (observed, not asserted)\n{RULE}")
    print(f"  captures read   {result.captures_read}")
    print(f"  sessions        {result.sessions[0]} .. {result.sessions[-1]} "
          f"({len(result.sessions)})")
    print(f"  observations    {result.observations:,}")
    print(f"  securities      {result.securities}  ({result.equities} equities)")
    if result.dropped_rows:
        print(f"  unkeyable rows  {result.dropped_rows}")
    print("\n  survivor-biased until observations span the study period (ADR 0041)")
    return 0


def _collect_egx_prices(args: argparse.Namespace, warehouse: Warehouse) -> int:
    from warehouse.egx_http import HttpFetcher
    from warehouse.price_history import DEFAULT_LOOKBACK_DAYS, SecurityFetch, backfill

    targets: list[tuple[str, str | None]] = [(isin, None) for isin in args.isins]
    if args.from_universe or not targets:
        import polars as pl

        path = warehouse.silver_securities()
        if not path.exists():
            print(f"{path} does not exist; run `omie-warehouse migrate universe` first")
            return 2
        frame = pl.read_parquet(path)
        known = {r["isin"]: r["currency"] for r in frame.iter_rows(named=True)}
        if targets:
            targets = [(isin, known.get(isin)) for isin, _ in targets]
        else:
            equities = frame.filter(pl.col("security_type") == "equity").sort("isin")
            targets = [(r["isin"], r["currency"]) for r in equities.iter_rows(named=True)]
    if args.pending:
        held = len(targets)
        targets = [(i, cur) for i, cur in targets if not warehouse.bronze_egx_prices(i).exists()]
        if not args.json:
            print(f"  pending: {len(targets)} of {held} securities have no history yet")
    if args.limit:
        targets = targets[: args.limit]

    total = len(targets)

    def progress(position: int, outcome: SecurityFetch) -> None:
        if args.json:
            return
        span = f"{outcome.first_date}..{outcome.last_date}" if outcome.first_date else ""
        print(f"  [{position:>3}/{total}] {outcome.isin}  {outcome.status:<16}"
              f"{outcome.rows:>6} rows  {span}  {outcome.detail[:60]}", flush=True)

    from warehouse.egx_http import DAILY_REQUEST_BUDGET, CollectionLock, RequestLedger

    lock, ledger = CollectionLock(), RequestLedger()
    budget = args.budget if args.budget is not None else DAILY_REQUEST_BUDGET
    if not lock.acquire(wait_seconds=0):
        print("another OMIE EGX job holds the collection lock (the daily capture?); "
              "not starting. Run again later.")
        return 3
    if not args.json:
        print(f"{RULE}\nEGX PRICE HISTORY  {total} securities  (raw, unadjusted)\n{RULE}")
        print(f"  EGX requests today so far, all jobs: {ledger.today()} of {budget}")
    try:
        with HttpFetcher(min_interval=5.0, ledger=ledger) as fetcher:
            run = backfill(
                warehouse, fetcher.fetch, targets,
                lookback_days=args.lookback_days or DEFAULT_LOOKBACK_DAYS,
                refresh=args.refresh, on_progress=progress,
                skip_held=args.pending, ledger=ledger, budget=budget,
            )
    finally:
        lock.release()
    if args.json:
        print(json.dumps(run.summary(), indent=2))
        return run.exit_code
    summary = run.summary()
    print(f"\n  fetched {summary['fetched']}  already done {summary['already_done']}  "
          f"failed {summary['failed']}")
    if run.silver_rows is not None:
        print(f"  silver_daily_prices: {run.silver_rows:,} rows")
    for outcome in run.failed:
        print(f"  FAILED {outcome.isin}: {outcome.status} {outcome.detail[:80]}")
    return run.exit_code


def _collect_directfn(args: argparse.Namespace, warehouse: Warehouse) -> int:
    """One request returns the whole market. Nothing is dated by us."""
    from egxdata.providers.directfn import DirectFNProvider, parse_trading_table
    from warehouse.market_observations import (
        write_market_bronze,
        write_market_raw,
        write_market_silver,
    )

    warehouse.ensure()
    provider = DirectFNProvider(min_interval=args.min_interval)
    result = provider.fetch_snapshot()

    if not result.ok:
        print(f"  directfn  {result.status.value}  {result.detail[:80]}", file=sys.stderr)
        return 1

    raw_reference = ""
    if provider.last_page_body:
        raw = write_market_raw(
            warehouse, provider.name, provider.last_page_body,
            {"url": result.source_url, "http_status": result.http_status,
             "attempts": result.attempts, "authenticated": False,
             "delay_class": result.delay_class.value},
        )
        raw_reference = str(raw.path)
        write_market_bronze(
            warehouse, provider.name,
            parse_trading_table(provider.last_page_body), raw_reference,
        )

    silver = write_market_silver(warehouse, provider.name, result.observations)

    if args.json:
        print(json.dumps({**result.summary(), "silver_path": str(silver.path)}, indent=2))
        return 0

    print(f"{RULE}\nCOLLECT directfn-snapshot\n{RULE}")
    print(f"  status       {result.status.value}")
    print(f"  observations {result.n} (registered securities only)")
    print(f"  market_date  {result.market_date or 'NONE — the source states no date'}")
    print(f"  delay_class  {result.delay_class.value}")
    for observation in result.observations:
        flags = observation.ohlc_consistent()
        print(f"    {observation.canonical_symbol:6s} last={observation.last} "
              f"vol={observation.volume}" + (f"  ⚠ {'; '.join(flags)}" if flags else ""))
    print(f"\n  -> {silver.path}")
    print(f"  NOTE: {result.detail[:150]}")
    return 0


def _collect(args: argparse.Namespace, warehouse: Warehouse) -> int:
    """Provider collection. One provider so far; the branch exists so adding
    a second does not reshape the command."""
    if args.collect_command == "directfn-snapshot":
        return _collect_directfn(args, warehouse)

    if args.collect_command == "egx-prices":
        return _collect_egx_prices(args, warehouse)

    if args.collect_command != "mubasher-financials":
        return 2

    from egxdata import symbols as symbol_registry
    from warehouse.collect_financials import collect_many

    symbols = list(args.symbols)
    if args.from_registry:
        for canonical in symbol_registry.registered():
            security = symbol_registry.get(canonical)
            mapping = security.for_vendor("mubasher")
            if mapping is not None and mapping.ticker:
                symbols.append(canonical)
    seen: set[str] = set()
    unique: list[str] = []
    for symbol in symbols:
        if symbol not in seen:
            seen.add(symbol)
            unique.append(symbol)
    symbols = unique
    if not symbols:
        print("name at least one symbol, or pass --from-registry", file=sys.stderr)
        return 2

    warehouse.ensure()
    report = collect_many(warehouse, symbols, min_interval=args.min_interval)

    if args.json:
        print(json.dumps(report.summary(), indent=2))
        return 0 if not report.failed else 1

    print(f"{RULE}\nCOLLECT mubasher-financials   run {report.run_id}\n{RULE}")
    for outcome in report.outcomes:
        if outcome.ok:
            print(f"  {outcome.symbol:<8} {outcome.status:<10} "
                  f"{outcome.observations:>4} observations, {outcome.periods:>2} periods")
            print(f"           -> {outcome.silver_path}")
        else:
            print(f"  {outcome.symbol:<8} {outcome.status:<18} {outcome.detail[:70]}")
    print(f"\n  {report.collected}/{len(report.outcomes)} collected")
    if report.failed:
        print(f"  {len(report.failed)} failed — listed above, never dropped silently")
    return 0 if not report.failed else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    warehouse = Warehouse(root=args.root)

    if args.command == "init":
        created = warehouse.ensure()
        if args.json:
            print(json.dumps({"created": [str(p) for p in created]}, indent=2))
            return 0
        print(f"{len(created)} directories created under {warehouse.root}")
        for path in created:
            print(f"  {path}")
        if not created:
            print("  (already present)")
        return 0

    if args.command == "daily":
        return _daily(args, warehouse)

    if args.command == "collect":
        return _collect(args, warehouse)

    if args.command == "migrate" and args.what == "universe":
        return _migrate_universe(args, warehouse)

    if args.command == "migrate" and args.what == "adjusted-prices":
        from warehouse.corporate_actions import build_adjusted_prices

        out = build_adjusted_prices(warehouse)
        if args.json:
            print(json.dumps(out, indent=2, default=str))
            return 0
        print(f"{RULE}\nADJUSTED PRICES + CORPORATE-ACTION QUARANTINE\n{RULE}")
        print(f"  rows                 {out['rows']:,}")
        print(f"  documented actions   {out['documented_actions']} "
              f"({out['documented_applied']} applied with a factor)")
        print(f"  quarantined sessions {out['quarantined']}  -> {out['quarantine_path']}")
        return 0

    if args.command == "migrate":
        from warehouse.migrate import migrate_all_indexes

        warehouse.ensure()
        results = migrate_all_indexes(warehouse)
        if args.json:
            print(json.dumps([r.summary() for r in results], indent=2))
            return 0 if results else 2
        if not results:
            print("No source files found. Expected egx_data/index_history/*.json")
            return 2
        print(f"{RULE}\nMIGRATED\n{RULE}")
        for result in results:
            print(f"  {result.index_name:<12} {result.rows:>6} rows  "
                  f"{result.first_date} .. {result.last_date}")
            print(f"  {'':<12} duplicates {result.duplicates}, "
                  f"null high/low {result.null_high}, "
                  f"flagged {result.flagged}")
        print(f"\n  silver: {warehouse.silver_index_daily()}")
        return 0

    if args.command == "db":
        if args.action in ("rebuild", "init"):
            from warehouse.duck import rebuild

            report = rebuild(warehouse, drop=args.action == "rebuild")
            if args.json:
                print(json.dumps(report.summary(), indent=2))
                return 0
            print(f"{RULE}\nDUCKDB {args.action.upper()}\n{RULE}")
            print(f"  {report.database}")
            for name in report.views_created:
                print(f"  + {name:<26} {report.row_counts.get(name, 0):>8,} rows")
            for name in report.views_skipped:
                print(f"  · {name:<26} skipped (no Parquet yet)")
            return 0
        from warehouse.duck import status as db_status

        report_dict = db_status(warehouse)
        if args.json:
            print(json.dumps(report_dict, indent=2))
            return 0
        print(json.dumps(report_dict, indent=2))
        return 0

    if args.command == "data":
        if args.action == "status":
            from warehouse.manifest import load_all

            manifests = load_all(warehouse.manifests)
            if args.json:
                print(json.dumps([m.to_json() for m in manifests], indent=2))
                return 0
            print(f"{RULE}\nDATASETS\n{RULE}")
            if not manifests:
                print("  (none) — run `omie-warehouse migrate indexes`")
                return 2
            for m in manifests:
                mark = "ok " if m.validated else "!! "
                print(f"  [{mark}] {m.dataset:<26} {m.rows:>7,} rows  "
                      f"{m.first_date or '—'} .. {m.last_date or '—'}  "
                      f"dupes={m.duplicates}  {m.layer}")
                print(f"        source: {m.source}")
                for note in m.notes:
                    print(f"        note: {note}")
            return 0

        # validate
        target = warehouse.silver_index_daily()
        if not target.exists():
            print(f"{target} does not exist; run `migrate indexes` first")
            return 2
        import polars as pl

        from warehouse.validation import validate_index_daily

        frame = pl.read_parquet(target)
        try:
            validate_index_daily(frame)
        except AssertionError as error:
            print(f"FAILED: {error}")
            return 1
        print(f"  index_daily: {frame.height:,} rows validated")
        return 0

    if args.command == "providers":
        from warehouse.providers import default_registry

        if args.json:
            print(json.dumps(
                [h.summary() for h in default_registry().health()], indent=2
            ))
            return 0
        for item in default_registry().health():
            print(f"  {item.provider:<12} {item.reachable.value}")
            print(f"    {item.detail}")
            print(f"    endpoints: {len(item.supports)}")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
