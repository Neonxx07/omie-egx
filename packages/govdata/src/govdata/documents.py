"""The types a document collector moves around.

Two dates, kept apart on purpose. ``publication_date`` is what the document
says about itself; ``discovered_at`` and ``downloaded_at`` are when *we* came
to know of it. That is the same ``effective_date`` / ``knowledge_date``
distinction the bitemporal store enforces for prices (ADR 0006), applied to
files — and it matters for the same reason: a regulator publishing a document
dated last Tuesday does not mean we could have acted on it last Tuesday.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum


class DocumentStatus(Enum):
    """What happened to one discovered document."""

    STORED = "stored"
    """Downloaded, hashed, and written. The bytes are new to this archive."""

    DUPLICATE_CONTENT = "duplicate_content"
    """Downloaded, and its SHA-256 matches something already stored under a
    different URL. The bytes are not written a second time; the record points
    at the original.

    Common and benign — regulators re-publish the same PDF under dated paths,
    mirror it across sections, and move it between site rebuilds. Recorded as
    its own status rather than as ``STORED`` so an archive of 500 files does
    not silently mean 500 distinct documents."""

    SKIPPED_KNOWN_URL = "skipped_known_url"
    """Seen before at this exact URL, so it was never fetched. The cheapest
    kind of deduplication: it costs the source nothing."""

    FAILED = "failed"
    """Could not be fetched or stored. **Recorded, never omitted.** A missing
    file and a file that was never offered are indistinguishable downstream
    unless the failure is written down (ADR 0034)."""


@dataclass(frozen=True)
class DiscoveredDocument:
    """A document a source says exists, before anything is fetched."""

    source: str
    url: str
    title: str
    discovered_at: datetime
    publication_date: date | None = None
    """The document's own stated date, when the listing supplies one.

    ``None`` is an honest answer and is preserved as such. Defaulting it to
    the discovery date would fabricate a publication date that happens to look
    plausible, which is worse than admitting the field is unknown."""


@dataclass(frozen=True)
class ProvenanceRecord:
    """Everything needed to cite one document, or to explain its absence.

    Written one-per-line to the provenance log. A document without a complete
    record is unusable as evidence, so every field a caller could need is
    required rather than optional.
    """

    source: str
    url: str
    title: str
    status: DocumentStatus
    discovered_at: datetime
    downloaded_at: datetime | None
    publication_date: date | None
    filename: str | None
    sha256: str | None
    content_length: int | None
    content_type: str | None
    etag: str | None
    last_modified: str | None
    stored_path: str | None
    duplicate_of_url: str | None
    failure_reason: str | None

    def to_json(self) -> dict[str, object]:
        return {
            "source": self.source,
            "url": self.url,
            "title": self.title,
            "status": self.status.value,
            "discovered_at": self.discovered_at.isoformat(),
            "downloaded_at": self.downloaded_at.isoformat() if self.downloaded_at else None,
            "publication_date": (
                self.publication_date.isoformat() if self.publication_date else None
            ),
            "filename": self.filename,
            "sha256": self.sha256,
            "content_length": self.content_length,
            "content_type": self.content_type,
            "etag": self.etag,
            "last_modified": self.last_modified,
            "stored_path": self.stored_path,
            "duplicate_of_url": self.duplicate_of_url,
            "failure_reason": self.failure_reason,
        }
