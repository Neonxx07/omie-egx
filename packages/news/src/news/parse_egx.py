"""EGX disclosures from the BFF ``news-search`` endpoint (ADR 0046).

**Request** (read from the site's own code, 2026-10-18): ``POST
/api/bff/egx/news-search`` with ``{"marketSessionNews": false, "secIds":
[...], "interval": 50, "pageNumber": n, "pageSize": 50, "count": 50,
"dateFrom": "YYYY-MM-DD", "dateTo": "YYYY-MM-DD"}``. Section ids: disclosure
3-8 and 16, members 10, listing 11-13.

**Row** fields used: ``code`` (the disclosure id), ``dateStamp``,
``heading``/``headingArabic``, ``content``/``contentArabic``, ``section``,
``isin``, ``attachments``.

**Quirks, handled rather than trusted:**

* ``dateStamp`` has **no offset** (``2026-09-20T15:44:23``). EGX publishes
  Cairo local time; the offset is applied with ``zoneinfo`` (which knows
  Egypt's daylight-saving rules) and ``timezone_basis`` says so.
* ``companyName`` holds the **Arabic** name and ``companyNameArabic`` the
  English one (observed 2026-09-20). Names are not taken from these fields.
* ``section`` is space-padded.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from news.model import ItemDraft

__all__ = ["CAIRO", "DISCLOSURE_SECTIONS", "parse_news_search", "request_body"]

CAIRO = ZoneInfo("Africa/Cairo")
DISCLOSURE_SECTIONS = (3, 4, 5, 6, 7, 8, 16, 10, 11, 12, 13)
TZ_BASIS = "dateStamp has no offset; EGX local time assumed (Africa/Cairo, zoneinfo)"
DETAIL_URL = "https://www.egx.com.eg/en/NewsDetails.aspx?NewsID={code}"


def request_body(page: int, *, date_from: str | None = None, date_to: str | None = None,
                 page_size: int = 50) -> dict[str, Any]:
    body: dict[str, Any] = {"marketSessionNews": False, "secIds": list(DISCLOSURE_SECTIONS),
                            "interval": 50, "pageNumber": page, "pageSize": page_size, "count": 50}
    if date_from:
        body["dateFrom"] = date_from
    if date_to:
        body["dateTo"] = date_to
    return body


def _text(row: dict[str, Any], key: str) -> str:
    value = row.get(key)
    return str(value).strip() if value not in (None, "None") else ""


def _published(raw: str) -> datetime | None:
    try:
        naive = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return naive.replace(tzinfo=CAIRO) if naive.tzinfo is None else naive


def _attachments(raw: object) -> tuple[str, ...]:
    if isinstance(raw, list):
        items = raw
    else:
        try:
            items = json.loads(str(raw)) if raw else []
        except ValueError:
            return ()
    out = []
    for a in items if isinstance(items, list) else []:
        if isinstance(a, dict):
            out.append(str(a.get("url") or a.get("path") or a.get("name") or ""))
        else:
            out.append(str(a))
    return tuple(x for x in out if x)


def parse_news_search(payload: Any) -> list[ItemDraft]:
    """Rows → drafts. A row without a ``code`` cannot be versioned and is
    skipped; the caller counts skips, so nothing disappears silently."""
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data if isinstance(data, list) else (data or {}).get("data") if isinstance(data, dict) else []
    drafts: list[ItemDraft] = []
    for row in rows or []:
        if not isinstance(row, dict) or not _text(row, "code"):
            continue
        code = _text(row, "code")
        raw_time = _text(row, "dateStamp") or None
        en_title, ar_title = _text(row, "heading"), _text(row, "headingArabic")
        en_body, ar_body = _text(row, "content"), _text(row, "contentArabic")
        isin = _text(row, "isin").upper() or None
        drafts.append(ItemDraft(
            source_item_id=code, url=DETAIL_URL.format(code=code),
            language="en+ar" if en_title and ar_title else ("ar" if ar_title else "en"),
            title=en_title or ar_title, summary=en_body or ar_body,
            body=None, published_at=_published(raw_time) if raw_time else None,
            published_at_raw=raw_time, timezone_basis=TZ_BASIS if raw_time else "not stated",
            isin=isin, section=_text(row, "section") or None,
            attachments=_attachments(row.get("attachments")),
            title_alt=ar_title if en_title else None, summary_alt=ar_body if en_body else None,
        ))
    return drafts
