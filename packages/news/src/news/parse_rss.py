"""RSS 2.0 and Atom feeds, parsed defensively with the standard library.

A feed is untrusted input. Documents carrying a DOCTYPE or ENTITY
declaration are refused before parsing (entity-expansion attacks need one),
and oversized documents are refused outright. A malformed feed raises
:class:`MalformedFeed`, which the catcher records as a failed capture.

Timestamps: RSS ``pubDate`` is RFC 822 and carries an offset; Atom
``updated``/``published`` are ISO 8601. A timestamp with no offset is kept as
``None`` with the raw string, never assumed to be UTC.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from news.model import ItemDraft

__all__ = ["MAX_FEED_BYTES", "MalformedFeed", "parse_feed"]

MAX_FEED_BYTES = 5_000_000
_ATOM = "{http://www.w3.org/2005/Atom}"


class MalformedFeed(ValueError):
    """The bytes are not a feed OMIE will parse."""


def _strip(text: str | None) -> str:
    return " ".join((text or "").split())


def _rfc822(raw: str) -> tuple[datetime | None, str]:
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None, "unparseable pubDate"
    if parsed.tzinfo is None:
        return None, "pubDate has no offset; not assumed"
    return parsed, "offset stated in pubDate"


def _iso(raw: str) -> tuple[datetime | None, str]:
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None, "unparseable Atom date"
    if parsed.tzinfo is None:
        return None, "Atom date has no offset; not assumed"
    return parsed, "offset stated in Atom date"


def _language(*texts: str) -> str:
    arabic = sum(1 for t in texts for ch in t if "؀" <= ch <= "ۿ")
    latin = sum(1 for t in texts for ch in t if ch.isascii() and ch.isalpha())
    return "ar" if arabic > latin else "en"


def parse_feed(data: bytes, *, keep_body: bool) -> list[ItemDraft]:
    """``keep_body`` is the source's verdict: False stores no body text."""
    if len(data) > MAX_FEED_BYTES:
        raise MalformedFeed(f"feed larger than {MAX_FEED_BYTES} bytes")
    head = data[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in data.upper():
        raise MalformedFeed("DOCTYPE/ENTITY declarations are refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise MalformedFeed(f"not well-formed XML: {error}") from error

    drafts: list[ItemDraft] = []
    if root.tag == "rss" or root.find("channel") is not None:
        for item in root.iter("item"):
            link = _strip(item.findtext("link"))
            guid = _strip(item.findtext("guid")) or link
            title = _strip(item.findtext("title"))
            summary = _strip(item.findtext("description"))
            raw = _strip(item.findtext("pubDate")) or None
            when, basis = _rfc822(raw) if raw else (None, "not stated")
            if not guid:
                continue
            drafts.append(ItemDraft(guid, link, _language(title, summary), title,
                                    summary if keep_body else summary[:500], None, when, raw, basis))
    elif root.tag == f"{_ATOM}feed":
        for entry in root.iter(f"{_ATOM}entry"):
            ident = _strip(entry.findtext(f"{_ATOM}id"))
            link_el = entry.find(f"{_ATOM}link")
            link = link_el.get("href", "") if link_el is not None else ""
            title = _strip(entry.findtext(f"{_ATOM}title"))
            summary = _strip(entry.findtext(f"{_ATOM}summary"))
            raw = _strip(entry.findtext(f"{_ATOM}published") or entry.findtext(f"{_ATOM}updated")) or None
            when, basis = _iso(raw) if raw else (None, "not stated")
            if not (ident or link):
                continue
            drafts.append(ItemDraft(ident or link, link, _language(title, summary), title,
                                    summary if keep_body else summary[:500], None, when, raw, basis))
    else:
        raise MalformedFeed(f"root element {root.tag!r} is neither RSS nor Atom")
    return drafts
