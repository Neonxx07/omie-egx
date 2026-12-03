"""The primary-document store: every financial-statement file OMIE holds, once.

A document is the source of truth for every figure read from it
(``docs/research/financial-data/extraction_architecture.md``, stage 0). So:

* the file is copied, never moved or edited, to
  ``raw/documents/<issuer>/<sha256>.<ext>``, the hash being its identity;
* ``raw/documents/registry.jsonl`` holds one line per file: where it came
  from, when it was retrieved, when it was published (if known), size, and
  two facts measured from the bytes: **complete** (a PDF ends with its
  ``%%EOF`` marker; Internet Archive copies cut at exactly 1 MiB do not) and
  **text layer** (fonts and text-show operators present, or images only);
* registering the same bytes again is a no-op that says so.

Private: documents and registry live in the gitignored warehouse (ADR 0046
and issuer copyright). Nothing here reads a figure; that is ``filings``.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from warehouse.layout import Warehouse

__all__ = ["DocumentRecord", "documents_root", "load_registry", "measure_pdf", "register_document"]

ONE_MIB = 1_048_576
_TEXT_OPERATORS = re.compile(rb"\bT[Jj]\b|/Font\b")
_IMAGE = re.compile(rb"/Subtype\s*/Image\b")
_PRODUCER = re.compile(rb"/Producer\s*\(([^)]{0,120})\)")


@dataclass(frozen=True)
class DocumentRecord:
    sha256: str
    issuer: str                    # ticker or ISIN as known at registration
    path: str                      # relative to the warehouse root
    original_name: str
    size: int
    complete: bool                 # ends with %%EOF (PDF) -- a truncated copy is kept but flagged
    text_layer: str                # "text" | "images_only" | "mixed" | "unknown"
    producer: str | None
    source: str                    # URL, or how it was obtained when no URL was recorded
    retrieved_at: str
    published_at: str | None       # first public time, when known
    period: str | None             # e.g. "FY2024", "Q3 2025", as the source names it
    scope: str | None              # consolidated | standalone | None
    language: str | None           # en | ar | en+ar | None
    registered_at: str


def documents_root(warehouse: Warehouse) -> Path:
    return warehouse.raw / "documents"


def measure_pdf(data: bytes) -> tuple[bool, str, str | None]:
    """(complete, text_layer, producer) from a PDF's bytes, without parsing it.

    A byte-level reading is deliberate: it works on truncated files that no
    parser will open, and it never depends on an OCR or layout library.
    Compressed content streams can hide text operators, so ``unknown`` is a
    real answer here, not a failure.
    """
    complete = b"%%EOF" in data[-2048:]
    has_text = bool(_TEXT_OPERATORS.search(data))
    has_images = bool(_IMAGE.search(data))
    layer = ("mixed" if has_text and has_images else "text" if has_text
             else "images_only" if has_images else "unknown")
    found = _PRODUCER.search(data)
    producer = found.group(1).decode("latin-1", "replace").strip() if found else None
    return complete, layer, producer


def load_registry(warehouse: Warehouse) -> list[DocumentRecord]:
    path = documents_root(warehouse) / "registry.jsonl"
    if not path.exists():
        return []
    return [DocumentRecord(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line]


def register_document(warehouse: Warehouse, file: Path, *, issuer: str, source: str, retrieved_at: str,
                      published_at: str | None = None, period: str | None = None, scope: str | None = None,
                      language: str | None = None) -> tuple[DocumentRecord, bool]:
    """Copy ``file`` into the store and record it. Returns (record, newly_added)."""
    data = file.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    for existing in load_registry(warehouse):
        if existing.sha256 == digest:
            return existing, False
    suffix = file.suffix.lower() or ".bin"
    target = documents_root(warehouse) / issuer / f"{digest}{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copy2(file, target)
    complete, layer, producer = measure_pdf(data) if suffix == ".pdf" else (True, "unknown", None)
    record = DocumentRecord(
        sha256=digest, issuer=issuer, path=str(target.relative_to(warehouse.root)), original_name=file.name,
        size=len(data), complete=complete, text_layer=layer, producer=producer, source=source,
        retrieved_at=retrieved_at, published_at=published_at, period=period, scope=scope, language=language,
        registered_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    registry = documents_root(warehouse) / "registry.jsonl"
    with registry.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
    return record, True
