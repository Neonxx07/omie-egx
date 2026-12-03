"""The primary-document store keeps every file once, and says what it is.

The PDFs here are tiny synthetic byte strings, not company documents.
"""

from __future__ import annotations

from pathlib import Path

from warehouse.documents import ONE_MIB, load_registry, measure_pdf, register_document
from warehouse.layout import Warehouse

TEXT_PDF = b"%PDF-1.7\n1 0 obj << /Type /Font >> endobj\nBT (Total assets) Tj ET\n/Producer (Microsoft Excel)\n%%EOF\n"
SCAN_PDF = b"%PDF-1.4\n1 0 obj << /Subtype /Image /Width 2480 >> endobj\n/Producer (Xerox)\n%%EOF\n"


def test_measure_tells_text_from_scans_and_reads_the_producer() -> None:
    assert measure_pdf(TEXT_PDF) == (True, "text", "Microsoft Excel")
    assert measure_pdf(SCAN_PDF) == (True, "images_only", "Xerox")


def test_a_copy_cut_at_one_mib_is_flagged_incomplete() -> None:
    truncated = (TEXT_PDF[:-7] + b"x" * ONE_MIB)[:ONE_MIB]
    complete, _, _ = measure_pdf(truncated)
    assert not complete


def test_registering_the_same_bytes_twice_keeps_one_copy(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path / "wh")
    w.ensure()
    src = tmp_path / "cib_fy21.pdf"
    src.write_bytes(TEXT_PDF)
    first, added = register_document(w, src, issuer="COMI", source="https://example.invalid/fy21.pdf",
                                     retrieved_at="2026-10-30", period="FY2021", scope="consolidated")
    again, added_again = register_document(w, src, issuer="COMI", source="elsewhere", retrieved_at="2026-11-01")
    assert added and not added_again and again == first
    assert len(load_registry(w)) == 1
    stored = w.root / first.path
    assert stored.read_bytes() == TEXT_PDF and stored.name == f"{first.sha256}.pdf"
    assert src.exists(), "the original is copied, never moved"
