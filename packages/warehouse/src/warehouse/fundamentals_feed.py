"""Official, dated fundamentals from EGX's own daily snapshots.

Two silver tables, rebuilt from the raw daily captures (``raw/daily/*``):

* ``silver/stock_info_history`` -- one row per security per trade date from
  ``stock-info``: listed shares, market cap, P/E, dividend yield, the last
  cash dividend and its payment date. EGX publishes only today's snapshot, so
  this history exists only from OMIE's first capture (2026-10-18) onward; it
  is point-in-time by construction.
* ``silver/statement_announcements`` -- one row per EGX financial-statement
  announcement (``financial-statements-filter``): ISIN, period, consolidated
  or standalone, net profit with its sign (and a stated "Value In Thousand"
  unit applied), audit status, the PDF link and the announcement time. The feed keeps about four months; the daily capture
  keeps the rest.

Nothing is inferred that EGX did not state. Net profit is a sentence in the
announcement and **its sign is in the label** ("Net Loss"), never in the
number; its unit is not stated, so it is corroboration for statements read
from the PDF, not a figure on its own (``FINANCIAL_STATEMENTS_DISCOVERY.md``).
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from warehouse.layout import Warehouse

__all__ = [
    "Announcement",
    "build_statement_announcements",
    "build_stock_info_history",
    "parse_announcement",
]

_LINE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_PERIOD = re.compile(r"From\s+(\d{2})/(\d{2})/(\d{4})\s+To\s+(\d{2})/(\d{2})/(\d{4})", re.IGNORECASE)
_REUTERS = re.compile(r"\(([A-Z0-9]{2,8}\.CA)\)")
_PDF = re.compile(r'href="([^"]+\.pdf)"', re.IGNORECASE)
_ISIN = re.compile(r"\bEG[A-Z0-9]{10}\b")
_AMOUNT = re.compile(r"^([\d,]+(?:\.\d+)?)(?:\s*value\s+in\s+(thousand|million|billion)s?)?$", re.IGNORECASE)
_UNIT = {None: 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}


@dataclass(frozen=True)
class Announcement:
    code: int
    announced_at: str              # EGX's dateStamp, Cairo time, no timezone in the source
    heading: str
    isin: str | None
    reuters: str | None
    shape: str                     # results | attachment | other
    scope: str | None              # standalone | consolidated | None (not stated)
    period_start: str | None
    period_end: str | None
    net_profit: float | None       # signed by its label; unit not stated
    comparative_start: str | None
    comparative_end: str | None
    comparative_net_profit: float | None
    currency: str | None
    audit_status: str | None
    pdf_path: str | None


def _iso(d: str, m: str, y: str) -> str | None:
    """None for a date that cannot exist (EGX form 87269, 2010: "31/13/2009"): never guessed."""
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def _signed(label: str, value: str) -> float | None:
    """'Net Profit : 134,555' -> +134555; 'Net Comparative Loss : 2,417,093' -> -2417093."""
    m = _AMOUNT.match(value.strip())
    if not m:
        return None
    # "2,898,967 Value In Thousand" (EFG Holding's forms): the unit is stated on the form and applied here;
    # a bare figure stands as printed, its unit unstated (FINANCIAL_STATEMENTS_DISCOVERY.md).
    amount = float(m.group(1).replace(",", "")) * _UNIT[m.group(2).lower() if m.group(2) else None]
    low = label.lower()
    if "loss" in low:
        return -amount
    if "profit" in low:
        return amount
    return None


def parse_announcement(row: dict[str, Any]) -> Announcement:
    """One ``financial-statements-filter`` row. Both content shapes, both label spellings."""
    content = html.unescape(str(row.get("content") or ""))
    heading = html.unescape(str(row.get("heading") or "")).strip()
    lines = [_TAG.sub("", part).strip() for part in _LINE.split(content)]
    fields: list[tuple[str, str]] = []
    for line in lines:
        if ":" in line:
            label, _, value = line.partition(":")
            fields.append((label.strip(), value.strip()))

    isin_match = next((m for k, v in fields if k.lower() in ("isin code", "symbols")
                       for m in [_ISIN.search(v)] if m), None)
    isin = isin_match.group(0) if isin_match else None
    reuters = next((v for k, v in fields if k.lower() == "reuters"), None)
    if not reuters:
        found = _REUTERS.search(heading)
        reuters = found.group(1) if found else None

    periods: list[tuple[str, str, str]] = []           # (label, start, end)
    amounts: list[tuple[str, float | None]] = []
    for label, value in fields:
        p = _PERIOD.search(value)
        if label.lower().startswith("f/s") and p:
            start, end = _iso(*p.group(1, 2, 3)), _iso(*p.group(4, 5, 6))
            if start and end:
                periods.append((label, start, end))
        elif "net" in label.lower() and ("profit" in label.lower() or "loss" in label.lower()):
            amounts.append((label, _signed(label, value)))
    current = [a for a in amounts if "comparative" not in a[0].lower()]
    comparative = [a for a in amounts if "comparative" in a[0].lower()]

    text = " ".join([heading, *[k for k, _ in fields]]).lower()
    scope = "standalone" if "standalone" in text else "consolidated" if "consolidated" in text else None
    shape = "results" if periods or amounts else "attachment" if _PDF.search(content) else "other"
    pdf = _PDF.search(content)
    return Announcement(
        code=int(row.get("code") or 0),
        announced_at=str(row.get("dateStamp") or ""),
        heading=heading,
        isin=isin,
        reuters=reuters,
        shape=shape,
        scope=scope,
        period_start=periods[0][1] if periods else None,
        period_end=periods[0][2] if periods else None,
        net_profit=current[0][1] if current else None,
        comparative_start=periods[1][1] if len(periods) > 1 else None,
        comparative_end=periods[1][2] if len(periods) > 1 else None,
        comparative_net_profit=comparative[0][1] if comparative else None,
        currency=next((v for k, v in fields if k.lower() == "currency"), None),
        audit_status=next((v for k, v in fields if k.lower() == "audit status"), None),
        pdf_path=pdf.group(1) if pdf else None,
    )


def _rows(payload: Any) -> list[dict[str, Any]]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, dict):
        data = data.get("data")
    return [r for r in (data or []) if isinstance(r, dict)]


def _captures(warehouse: Warehouse, source: str) -> list[tuple[str, Path]]:
    out = []
    for path in sorted((warehouse.raw / "daily").glob(f"*/{source}.json")):
        out.append((path.parent.name, path))
    return out


def build_statement_announcements(warehouse: Warehouse) -> dict[str, Any]:
    """``silver/statement_announcements``: every announcement ever captured, once."""
    import polars as pl

    by_code: dict[int, tuple[str, str, Announcement]] = {}
    archive = warehouse.raw / "bff" / "egx" / "news-search-history" / "results"
    sources = [(day, path, "daily") for day, path in _captures(warehouse, "financial-statements")]
    sources += [(datetime.fromtimestamp(p.stat().st_mtime).date().isoformat(), p, "archive")
                for p in sorted(archive.glob("*_p*.json"))] if archive.exists() else []
    for day, path, origin in sources:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for row in _rows(payload):
            a = parse_announcement(row)
            if a.code and a.code not in by_code:      # the first capture that saw it is when OMIE knew
                by_code[a.code] = (day, origin, a)
    target = warehouse.silver / "statement_announcements" / "statement_announcements.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    # ``announced_at`` is when EGX published it (the point-in-time date); ``first_captured`` and
    # ``source`` say how OMIE came to hold it: the daily capture, or the archive backfill.
    records = [{**asdict(a), "first_captured": day, "source": origin}
               for day, origin, a in sorted(by_code.values(), key=lambda x: x[2].code)]
    frame = pl.DataFrame(records, infer_schema_length=None) if records else pl.DataFrame(
        schema={"code": pl.Int64, "first_captured": pl.Utf8})
    frame.write_parquet(target)
    return {"announcements": frame.height, "path": str(target)}


_STOCK_INFO_FIELDS = {
    "isin": "isin", "reuters": "reuters", "name": "name", "sector": "sector",
    "listinG_DATE": "listing_date", "listeD_SHARES": "listed_shares", "paR_VALUE": "par_value",
    "lasT_TRADE_DATE": "trade_date", "lasT_CP": "close", "lasT_VAL": "value_traded", "lasT_VOL": "volume",
    "markeT_CAP": "market_cap", "pe": "pe", "yield": "dividend_yield", "coupoN_VALUE": "last_cash_dividend",
    "paY_DATE": "last_dividend_pay_date", "coupoN_COUNT": "coupon_count", "curr": "currency",
}


def _day(value: Any) -> str | None:
    text = str(value or "")[:10]
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def build_stock_info_history(warehouse: Warehouse) -> dict[str, Any]:
    """``silver/stock_info_history``: one row per (ISIN, trade date), the latest capture of it."""
    import polars as pl

    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for day, path in _captures(warehouse, "stock-info"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for raw in _rows(payload):
            rec = {new: raw.get(old) for old, new in _STOCK_INFO_FIELDS.items()}
            for key in ("trade_date", "listing_date", "last_dividend_pay_date"):
                rec[key] = _day(rec[key])
            if not rec["isin"] or not rec["trade_date"]:
                continue
            rec["captured"] = day
            rows[(rec["isin"], rec["trade_date"])] = rec       # later capture of the same trade date wins
    target = warehouse.silver / "stock_info_history" / "stock_info_history.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    frame = pl.DataFrame(list(rows.values()), infer_schema_length=None) if rows else pl.DataFrame(
        schema={"isin": pl.Utf8, "trade_date": pl.Utf8})
    if rows:
        frame = frame.with_columns(
            pl.col("trade_date").str.to_date(), pl.col("listing_date").str.to_date(),
            pl.col("last_dividend_pay_date").str.to_date(),
            *(pl.col(c).cast(pl.Float64, strict=False) for c in
              ("listed_shares", "par_value", "close", "value_traded", "volume", "market_cap", "pe",
               "dividend_yield", "last_cash_dividend", "coupon_count")),
        ).sort(["isin", "trade_date"])
    frame.write_parquet(target)
    return {"rows": frame.height, "securities": frame["isin"].n_unique() if rows else 0,
            "trade_dates": frame["trade_date"].n_unique() if rows else 0, "path": str(target)}
