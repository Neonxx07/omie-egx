"""FRA — Egypt's Financial Regulatory Authority. The first adapter.

**This adapter cannot currently run.** ``govdata.access`` records why: as of
2026-08-25 `fra.gov.eg` serves its homepage normally but its web-application
firewall rejects the request for ``robots.txt``, returning a *"Request
Rejected — You are not authorized to access this Page"* body. With no readable
robots.txt there is nothing to obey, and the rejection is itself an access
control. FRA's terms of use have also never been retrieved.

It is implemented anyway, and fully tested against an injected fetcher,
because the blocker is a permission fact rather than a design question. When
the position is established the adapter runs unchanged.

**Two things it deliberately does not do.**

*No invented endpoints.* ``listing_urls`` is supplied by the caller. This
module hardcodes no path on `fra.gov.eg`, because every path not observed on a
real page would be a guess — and requesting guessed paths is the behaviour
ADR 0026 recorded as disqualifying.

*No publication-date parsing.* ``HtmlListingSource`` leaves
``publication_date`` as ``None``. A date parser has to be written against the
markup a site actually emits, and this site's listing pages cannot be
inspected under permitted access. Writing one against imagined markup would
produce a parser that silently yields wrong dates, and a wrong publication
date is worse than an absent one — it is the ``knowledge_date`` axis of
everything built on top.
"""

from __future__ import annotations

from govdata.source import (
    DEFAULT_DOCUMENT_EXTENSIONS,
    Clock,
    Fetcher,
    HtmlListingSource,
)

SOURCE_NAME = "fra"

#: The institution's public root, for documentation and provenance only.
#: Nothing derives a document path from it.
FRA_HOME = "https://fra.gov.eg/"


def fra_source(
    listing_urls: tuple[str, ...],
    fetcher: Fetcher,
    extensions: tuple[str, ...] = DEFAULT_DOCUMENT_EXTENSIONS,
    clock: Clock | None = None,
) -> HtmlListingSource:
    """Build the FRA source over caller-supplied listing pages."""
    return HtmlListingSource(
        name=SOURCE_NAME,
        listing_urls=listing_urls,
        fetcher=fetcher,
        extensions=extensions,
        clock=clock,
    )
