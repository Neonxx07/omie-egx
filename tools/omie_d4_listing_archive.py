"""D4: EGX's listing and delisting notices, kept raw, a few requests a day.

    .venv/bin/python tools/omie_d4_listing_archive.py [--max-requests 8]

EGX's news-search sections found by a one-page probe on 2026-11-24:
11 "Listing Announcements" (~13,000, most of them T-bills), 12 "Listing Committee Decisions",
13 "Listing/Delisting Requests"; 4 "Corporate Actions" (D5 dividends); and (roadmap Phase 0,
2026-12-05) 7 insider and treasury-share deals and 3 FRA releases, which carry the tender offers. Each section is fetched by calendar year, 200 rows a page (EGX's cap),
so a page never shifts when new notices arrive; a finished year gets a ``.done`` marker (the
current year never does). Resumable: pages already on disk are not asked again. Shares the
EGX collection lock and the daily request ledger with the nightly run (EGX_TOLERATED).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "warehouse" / "src")]

from warehouse.egx_http import CollectionLock, HttpFetcher, RequestLedger  # noqa: E402

URL = "https://beta.egx.com.eg/api/bff/egx/news-search"
SECTIONS = (12, 13, 4, 7, 3, 11)  # 4: dividends (D5); 7: insider deals; 3: tender offers; 11 (T-bills) last
#: Sections small enough for one request over the whole range (12: 14 notices, 13: 98, probe 2026-11-24);
#: year 0 in a (section, year, page) means the whole range, asked again once a week.
SMALL, SMALL_REFRESH_DAYS = (12, 13), 7
#: Section 7 is held quarterly 2016Q1-2026Q3 in ``news-search-history``; here only the open year is kept current.
FIRST_YEAR_BY = {7: 2026}
FIRST_YEAR, PAGE_SIZE, EGX_TOLERATED = 2010, 200, 22  # EGX caps a page at 200 (asked 500, got 200)
OUT = ROOT / "egx_data" / "raw" / "bff" / "egx" / "listing-archive"


def body(section: int, year: int, page: int) -> dict[str, object]:
    start, end = (f"{FIRST_YEAR}-01-01", date.today().isoformat()) if year == 0 else (f"{year}-01-01", f"{year}-12-31")
    return {"marketSessionNews": False, "secIds": [section], "interval": 50, "pageNumber": page,
            "pageSize": PAGE_SIZE, "count": PAGE_SIZE, "dateFrom": start, "dateTo": end}


def name(year: int) -> str:
    return "all" if year == 0 else str(year)


def todo(today: date) -> list[tuple[int, int, int]]:
    """(section, year, page) still to fetch; page 1 first, later pages once page 1 names the total."""
    out = []
    for section in SECTIONS:
        if section in SMALL:
            # shortcut: one page of 200 holds the whole section; if one ever outgrows it, move it out of SMALL.
            asked = OUT / f"sec{section}" / "all.asked"
            fresh = asked.exists() and (today - date.fromisoformat(asked.read_text())).days < SMALL_REFRESH_DAYS
            if not fresh:
                out.append((section, 0, 1))
            continue
        for year in range(today.year, FIRST_YEAR_BY.get(section, FIRST_YEAR) - 1, -1):
            folder = OUT / f"sec{section}"
            if (folder / f"{year}.done").exists():
                continue
            first = folder / f"{year}_p1.json"
            asked = folder / f"{year}.asked"
            stale = year == today.year and (not asked.exists() or asked.read_text() != today.isoformat())
            if stale or not first.exists():
                out.append((section, year, 1))
                continue
            # shortcut: later pages of the open year are not re-asked, so a notice can shift past them; rows are
            # deduplicated by code when read, and the year is complete once it closes.
            pages = math.ceil((json.loads(first.read_text()).get("totalCount") or 0) / PAGE_SIZE)
            out += [(section, year, p) for p in range(2, pages + 1) if not (folder / f"{year}_p{p}.json").exists()]
    return out


def mark_done(section: int, year: int, today: date) -> None:
    folder = OUT / f"sec{section}"
    first = folder / f"{year}_p1.json"
    if year in (0, today.year) or not first.exists():
        return
    pages = math.ceil((json.loads(first.read_text()).get("totalCount") or 0) / PAGE_SIZE)
    if all((folder / f"{year}_p{p}.json").exists() for p in range(1, pages + 1)):
        (folder / f"{year}.done").write_text("")


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser().parse_known_args(argv)[1]
    cap = int(args[args.index("--max-requests") + 1]) if "--max-requests" in args else 8
    today = date.today()
    lock, ledger = CollectionLock(), RequestLedger()
    if not lock.acquire(wait_seconds=0):
        print("another EGX job holds the collection lock; try later")
        return 0
    asked = 0
    try:
        with HttpFetcher(min_interval=5.0, ledger=ledger) as fetcher:
            while asked < cap and ledger.today() + 1 <= EGX_TOLERATED:
                pending = todo(today)
                if not pending:
                    break
                section, year, page = pending[0]
                status, text, _ = fetcher.fetch(URL, json_body=body(section, year, page))
                asked += 1
                try:
                    payload = json.loads(text)
                except ValueError:
                    print(f"sec{section} {name(year)} p{page}: HTTP {status}, not JSON; stopped")
                    break
                folder = OUT / f"sec{section}"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"{name(year)}_p{page}.json").write_text(text)
                mark_done(section, year, today)
                print(f"sec{section} {name(year)} p{page}: {len(payload.get('data') or [])} of {payload.get('totalCount')}")
                if year in (0, today.year) and page == 1:   # open year daily, small sections weekly
                    (folder / f"{name(year)}.asked").write_text(today.isoformat())
    finally:
        lock.release()
    left = len(todo(today))
    print(f"{asked} EGX requests; {left} pages left (the current year is always asked again)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
