"""Stages 5-6: the record of what happened, and the machine-readable summary.

Page number sits *inside* every page record and every table record, never in a
parallel list that a consumer has to zip against content. That is the one
structural requirement that makes a number found later traceable: if the page
travels with the content, no reordering, filtering or partial read can
separate them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from pdf_reader.extract_tables import ExtractedTable
from pdf_reader.extract_text import PageText
from pdf_reader.ingest import SourceDocument


class PageStatus(Enum):
    OK = "OK"
    """Text was obtained -- from the page's own text layer, or from OCR."""

    OCR_NEEDED = "OCR_NEEDED"
    """No text layer, and OCR was not attempted. The page is readable in
    principle; nobody has read it. Distinct from MISSING because the fix is to
    re-run with ``--ocr on``, not to find a better copy of the document."""

    MISSING = "MISSING"
    """No text could be obtained and the reason is recorded. Includes OCR
    being unavailable and OCR returning nothing."""

    ERROR = "ERROR"
    """The page raised. The run continues; the page is marked."""


@dataclass(frozen=True)
class PageRecord:
    """One page. Everything a consumer needs, with the page number attached."""

    page: int
    has_text_layer: bool
    languages_detected: list[str]
    char_count: int
    tables_found: int
    ocr_used: bool
    status: PageStatus
    error: str | None = None
    looks_scanned: bool = False
    has_presentation_forms: bool = False
    image_count: int = 0
    text_file: str | None = None
    tables: list[dict[str, Any]] = field(default_factory=list)

    ocr_confidence: dict[str, Any] | None = None
    """Per-word confidence summary when OCR ran, else ``None``.

    Without it a page read at 40% and a page read at 99% are the same object:
    a string. The reader is the last stage that still knows the difference."""

    def to_json(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "has_text_layer": self.has_text_layer,
            "languages_detected": self.languages_detected,
            "char_count": self.char_count,
            "tables_found": self.tables_found,
            "ocr_used": self.ocr_used,
            "status": self.status.value,
            "error": self.error,
            "looks_scanned": self.looks_scanned,
            "has_presentation_forms": self.has_presentation_forms,
            "image_count": self.image_count,
            "text_file": self.text_file,
            "tables": self.tables,
            "ocr_confidence": self.ocr_confidence,
        }


def page_record(
    text: PageText,
    tables: list[ExtractedTable],
    status: PageStatus,
    ocr_used: bool,
    error: str | None,
    text_file: str | None,
    ocr_confidence: dict[str, Any] | None = None,
) -> PageRecord:
    return PageRecord(
        page=text.page_number,
        has_text_layer=text.has_text_layer,
        languages_detected=text.script.languages,
        char_count=text.char_count,
        tables_found=len(tables),
        ocr_used=ocr_used,
        status=status,
        error=error,
        looks_scanned=text.looks_scanned,
        has_presentation_forms=text.script.has_presentation_forms,
        image_count=text.image_count,
        text_file=text_file,
        tables=[t.to_json() for t in tables],
        ocr_confidence=ocr_confidence,
    )


def tool_versions() -> dict[str, str]:
    """Recorded per run: extraction output depends on the extractor's version,
    so a result that cannot name its tools cannot be reproduced."""
    from importlib.metadata import PackageNotFoundError, version

    versions: dict[str, str] = {}
    for package in ("pdfplumber", "pypdfium2", "pillow", "pytesseract"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = "not installed"

    from pdf_reader.ocr import probe

    available, engine, _ = probe()
    versions["tesseract"] = engine or ("unavailable" if not available else "unknown")
    return versions


@dataclass
class DocumentSummary:
    """The whole run. Serialised to both document.json and manifest.json."""

    source: SourceDocument
    pages: list[PageRecord]
    processed_at_utc: datetime
    ocr_mode: str
    fatal_error: str | None = None

    @property
    def tables_total(self) -> int:
        return sum(p.tables_found for p in self.pages)

    @property
    def suspect_ocr_pages(self) -> list[int]:
        """Pages whose OCR confidence is low enough to warrant a look."""
        return [
            p.page
            for p in self.pages
            if p.ocr_confidence and p.ocr_confidence.get("suspect")
        ]

    def counts(self) -> dict[str, int]:
        counts = {status.value: 0 for status in PageStatus}
        for page in self.pages:
            counts[page.status.value] += 1
        return counts

    def verify_page_accounting(self) -> None:
        """Every page the document claims must appear exactly once.

        The same invariant the ingestion layer applies to rows: a page that is
        silently absent is indistinguishable from a page that does not exist,
        and no consumer of this output could tell the difference.
        """
        expected = self.source.page_count
        if expected is None:
            return
        seen = [p.page for p in self.pages]
        if len(seen) != expected or sorted(seen) != list(range(1, expected + 1)):
            raise ValueError(
                f"page accounting violated: the document reports {expected} pages, "
                f"but {len(seen)} records were produced covering {sorted(set(seen))[:8]}... "
                "Every page must be recorded, including ones that failed."
            )

    def to_document_json(self) -> dict[str, Any]:
        return {
            "source_document": self.source.filename,
            "sha256": self.source.sha256,
            "processed_at_utc": self.processed_at_utc.isoformat(),
            "tool_versions": tool_versions(),
            "pages_total": self.source.page_count or 0,
            "pages": [p.to_json() for p in self.pages],
            "tables_total": self.tables_total,
            "facts_hint": [],
        }

    def to_manifest_json(self, output_dir: Path, artifacts: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "component": "pdf_reader",
            "schema_version": 1,
            "source": self.source.to_json(),
            "processed_at_utc": self.processed_at_utc.isoformat(),
            "output_dir": str(output_dir),
            "ocr_mode": self.ocr_mode,
            "tool_versions": tool_versions(),
            "page_status_counts": self.counts(),
            "suspect_ocr_pages": self.suspect_ocr_pages,
            "tables_total": self.tables_total,
            "artifacts": artifacts,
            "fatal_error": self.fatal_error,
            "pages": [p.to_json() for p in self.pages],
            "policy": (
                "no AI or network was involved; every fact traces to "
                "{source_document, sha256, page}; unreadable content is recorded as "
                "MISSING with a reason and never guessed at"
            ),
        }


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
