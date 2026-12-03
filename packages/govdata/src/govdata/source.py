"""The source-adapter interface, and the one discovery mechanism shared so far.

FRA is the first adapter. CBE, EGX, MCDR and CAPMAS are the intended next
ones, so the interface is deliberately narrow: a source discovers documents
and says nothing about how they are stored, hashed or deduplicated. Those are
the collector's job and are identical for every source.

The HTTP surface is a Protocol with an injected implementation, following
``gold.adapters.http`` and ``egxdata.adapters.eodhd``: tests supply a fake and
never touch the network (ADR 0019). This component ships code that acquires
documents, never documents themselves.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Mapping, Protocol
from urllib.parse import urljoin, urlparse

from govdata.documents import DiscoveredDocument


@dataclass(frozen=True)
class FetchResult:
    """One fetched resource, as received."""

    url: str
    content: bytes
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)

    def header(self, name: str) -> str | None:
        """Case-insensitive header lookup — servers vary in casing."""
        lowered = {k.lower(): v for k, v in self.headers.items()}
        return lowered.get(name.lower())


class Fetcher(Protocol):
    """The whole network surface this component depends on."""

    def fetch(self, url: str) -> FetchResult: ...


class DocumentSource(Protocol):
    """A government data source that can enumerate its own documents.

    ``discover`` returns what the source *says exists*. It performs no
    downloads of the documents themselves — separating discovery from
    retrieval is what lets the collector skip a known URL without spending a
    request on it.
    """

    @property
    def name(self) -> str: ...

    def discover(self) -> list[DiscoveredDocument]: ...


#: Extensions treated as documents rather than as navigation. Conservative on
#: purpose: an over-broad filter turns a listing page into a crawl, and this
#: component is explicitly not a crawler.
DEFAULT_DOCUMENT_EXTENSIONS: tuple[str, ...] = (
    ".pdf", ".xls", ".xlsx", ".doc", ".docx", ".csv",
)


class _LinkExtractor(HTMLParser):
    """Collects ``(href, link text)`` pairs. Standard library only.

    A real HTML parser rather than a regular expression, because regexes over
    HTML fail on exactly the malformed markup that government sites produce.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self._href = value
                self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._href is not None:
            self.links.append((self._href, " ".join(self._text).strip()))
            self._href = None
            self._text = []


def extract_document_links(
    html: str,
    base_url: str,
    extensions: tuple[str, ...] = DEFAULT_DOCUMENT_EXTENSIONS,
    same_host_only: bool = True,
) -> list[tuple[str, str]]:
    """Absolute ``(url, title)`` pairs for document links on a listing page.

    ``same_host_only`` defaults to True so a listing page cannot walk the
    collector onto a third-party host whose terms have not been reviewed —
    the access policy is per source, and following an off-site link would
    escape it silently.
    """
    parser = _LinkExtractor()
    parser.feed(html)

    base_host = urlparse(base_url).netloc
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    for href, text in parser.links:
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in ("http", "https"):
            continue
        if same_host_only and parsed.netloc != base_host:
            continue
        if not parsed.path.lower().endswith(extensions):
            continue
        if absolute in seen:
            continue
        seen.add(absolute)
        found.append((absolute, text or parsed.path.rsplit("/", 1)[-1]))

    return found


class HtmlListingSource:
    """A source that discovers documents by reading listing pages it is given.

    The listing URLs are **supplied by the caller**, never guessed. Inventing
    a plausible-looking path is how one ends up requesting endpoints a site
    never published, which is both unreliable and exactly the "undocumented
    endpoint" behaviour ADR 0026 rejected.
    """

    def __init__(
        self,
        name: str,
        listing_urls: tuple[str, ...],
        fetcher: Fetcher,
        extensions: tuple[str, ...] = DEFAULT_DOCUMENT_EXTENSIONS,
        clock: "Clock | None" = None,
    ) -> None:
        self._name = name
        self._listing_urls = listing_urls
        self._fetcher = fetcher
        self._extensions = extensions
        self._clock = clock or utc_now

    @property
    def name(self) -> str:
        return self._name

    def discover(self) -> list[DiscoveredDocument]:
        documents: list[DiscoveredDocument] = []
        for listing_url in self._listing_urls:
            result = self._fetcher.fetch(listing_url)
            html = result.content.decode("utf-8", errors="replace")
            for url, title in extract_document_links(html, listing_url, self._extensions):
                documents.append(
                    DiscoveredDocument(
                        source=self._name,
                        url=url,
                        title=title,
                        discovered_at=self._clock(),
                        # Deliberately not inferred. See below.
                        publication_date=None,
                    )
                )
        return documents


class Clock(Protocol):
    def __call__(self) -> datetime: ...


def utc_now() -> datetime:
    """Timezone-aware UTC. Injectable so tests are deterministic."""
    return datetime.now(timezone.utc)
