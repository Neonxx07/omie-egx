"""Collect Mubasher financial statements over plain HTTP. No login, no browser.

    scripts/mubasher-fetch COMI AIFI TMGH
    scripts/mubasher-fetch --from-registry

Why there is no authentication here: a signed-in session was compared against
an anonymous one for COMI, AIFI and TMGH on 2026-09-24, and the parsed
statement objects were **byte-identical** (same SHA-256). Logging in adds
nothing to this page, so requiring it would be cost without benefit. See
``docs/MUBASHER_AUTHENTICATED_DISCOVERY.md``.

The whole statement — every period, every year — is server-rendered into the
document, so this is one request per company and nothing further is fetched.

**It identifies itself and paces itself.** A descriptive User-Agent, a
minimum interval between requests, and a bounded retry on the transient
gateway errors this host has been returning. Nothing is spoofed, and a
refusal is recorded rather than worked around.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO / "packages" / "egx" / "src"))

from extract_statement import NotFound, UnsafeLiteral, extract, line_items  # noqa: E402

BASE = "https://english.mubasher.info/markets/EGX/stocks/{symbol}/financial-statements"

USER_AGENT = (
    "OMIE-egxdata/0.1 (Egyptian market microstructure research; "
    "contact: set OMIE_CONTACT)"
)

#: Statuses worth trying again. 504 is the one this host actually returns.
_RETRYABLE = frozenset({429, 500, 502, 503, 504})


@dataclass
class Outcome:
    """What happened for one company. A failure is data, not an exception."""

    symbol: str
    status: str
    http_status: int | None = None
    detail: str = ""
    attempts: int = 0
    periods: int = 0
    line_labels: list[str] = field(default_factory=list)
    rows: int = 0
    currency: str | None = None
    retrieved_at: str = ""

    def summary(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "status": self.status,
            "http_status": self.http_status,
            "detail": self.detail,
            "attempts": self.attempts,
            "periods": self.periods,
            "line_labels": self.line_labels,
            "rows": self.rows,
            "currency": self.currency,
            "retrieved_at": self.retrieved_at,
        }


class Pacer:
    """A floor on the interval between requests, applied across the run."""

    def __init__(self, min_interval: float) -> None:
        self._min = min_interval
        self._last = 0.0

    def wait(self) -> None:
        gap = self._min - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()


def fetch_page(
    symbol: str,
    pacer: Pacer,
    *,
    timeout: float,
    retries: int,
    backoff: float,
) -> tuple[str | None, int | None, str, int]:
    """``(html, http_status, detail, attempts)``. Never raises for a bad response."""
    url = BASE.format(symbol=symbol)
    last_status: int | None = None
    detail = ""
    for attempt in range(1, retries + 2):
        pacer.wait()
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", "replace"), response.status, "", attempt
        except urllib.error.HTTPError as error:
            last_status = error.code
            detail = f"HTTP {error.code}"
            if error.code not in _RETRYABLE:
                return None, error.code, detail, attempt
        except Exception as error:  # noqa: BLE001 - a timeout is an ordinary outcome
            detail = f"{type(error).__name__}: {error}"
        if attempt <= retries:
            time.sleep(backoff * attempt)
    return None, last_status, detail, retries + 1


def collect(symbol: str, out_root: Path, pacer: Pacer, args: argparse.Namespace) -> Outcome:
    html, status, detail, attempts = fetch_page(
        symbol, pacer, timeout=args.timeout, retries=args.retries, backoff=args.backoff
    )
    now = datetime.now(timezone.utc).isoformat()
    if html is None:
        return Outcome(symbol, "unreachable", status, detail, attempts, retrieved_at=now)

    try:
        statement = extract(html)
    except NotFound:
        return Outcome(
            symbol, "no_statement_object", status,
            "page served, but it carries no statement object — the symbol may not "
            "exist on Mubasher, or the page was a sign-in or error page",
            attempts, retrieved_at=now,
        )
    except UnsafeLiteral as error:
        return Outcome(symbol, "unparseable", status, str(error), attempts, retrieved_at=now)

    rows = line_items(statement)
    out = out_root / symbol
    out.mkdir(parents=True, exist_ok=True)
    (out / "statement.json").write_text(
        json.dumps(statement, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "line_items.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "provenance.json").write_text(
        json.dumps(
            {
                "symbol": symbol,
                "source": "mubasher",
                "source_url": BASE.format(symbol=symbol),
                "http_status": status,
                "retrieved_at": now,
                "delivery": "server-rendered JS object literal in the HTML document",
                "currency": statement.get("currency"),
                "year_start": statement.get("yearStart"),
                "unit_scale": None,
                "unit_scale_note": (
                    "NOT STATED BY THE SOURCE, and observed to differ between "
                    "periods of the same company. Must be established per "
                    "(company, period) against a reference before any value is used."
                ),
                "isin": None,
                "isin_note": "Mubasher publishes no ISIN on this page; identity is the EGX symbol only.",
            },
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )

    return Outcome(
        symbol, "ok", status, "", attempts,
        periods=len(statement.get("periods", [])),
        line_labels=sorted(
            {
                r.get("label")
                for p in statement.get("periods", [])
                for s in p.get("sections", [])
                for r in s.get("records", [])
            }
        ),
        rows=len(rows),
        currency=statement.get("currency"),
        retrieved_at=now,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mubasher-fetch", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("symbols", nargs="*", metavar="SYMBOL")
    parser.add_argument("--from-registry", action="store_true",
                        help="every EGX security with a verified Mubasher ticker")
    parser.add_argument("--out", default="egx_data/raw/mubasher_statements")
    parser.add_argument("--min-interval", type=float, default=5.0,
                        help="seconds between requests; robots.txt asks for 5")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--backoff", type=float, default=5.0)
    args = parser.parse_args(argv)

    symbols = list(args.symbols)
    if args.from_registry:
        from egxdata import symbols as registry

        for canonical in registry.registered():
            security = registry.get(canonical)
            mapping = security.for_vendor("mubasher")
            if mapping is not None and mapping.ticker:
                symbols.append(mapping.ticker)
    if not symbols:
        parser.error("name at least one symbol, or pass --from-registry")

    seen: set[str] = set()
    ordered = [s for s in symbols if not (s in seen or seen.add(s))]

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    pacer = Pacer(args.min_interval)

    print(f"  {len(ordered)} companies, {args.min_interval:g}s between requests, no login\n")
    outcomes = [collect(symbol, out_root, pacer, args) for symbol in ordered]
    for outcome in outcomes:
        if outcome.status == "ok":
            print(f"  {outcome.symbol:6s} ok         {outcome.periods} periods, "
                  f"{len(outcome.line_labels)} lines, {outcome.rows} rows")
        else:
            print(f"  {outcome.symbol:6s} {outcome.status:<18s} {outcome.detail[:60]}")

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "mubasher",
        "authenticated": False,
        "authentication_note": (
            "Deliberately anonymous: a signed-in session produced byte-identical "
            "statement objects for COMI, AIFI and TMGH on 2026-09-24."
        ),
        "min_interval_seconds": args.min_interval,
        "results": [o.summary() for o in outcomes],
    }
    (out_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    ok = sum(1 for o in outcomes if o.status == "ok")
    print(f"\n  {ok}/{len(outcomes)} collected -> {out_root}")
    return 0 if ok == len(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
