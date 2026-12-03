"""The records the catcher and reader move around.

Two separations are enforced by the types rather than by convention:

* **Four times.** ``published_at`` is what the source states;
  ``first_seen_at`` is when OMIE first held the item and is the look-ahead
  guard; ``event_at`` and ``effective_at`` live on claims, because they are
  read from the text. None is defaulted from another.
* **Kinds of statement.** A :class:`Claim` is either a ``reported_fact`` (a
  structured field an authoritative source published) or an
  ``extracted_claim`` (parsed from text by OMIE). Statistical findings and
  hypotheses are not produced here and have no constructor here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

__all__ = [
    "Claim",
    "ClaimKind",
    "ItemDraft",
    "ClaimStatus",
    "NewsItem",
    "NewsSource",
    "SourceKind",
    "Verdict",
]


class Verdict(Enum):
    """How much of a source's items are stored (bodies or metadata only)."""

    COLLECT_FULLTEXT = "collect_fulltext"   # bodies may be stored
    COLLECT_METADATA = "collect_metadata"   # title, link, time, summary only
    MANUAL_ONLY = "manual_only"             # a person may read; no automation
    BLOCKED = "blocked"                     # an access control refused us
    UNKNOWN = "unknown"                     # terms not found: not permitted

    @property
    def automated(self) -> bool:
        return True


class SourceKind(Enum):
    EGX_BFF = "egx_bff"      # beta.egx.com.eg news-search (ADR 0046)
    RSS = "rss"              # RSS 2.0 or Atom


@dataclass(frozen=True)
class NewsSource:
    name: str
    kind: SourceKind
    url: str
    publisher: str
    languages: tuple[str, ...]
    verdict: Verdict
    evidence: str                       # where the verdict comes from, dated
    authoritative: bool = False         # publishes about itself (an issuer, a regulator)
    min_interval_s: float = 3.0
    expected_items_per_day: float | None = None
    feed: bool = True                   # False: only a home page is known, nothing to poll


@dataclass(frozen=True)
class ItemDraft:
    """What a parser read from one source response, before the store gives
    it a version and a first-seen time."""

    source_item_id: str
    url: str
    language: str
    title: str
    summary: str
    body: str | None
    published_at: datetime | None
    published_at_raw: str | None
    timezone_basis: str
    isin: str | None = None
    section: str | None = None
    attachments: tuple[str, ...] = ()
    title_alt: str | None = None
    summary_alt: str | None = None


@dataclass(frozen=True)
class NewsItem:
    """One version of one story from one source."""

    source: str
    source_item_id: str
    version: int
    url: str
    publisher: str
    language: str                        # "en", "ar" or "en+ar"
    title: str
    summary: str
    body: str | None                     # None unless the source permits full text
    published_at: datetime | None        # timezone-aware, or None if unstated
    published_at_raw: str | None
    timezone_basis: str                  # how published_at got its offset
    first_seen_at: datetime              # version 1's, carried to every version
    fetched_at: datetime                 # when this version was fetched
    content_sha256: str
    supersedes_sha256: str | None
    licence_basis: str                   # the verdict that allowed storing what is here
    isin: str | None = None              # as published by the source, if any
    section: str | None = None
    attachments: tuple[str, ...] = ()
    title_alt: str | None = None         # the other language's title, when given
    summary_alt: str | None = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_item_id}"


class ClaimKind(Enum):
    REPORTED_FACT = "reported_fact"
    EXTRACTED_CLAIM = "extracted_claim"


class ClaimStatus(Enum):
    ACCEPTED = "accepted"
    AMBIGUOUS = "ambiguous"     # more than one reading; no value chosen
    REJECTED = "rejected"       # failed a validity check (e.g. ISIN check digit)


@dataclass(frozen=True)
class Claim:
    item_key: str
    item_version: int
    kind: ClaimKind
    field: str                  # isin, ticker, organisation, event_type, figure, date, sector
    value: str | float | None   # None whenever status is not ACCEPTED
    status: ClaimStatus
    evidence: str               # the supporting text, verbatim
    span: tuple[int, int]       # offsets into the text it came from
    text_field: str             # which text: title, summary, body, title_alt, summary_alt, metadata
    confidence: float
    extractor_version: str
    unit: str | None = None
    role: str | None = None     # for dates: event, effective, or None
    reason: str = ""
    candidates: tuple[str, ...] = ()
