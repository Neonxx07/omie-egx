"""Scrape pages with Scrapling and keep them (ADR 0056).

    .venv/bin/python tools/omie_scrape.py URL [URL ...] [--mode http|browser|stealth]
                                          [--css SELECTOR] [--from-file urls.txt]

Pages are saved under ``egx_data/raw/scrape/YYYY-MM-DD/`` with a manifest line each.
``--css`` prints what the selector matches on each page (e.g. ``"table td::text"``).
Bounded: one page at a time, 3 s apart, at most 50 per run, low priority.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

from egxdata.scrape import MAX_PAGES, MODES, fetch_many

ROOT = Path(__file__).resolve().parent.parent / "egx_data"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scrape pages with Scrapling and keep them.")
    parser.add_argument("urls", nargs="*")
    parser.add_argument("--from-file", type=Path, help="one URL per line")
    parser.add_argument("--mode", choices=MODES, default="http")
    parser.add_argument("--css", help="print the matches of this selector on each page")
    parser.add_argument("--limit", type=int, default=MAX_PAGES)
    args = parser.parse_args(argv)
    urls = list(args.urls)
    if args.from_file:
        urls += [line.strip() for line in args.from_file.read_text().splitlines()
                 if line.strip() and not line.startswith("#")]
    if not urls:
        parser.error("give at least one URL")
    try:
        os.nice(10)
    except OSError:
        pass

    folder = ROOT / "raw" / "scrape" / date.today().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    saved = 0
    for page in fetch_many(urls, mode=args.mode, limit=args.limit):
        name = hashlib.sha256(page.url.encode()).hexdigest()[:16]
        if page.html:
            (folder / f"{name}.html").write_text(page.html, encoding="utf-8")
            saved += 1
        with (folder / "manifest.jsonl").open("a", encoding="utf-8") as manifest:
            manifest.write(json.dumps({"url": page.url, "final_url": page.final_url, "mode": page.mode,
                                       "status": page.status, "error": page.error,
                                       "fetched_at": page.fetched_at, "file": f"{name}.html"}) + "\n")
        print(f"{page.status or '---'}  {page.url}" + (f"  ({page.error})" if page.error else ""))
        if args.css and page.html:
            for match in page.css(args.css):
                print(f"    {match.strip()}")
    print(f"Saved {saved} page(s) to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
