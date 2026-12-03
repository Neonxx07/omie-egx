"""``omie-data`` — the EGX acquisition CLI.

    omie-data status
    omie-data symbols
    omie-data search Commercial
    omie-data search --from-file saved.xml
    omie-data backfill --symbol COMI --start 2024-01-01 --end 2026-09-20
    omie-data backfill --all
    omie-data update
    omie-data validate --symbol COMI

Credentials come from the environment, never from arguments, so nothing
sensitive lands in shell history: ``ALPHAVANTAGE_API_KEY``,
``FINNHUB_API_KEY``, ``EGID_USERNAME``, ``EGID_PASSWORD``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from typing import Sequence
from pathlib import Path

from core.store import BitemporalStore
from egxdata import symbols as symbol_registry
from egxdata.providers.base import ProviderRegistry
from egxdata.providers.egx_reference import EgxReferenceClient, parse_search_response
from egxdata.providers.prices import (
    AlphaVantageProvider,
    EgidProvider,
    FinnhubProvider,
    YahooProvider,
)
from egxdata.providers.reconcile import validate
from egxdata.service import DEFAULT_PRIORITY, AcquisitionResult, MarketDataService

DEFAULT_STORE = "omie_egx.duckdb"
RULE = "─" * 74


def build_registry() -> ProviderRegistry:
    """Every provider, in priority order. Unconfigured ones stay registered
    so ``status`` can report them as available-but-off."""
    registry = ProviderRegistry()
    registry.add(EgidProvider())
    registry.add(YahooProvider())
    registry.add(AlphaVantageProvider())
    registry.add(FinnhubProvider())
    return registry


def egx_symbols() -> list[str]:
    """Canonical symbols on the EGX venue that the registry has verified."""
    return [
        name for name in symbol_registry.registered()
        if symbol_registry.get(name).venue == "EGX"
    ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omie-data", description=__doc__)
    parser.add_argument("--store", default=DEFAULT_STORE)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="what is configured and what is stored")
    sub.add_parser("symbols", help="the verified EGX security master")

    search = sub.add_parser("search", help="resolve a name via EGX's own service")
    search.add_argument("prefix", nargs="?", default="")
    search.add_argument("--count", type=int, default=20)
    search.add_argument("--from-file", type=Path,
                        help="parse a response you saved from a browser instead of fetching")
    search.add_argument("--save-raw", type=Path, metavar="PATH",
                        help="write the exact bytes the service returned, before parsing")

    backfill = sub.add_parser("backfill", help="download history")
    backfill.add_argument("--symbol")
    backfill.add_argument("--all", action="store_true")
    backfill.add_argument("--start", type=date.fromisoformat)
    backfill.add_argument("--end", type=date.fromisoformat)
    backfill.add_argument("--force", action="store_true",
                          help="refetch dates already stored")

    update = sub.add_parser("update", help="fetch only what is missing since the last stored date")
    update.add_argument("--symbol")

    valid = sub.add_parser("validate", help="re-check stored bars")
    valid.add_argument("--symbol", required=True)

    mub = sub.add_parser("mubasher", help="Mubasher account credentials")
    mub_sub = mub.add_subparsers(dest="mubasher_command", required=True)
    mub_sub.add_parser("login", help="enter credentials and store them in the OS keyring")
    mub_sub.add_parser("status", help="which credentials are set, and from where")
    mub_sub.add_parser("forget", help="delete the stored credentials from the keyring")
    return parser


def _service(args: argparse.Namespace) -> MarketDataService:
    return MarketDataService(BitemporalStore(args.store), build_registry())


def _targets(args: argparse.Namespace) -> list[str]:
    if getattr(args, "all", False):
        return egx_symbols()
    if getattr(args, "symbol", None):
        return [args.symbol]
    return egx_symbols()


def _print_results(results: Sequence[AcquisitionResult], as_json: bool) -> int:
    if as_json:
        print(json.dumps([r.summary() for r in results], indent=2))
        return 0
    worst = 0
    for r in results:
        if r.skipped:
            print(f"  {r.symbol:<10} skipped — {r.skip_reason}")
            continue
        print(f"  {r.symbol:<10} stored {r.stored:>4}  disputed {r.disputed:>3}"
              f"  unstorable {r.unstorable:>3}  issues {len(r.issues):>3}")
        for provider in r.provider_results:
            if provider.status.value != "ok":
                print(f"      {provider.provider:<14} {provider.status.value:<20} "
                      f"{provider.detail[:70]}")
        if not r.ok:
            worst = 1
    return worst


def _mubasher(args: argparse.Namespace) -> int:
    """Credential handling only. No value is ever printed."""
    from egxdata import mubasher_credentials as creds

    if args.mubasher_command == "status":
        for row in creds.status():
            print(f"  {row.describe()}")
        return 0

    if args.mubasher_command == "forget":
        removed = creds.forget()
        print(f"  removed from keyring: {', '.join(removed) if removed else 'nothing was stored'}")
        return 0

    if args.mubasher_command == "login":
        if not sys.stdin.isatty():
            print(
                "  Refusing to read a password from a non-interactive stdin.\n"
                "  Run this in a terminal: omie-data mubasher login",
                file=sys.stderr,
            )
            return 2
        print(
            "  Credentials go to your OS keyring (macOS Keychain), which is\n"
            "  encrypted at rest and unlocked by your login session. Nothing is\n"
            "  written to this repository, to a file, or to shell history.\n"
        )
        try:
            rows = creds.prompt_and_store()
        except Exception as error:
            print(f"  {type(error).__name__}: {error}", file=sys.stderr)
            return 1
        print()
        for row in rows:
            print(f"  {row.describe()}")
        print("\n  Stored. Verify any time with: omie-data mubasher status")
        return 0

    return 2


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "mubasher":
        return _mubasher(args)

    if args.command == "symbols":
        rows = [
            {
                "canonical_symbol": name,
                "isin_or_security_id": symbol_registry.get(name).isin,
                "company_name_en": symbol_registry.get(name).name,
                "exchange": symbol_registry.get(name).venue,
                "vendors": {m.vendor: m.ticker for m in symbol_registry.get(name).tickers},
            }
            for name in egx_symbols()
        ]
        if args.json:
            print(json.dumps(rows, indent=2, ensure_ascii=False))
            return 0
        print(f"{RULE}\nEGX SECURITY MASTER — {len(rows)} verified\n{RULE}")
        for master_row in rows:
            print(f"  {master_row['canonical_symbol']:<10} "
                  f"{str(master_row['isin_or_security_id'] or '—'):<14} "
                  f"{str(master_row['company_name_en'])[:44]}")
        if not rows:
            print("  (none) — verify mappings in egxdata/symbols.py before acquiring")
        return 0

    if args.command == "search":
        if args.from_file:
            found = parse_search_response(args.from_file.read_bytes())
            outcome = None
        else:
            client = EgxReferenceClient()
            found, outcome = client.search(
                args.prefix, args.count, save_raw=args.save_raw
            )
        if args.json:
            print(json.dumps({
                "securities": [s.summary() for s in found],
                "outcome": outcome.summary() if outcome else {"status": "from_file"},
            }, indent=2, ensure_ascii=False))
            return 0 if found else 2
        for security in found:
            print(f"  {security.security_id:<16} {security.company_name_en}")
        if not found:
            print("  no securities parsed.")
            if outcome:
                print(f"  {outcome.status.value}: {outcome.detail}")
            return 2
        print(f"\n  {len(found)} found. Nothing was written: adding a security to the "
              f"master is a verified step in egxdata/symbols.py.")
        return 0

    service = _service(args)

    if args.command == "status":
        report = service.status(egx_symbols())
        if args.json:
            print(json.dumps(report.summary(), indent=2))
            return 0
        print(f"{RULE}\nPROVIDERS\n{RULE}")
        for provider_row in report.providers:
            print(f"  [{'on ' if provider_row.configured else 'off'}] {provider_row.name}")
        print(f"\n  priority: {' > '.join(DEFAULT_PRIORITY)}")
        print(f"\n{RULE}\nSTORED\n{RULE}")
        for stored_row in report.symbols:
            print(f"  {stored_row.symbol:<10} {stored_row.bars:>5} bars  "
                  f"{stored_row.earliest or '—'} .. {stored_row.latest or '—'}  "
                  f"{list(stored_row.sources)}")
        if not report.symbols:
            print("  (nothing) — the security master is empty")
        return 0

    if args.command == "backfill":
        end = args.end or date.today()
        start = args.start or (end - timedelta(days=365 * 2))
        targets = _targets(args)
        if not targets:
            print("No verified EGX symbols. Add one to egxdata/symbols.py first.", file=sys.stderr)
            return 2
        return _print_results(service.backfill(targets, start, end, force=args.force), args.json)

    if args.command == "update":
        targets = _targets(args)
        if not targets:
            print("No verified EGX symbols.", file=sys.stderr)
            return 2
        return _print_results(service.update(targets), args.json)

    if args.command == "validate":
        from core.types import EntityRef
        from egxdata.providers.base import DailyQuote, now_utc

        bars = BitemporalStore(args.store).bars_asof(
            EntityRef(ticker=args.symbol, venue="EGX"), asof=date.max
        )
        quotes = [
            DailyQuote(
                symbol=args.symbol, security_id=None, exchange="EGX", on=b.effective_date,
                open=b.open, high=b.high, low=b.low, close=b.close, adjusted_close=None,
                volume=float(b.volume), turnover=None, trades=None,
                source=b.source, retrieved_at=now_utc(),
            )
            for b in bars
        ]
        _, issues = validate(quotes, today=date.today())
        if args.json:
            print(json.dumps([i.summary() for i in issues], indent=2))
            return 0 if not issues else 1
        print(f"{RULE}\nVALIDATION — {args.symbol}: {len(bars)} bars, {len(issues)} issues\n{RULE}")
        for issue in issues[:40]:
            print(f"  {issue.on} {issue.code.value:<22} {issue.source:<12} {issue.detail[:60]}")
        if not issues:
            print("  no issues found.")
        return 0 if not issues else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
