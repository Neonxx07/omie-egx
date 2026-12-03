"""EGX's archive of financial-results announcements, back to 2010, a few requests a night.

Found 2026-11-01: the beta BFF's ``news-search`` serves disclosures back to
at least 2015 (2,631 in 2015 Q1). The **"Financial Results" section
(``secId`` 6)** holds each company's results form (period, net profit with
its comparative, currency, audit status), the same text the daily
``financial-statements`` capture keeps from now on. One page holds up to 200
rows, so 2010 to today is about 100 requests: OMIE's own multi-year profit
history, from EGX's own filings, with no OCR (``fundamentals_feed`` parses
it).

Under ADR 0046:
* honest identity, paced;
* every request counted in the shared daily ledger;
* a refusal ends the night (and is recorded);
* the night's share is capped so the price backfill and the daily capture
  keep theirs.

Newest quarters first, since recent years matter most to valuation. Each
page is kept raw; a quarter is final once all its pages are held, and
quarters still in progress are left for later. Resumes across nights by
looking at what it already holds.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from warehouse.egx_http import is_block
from warehouse.layout import Warehouse

__all__ = ["DISCLOSURE_SECTION_IDS", "FIRST_QUARTER", "PAGE_SIZE", "RESULTS_SECTION", "ResultsRun", "archive_dir",
           "backfill_disclosures", "backfill_results", "disclosure_dir", "disclosure_rows", "quarters"]

URL = "https://beta.egx.com.eg/api/bff/egx/news-search"
RESULTS_SECTION = 6
PAGE_SIZE = 200
FIRST_QUARTER = (2010, 1)
SETTLE_DAYS = 10            # a quarter is asked for only once it ended this long ago


def archive_dir(warehouse: Warehouse) -> Path:
    return warehouse.raw / "bff" / "egx" / "news-search-history" / "results"


def quarters(today: date, first: tuple[int, int] = FIRST_QUARTER) -> list[tuple[str, date, date]]:
    """(label, first day, last day) for every settled quarter, newest first."""
    out = []
    year, q = first
    while True:
        start = date(year, 3 * (q - 1) + 1, 1)
        end = (date(year + (q == 4), (3 * q) % 12 + 1, 1)) - timedelta(days=1)
        if end + timedelta(days=SETTLE_DAYS) > today:
            break
        out.append((f"{year}Q{q}", start, end))
        year, q = (year + 1, 1) if q == 4 else (year, q + 1)
    return out[::-1]


def _body(start: date, end: date, page: int) -> dict[str, Any]:
    return {"marketSessionNews": False, "secIds": [RESULTS_SECTION], "interval": 50, "pageNumber": page,
            "pageSize": PAGE_SIZE, "count": PAGE_SIZE, "dateFrom": start.isoformat(), "dateTo": end.isoformat()}


@dataclass
class ResultsRun:
    requests: int = 0
    pages_saved: int = 0
    quarters_completed: list[str] = field(default_factory=list)
    stopped_reason: str | None = None
    skipped: list[str] = field(default_factory=list)   # refused pages; asked again next run


def backfill_results(warehouse: Warehouse, fetch: Callable[..., tuple[int | None, str, str]], *,
                     max_requests: int, room: Callable[[], bool] = lambda: True,
                     today: date | None = None) -> ResultsRun:
    """Fetch missing results pages, newest quarter first, until ``max_requests`` or no ``room``."""
    folder = archive_dir(warehouse)
    folder.mkdir(parents=True, exist_ok=True)
    run = ResultsRun()
    for label, start, end in quarters(today or date.today()):
        if (folder / f"{label}.done").exists():
            continue
        page = 1
        while True:
            path = folder / f"{label}_p{page}.json"
            if path.exists():
                payload = json.loads(path.read_text(encoding="utf-8"))
            else:
                if run.requests >= max_requests or not room():
                    run.stopped_reason = run.stopped_reason or "tonight's share of the EGX budget is used"
                    return run
                status, text, detail = fetch(URL, json_body=_body(start, end, page))
                run.requests += 1
                if is_block(status, text, detail):
                    run.skipped.append(f"EGX refused {label} page {page} ({detail or status}); skipped")
                    break
                try:
                    payload = json.loads(text)
                except ValueError:
                    run.stopped_reason = f"{label} page {page}: not JSON; stopped"
                    return run
                if status != 200 or not payload.get("success", True):
                    run.stopped_reason = f"{label} page {page}: HTTP {status}; stopped"
                    return run
                path.write_text(text, encoding="utf-8")
                run.pages_saved += 1
            pages = int(payload.get("totalPages") or 1)
            if page >= pages:
                (folder / f"{label}.done").write_text(json.dumps({"pages": pages,
                                                                  "rows": payload.get("totalCount")}), encoding="utf-8")
                run.quarters_completed.append(label)
                break
            page += 1
    return run


# --- The disclosure archive (ROADMAP_2027 task: sections beyond results), 2026-11-08 -------------------------

#: news-search disclosure sections other than results (6). Their names come from EGX's own rows, not from
#: an assumed id table: the first page of each section's newest quarter is asked first and names it.
DISCLOSURE_SECTION_IDS = (3, 4, 5, 7, 8, 16)
#: Most useful first (owner, 2026-11-14: the whale agent): insider and treasury trades; shareholding forms
#: (named holders of 5% or more); dividends, splits and bonus shares; assemblies; then everything else.
SECTION_PRIORITY = ("Insider Trading Executions/Treasury Stocks", "Shareholding Structure", "Corporate Actions",
                    "General Assemblies", "Trading Notices", "General")


def disclosure_dir(warehouse: Warehouse, section: int) -> Path:
    return warehouse.raw / "bff" / "egx" / "news-search-history" / f"sec{section}"


def _section_body(section: int, start: date, end: date, page: int) -> dict[str, Any]:
    return {**_body(start, end, page), "secIds": [section]}


def _section_name(folder: Path) -> str | None:
    marker = folder / "section.name"
    return marker.read_text(encoding="utf-8").strip() or None if marker.exists() else None


def _order(warehouse: Warehouse) -> list[int]:
    def rank(section: int) -> tuple[int, int]:
        name = _section_name(disclosure_dir(warehouse, section))
        if name is None:
            return (-1, section)                       # not yet named: ask first, so it can be ordered
        return (SECTION_PRIORITY.index(name) if name in SECTION_PRIORITY else len(SECTION_PRIORITY), section)
    return sorted(DISCLOSURE_SECTION_IDS, key=rank)


def backfill_disclosures(warehouse: Warehouse, fetch: Callable[..., tuple[int | None, str, str]], *,
                         max_requests: int, room: Callable[[], bool] = lambda: True,
                         today: date | None = None) -> ResultsRun:
    """EGX's disclosures by section, newest quarter first, most useful section first; same rules as results."""
    run = ResultsRun()
    all_quarters = quarters(today or date.today())
    for section in _order(warehouse):
        folder = disclosure_dir(warehouse, section)
        folder.mkdir(parents=True, exist_ok=True)
        for label, start, end in all_quarters:
            if (folder / f"{label}.done").exists():
                continue
            page = 1
            while True:
                path = folder / f"{label}_p{page}.json"
                if path.exists():
                    payload = json.loads(path.read_text(encoding="utf-8"))
                else:
                    if run.requests >= max_requests or not room():
                        run.stopped_reason = run.stopped_reason or "tonight's share of the EGX budget is used"
                        return run
                    status, text, detail = fetch(URL, json_body=_section_body(section, start, end, page))
                    run.requests += 1
                    if is_block(status, text, detail):
                        run.skipped.append(f"EGX refused section {section} {label} page {page} "
                                           f"({detail or status}); skipped")
                        break
                    try:
                        payload = json.loads(text)
                    except ValueError:
                        run.stopped_reason = f"section {section} {label} page {page}: not JSON; stopped"
                        return run
                    if status != 200 or not payload.get("success", True):
                        run.stopped_reason = f"section {section} {label} page {page}: HTTP {status}; stopped"
                        return run
                    path.write_text(text, encoding="utf-8")
                    run.pages_saved += 1
                rows = payload.get("data") or []
                if _section_name(folder) is None and rows:
                    (folder / "section.name").write_text(str(rows[0].get("section") or "").strip(),
                                                         encoding="utf-8")
                pages = int(payload.get("totalPages") or 1)
                if page >= pages:
                    (folder / f"{label}.done").write_text(json.dumps({"pages": pages, "rows":
                                                                      payload.get("totalCount")}), encoding="utf-8")
                    run.quarters_completed.append(f"sec{section} {label}")
                    break
                page += 1
            if _section_name(folder) is None:
                continue
            if any(_section_name(disclosure_dir(warehouse, s)) is None for s in DISCLOSURE_SECTION_IDS
                   if s != section):
                break                                    # name every section before going deep in one
    return run


def disclosure_rows(warehouse: Warehouse) -> list[dict[str, Any]]:
    """Every archived disclosure once (by EGX's code): when, who, section, heading and text."""
    seen: dict[int, dict[str, Any]] = {}
    for section in DISCLOSURE_SECTION_IDS:
        for path in sorted(disclosure_dir(warehouse, section).glob("*_p*.json")):
            for r in json.loads(path.read_text(encoding="utf-8")).get("data") or []:
                code = r.get("code")
                if code is None:
                    continue
                seen[int(code)] = {"code": int(code), "published": str(r.get("dateStamp") or ""),
                                   "isin": str(r.get("isin") or "").strip() or None,
                                   "section": str(r.get("section") or "").strip(),
                                   "heading": str(r.get("heading") or ""), "heading_ar": str(r.get("headingArabic") or ""),
                                   "content": str(r.get("content") or "")}
    return sorted(seen.values(), key=lambda r: (r["published"], r["code"]))
