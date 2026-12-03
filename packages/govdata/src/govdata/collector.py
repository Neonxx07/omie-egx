"""Discover, deduplicate, download, record. The part that is identical per source.

Every discovered document leaves exactly one provenance record, and the run
fails if that is ever untrue. That invariant is ``core.ingestion``'s, taken
whole from ADR 0034: a document silently dropped between discovery and the log
is indistinguishable from one that was never offered, and nothing downstream
can detect the difference.

The order of operations is deliberate:

1. **URL already known → skip without fetching.** Deduplication that costs the
   source nothing. Requirement: do not process the same URL twice.
2. **Fetch, then hash the bytes as received**, before anything parses them.
3. **Hash already known → record as duplicate, do not write the bytes again.**
   Regulators re-publish the same file under different paths constantly.
4. **Any failure → a FAILED record with a reason.** Never a substituted value,
   never a silent omission.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from core.ingestion import CompletenessLedger

from govdata.access import AccessPolicy
from govdata.archive import DocumentArchive, original_filename, sha256_hex
from govdata.documents import DiscoveredDocument, DocumentStatus, ProvenanceRecord
from govdata.source import Clock, DocumentSource, Fetcher, utc_now


@dataclass(frozen=True)
class CollectionResult:
    """What one run did. Counts, not files."""

    source: str
    discovered: int
    stored: int
    duplicates: int
    skipped: int
    failed: int

    def summary(self) -> dict[str, object]:
        return {
            "source": self.source,
            "discovered": self.discovered,
            "stored": self.stored,
            "duplicate_content": self.duplicates,
            "skipped_known_url": self.skipped,
            "failed": self.failed,
        }


def collect(
    source: DocumentSource,
    archive: DocumentArchive,
    fetcher: Fetcher,
    policies: dict[str, AccessPolicy] | None = None,
    clock: Clock | None = None,
) -> CollectionResult:
    """Run one collection pass.

    """
    now = clock or utc_now

    discovered = source.discover()

    ledger = CompletenessLedger(source=f"govdata:{source.name}")
    ledger.receive(len(discovered))

    stored = duplicates = skipped = failed = 0

    for document in discovered:
        if archive.knows_url(document.url):
            archive.record(_skipped(document))
            ledger.accept()
            skipped += 1
            continue

        try:
            result = fetcher.fetch(document.url)
            if result.status >= 400:
                raise OSError(f"HTTP {result.status}")
            content = result.content
        except Exception as exc:  # noqa: BLE001 - one bad document must not end the run
            archive.record(_failed(document, now(), f"{type(exc).__name__}: {exc}"))
            ledger.accept()
            failed += 1
            continue

        digest = sha256_hex(content)
        downloaded_at = now()
        original = archive.content_seen_at(digest)

        if original is not None:
            archive.record(_duplicate(document, downloaded_at, digest, content, original))
            ledger.accept()
            duplicates += 1
            continue

        path = archive.store_document(source.name, document.url, content, digest)
        archive.record(_stored(document, downloaded_at, digest, content, result, str(path)))
        ledger.accept()
        stored += 1

    # Every discovered document must have produced exactly one record.
    ledger.verify()

    return CollectionResult(
        source=source.name,
        discovered=len(discovered),
        stored=stored,
        duplicates=duplicates,
        skipped=skipped,
        failed=failed,
    )


def _base(
    document: DiscoveredDocument, status: DocumentStatus, **overrides: object
) -> ProvenanceRecord:
    fields: dict[str, object] = {
        "source": document.source,
        "url": document.url,
        "title": document.title,
        "status": status,
        "discovered_at": document.discovered_at,
        "downloaded_at": None,
        "publication_date": document.publication_date,
        "filename": None,
        "sha256": None,
        "content_length": None,
        "content_type": None,
        "etag": None,
        "last_modified": None,
        "stored_path": None,
        "duplicate_of_url": None,
        "failure_reason": None,
    }
    fields.update(overrides)
    return ProvenanceRecord(**fields)  # type: ignore[arg-type]


def _skipped(document: DiscoveredDocument) -> ProvenanceRecord:
    return _base(document, DocumentStatus.SKIPPED_KNOWN_URL)


def _failed(
    document: DiscoveredDocument, when: datetime, reason: str
) -> ProvenanceRecord:
    return _base(
        document,
        DocumentStatus.FAILED,
        downloaded_at=when,
        filename=original_filename(document.url),
        failure_reason=reason,
    )


def _duplicate(
    document: DiscoveredDocument,
    when: datetime,
    digest: str,
    content: bytes,
    original_url: str,
) -> ProvenanceRecord:
    return _base(
        document,
        DocumentStatus.DUPLICATE_CONTENT,
        downloaded_at=when,
        filename=original_filename(document.url),
        sha256=digest,
        content_length=len(content),
        duplicate_of_url=original_url,
    )


def _stored(
    document: DiscoveredDocument,
    when: datetime,
    digest: str,
    content: bytes,
    result: object,
    path: str,
) -> ProvenanceRecord:
    header = getattr(result, "header", None)
    return _base(
        document,
        DocumentStatus.STORED,
        downloaded_at=when,
        filename=original_filename(document.url),
        sha256=digest,
        content_length=len(content),
        content_type=header("Content-Type") if callable(header) else None,
        etag=header("ETag") if callable(header) else None,
        last_modified=header("Last-Modified") if callable(header) else None,
        stored_path=path,
    )
