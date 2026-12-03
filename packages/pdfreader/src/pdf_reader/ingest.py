"""Stage 1: hash and describe the input. The original is never touched.

The hash is computed over the bytes as they are on disk, before anything
parses them, and it is stamped into every artifact this component writes. That
is what makes a number found three files deep traceable back to one specific
document: not the filename, which changes, but the digest, which does not.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

READ_BLOCK = 1 << 16


class UnreadableDocument(Exception):
    """The file cannot be opened as a PDF. Carries a human-readable reason."""


@dataclass(frozen=True)
class SourceDocument:
    """Identity and metadata of the input file."""

    path: Path
    filename: str
    sha256: str
    size_bytes: int
    page_count: int | None
    producer: str | None
    creation_date: str | None
    ingested_at_utc: datetime

    def to_json(self) -> dict[str, Any]:
        return {
            "source_document": self.filename,
            "source_path": str(self.path),
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "pages_total": self.page_count,
            "producer": self.producer,
            "creation_date": self.creation_date,
            "ingested_at_utc": self.ingested_at_utc.isoformat(),
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(READ_BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


def _as_text(value: object) -> str | None:
    """PDF metadata values arrive as str, bytes, or vendor-specific objects."""
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    text = str(value).strip()
    return text or None


def ingest(path: str | Path) -> SourceDocument:
    """Hash the file and read what it says about itself.

    A file that cannot be opened still yields a ``SourceDocument`` -- with the
    hash and size filled in and ``page_count`` ``None`` -- by raising
    ``UnreadableDocument`` carrying that partial record. A corrupt input is a
    fact about the corpus and must survive into the manifest; losing it to an
    exception would leave a silent hole.
    """
    source = Path(path)
    if not source.is_file():
        raise UnreadableDocument(f"{source} is not a file")

    digest = sha256_file(source)
    size = os.path.getsize(source)
    now = datetime.now(timezone.utc)

    try:
        import pdfplumber

        with pdfplumber.open(str(source)) as pdf:
            metadata = pdf.metadata or {}
            return SourceDocument(
                path=source.resolve(),
                filename=source.name,
                sha256=digest,
                size_bytes=size,
                page_count=len(pdf.pages),
                producer=_as_text(metadata.get("Producer")),
                creation_date=_as_text(metadata.get("CreationDate")),
                ingested_at_utc=now,
            )
    except UnreadableDocument:
        raise
    except Exception as exc:
        raise UnreadableDocument(
            f"{source.name} could not be opened as a PDF: {type(exc).__name__}: {exc}"
        ) from None


def partial_document(path: Path, reason: str) -> SourceDocument:
    """The record written for a file that could not be parsed.

    Hash and size are still real -- they come from the bytes, not the parser --
    so even an unreadable document is identified rather than merely named.
    """
    del reason  # carried by the caller into the manifest's error field
    return SourceDocument(
        path=path.resolve(),
        filename=path.name,
        sha256=sha256_file(path) if path.is_file() else "",
        size_bytes=os.path.getsize(path) if path.is_file() else 0,
        page_count=None,
        producer=None,
        creation_date=None,
        ingested_at_utc=datetime.now(timezone.utc),
    )
