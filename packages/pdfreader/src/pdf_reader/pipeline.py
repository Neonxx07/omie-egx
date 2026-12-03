"""The pipeline: ingest, extract, OCR where asked, write, verify.

Ordering is the spec's, and the failure policy is uniform: one bad page is
recorded and the run continues; a bad *document* still writes a manifest. The
run only raises if the page accounting itself is violated, because at that
point the output is not describable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pdf_reader.extract_tables import ExtractedTable, extract_page_tables, write_table_csv
from pdf_reader.extract_text import PageText, extract_page_text, text_from_ocr
from pdf_reader.ingest import SourceDocument, UnreadableDocument, ingest, partial_document
from pdf_reader.manifest import (
    DocumentSummary,
    PageRecord,
    PageStatus,
    page_record,
    utc_now,
    write_json,
)
from pdf_reader.ocr import OcrMode, ocr_page

TEXT_DIR = "text"
TABLE_DIR = "tables"
HASH_FILE = "original.pdf.sha256"
MANIFEST_FILE = "manifest.json"
DOCUMENT_FILE = "document.json"


@dataclass
class _Written:
    """Artifacts this run actually created.

    Listing the output directory instead was a provenance bug: running a
    2-page document into a directory that had held a 57-page one left 55 stale
    files, and the new manifest listed them under the new document's SHA-256.
    An artifact list must describe the run that wrote it.
    """

    text: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, list[str]]:
        return {"text": sorted(self.text), "tables": sorted(self.tables)}


@dataclass(frozen=True)
class ReadResult:
    """What a run produced, and whether it should be trusted."""

    summary: DocumentSummary
    output_dir: Path
    ok: bool

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1


def default_output_dir(pdf_path: Path, base: str | Path = "output") -> Path:
    return Path(base) / pdf_path.stem


def _page_text_filename(page_number: int) -> str:
    return f"page_{page_number:03d}.txt"


def read_pdf(
    pdf_path: str | Path,
    output_dir: str | Path | None = None,
    ocr: OcrMode = "auto",
) -> ReadResult:
    """Run the full pipeline over one PDF.

    The input is opened read-only and never modified. Running twice over the
    same input produces the same artifacts and leaves the source untouched.
    """
    source_path = Path(pdf_path)
    out = Path(output_dir) if output_dir is not None else default_output_dir(source_path)
    out.mkdir(parents=True, exist_ok=True)
    text_dir, table_dir = out / TEXT_DIR, out / TABLE_DIR

    started = utc_now()

    # --- ingest -------------------------------------------------------
    try:
        source: SourceDocument = ingest(source_path)
    except UnreadableDocument as exc:
        # A document that cannot be opened still gets a manifest. The corpus
        # needs to know this file exists and failed, or the gap is invisible.
        broken = partial_document(source_path, str(exc))
        summary = DocumentSummary(
            source=broken, pages=[], processed_at_utc=started, ocr_mode=ocr,
            fatal_error=str(exc),
        )
        _write_hash(out, broken.sha256)
        write_json(out / MANIFEST_FILE, summary.to_manifest_json(out, _Written().as_json()))
        write_json(out / DOCUMENT_FILE, summary.to_document_json())
        return ReadResult(summary=summary, output_dir=out, ok=False)

    _write_hash(out, source.sha256)

    # --- per page -----------------------------------------------------
    import pdfplumber

    records = []
    written = _Written()
    with pdfplumber.open(str(source_path)) as pdf:
        for index, page in enumerate(pdf.pages, start=1):
            records.append(_process_page(page, index, ocr, text_dir, table_dir, written))

    summary = DocumentSummary(
        source=source, pages=records, processed_at_utc=started, ocr_mode=ocr
    )
    summary.verify_page_accounting()

    write_json(out / MANIFEST_FILE, summary.to_manifest_json(out, written.as_json()))
    write_json(out / DOCUMENT_FILE, summary.to_document_json())

    errors = summary.counts()[PageStatus.ERROR.value]
    return ReadResult(summary=summary, output_dir=out, ok=errors == 0)


def _process_page(
    page: Any,
    number: int,
    ocr: OcrMode,
    text_dir: Path,
    table_dir: Path,
    written: _Written,
) -> PageRecord:
    """One page. Never raises: a failure becomes an ERROR record."""
    try:
        text: PageText = extract_page_text(page, number)
        tables: list[ExtractedTable] = extract_page_tables(page, number)
    except Exception as exc:  # noqa: BLE001 - one page must not end the run
        blank = text_from_ocr(number, "", 0)
        return page_record(
            blank, [], PageStatus.ERROR, False,
            f"{type(exc).__name__}: {exc}", None,
        )

    ocr_used = False
    status = PageStatus.OK
    error: str | None = None
    confidence: dict[str, Any] | None = None

    if not text.has_text_layer:
        if ocr == "off":
            status = PageStatus.OCR_NEEDED
            error = "no text layer; OCR disabled (--ocr off)"
        else:
            outcome = ocr_page(page)
            ocr_used = outcome.used
            if outcome.used:
                confidence = outcome.confidence_summary()
            if outcome.succeeded and outcome.text is not None:
                text = text_from_ocr(number, outcome.text, text.image_count)
                status = PageStatus.OK
            else:
                status = PageStatus.MISSING
                error = outcome.reason

    text_file: str | None = None
    if text.raw_text:
        text_dir.mkdir(parents=True, exist_ok=True)
        name = _page_text_filename(number)
        (text_dir / name).write_text(text.raw_text, encoding="utf-8")
        text_file = f"{TEXT_DIR}/{name}"
        written.text.append(text_file)

    for table in tables:
        write_table_csv(table, table_dir)
        written.tables.append(f"{TABLE_DIR}/{table.csv_filename}")

    return page_record(text, tables, status, ocr_used, error, text_file, confidence)


def _write_hash(out: Path, digest: str) -> None:
    (out / HASH_FILE).write_text(digest + "\n", encoding="utf-8")
