"""pdf_reader: extraction, provenance, failure recording.

Every fixture is generated inside the test from raw PDF bytes (see
``_pdf_fixtures``), so the suite needs no sample documents, no network, and no
LGPL PDF-authoring dependency.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import pdf_reader.ocr as ocr_module
from pdf_reader.__main__ import main, summarise
from pdf_reader.extract_tables import table_filename
from pdf_reader.ingest import UnreadableDocument, ingest, sha256_file
from pdf_reader.languages import (
    has_presentation_forms,
    normalize_rtl,
    profile_script,
)
from pdf_reader.manifest import PageStatus
from pdf_reader.ocr import OcrOutcome
from pdf_reader.pipeline import read_pdf

from _pdf_fixtures import corrupt, scanned_page, single_table, two_page_english


# ---- ingest and provenance ---------------------------------------------


def test_two_page_english_pdf_is_read_with_full_provenance(tmp_path: Path) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")

    result = read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")
    document = json.loads((tmp_path / "out" / "document.json").read_text())

    assert result.ok is True
    assert document["pages_total"] == 2
    assert document["source_document"] == "report.pdf"
    assert document["sha256"] == sha256_file(pdf)
    assert len(document["pages"]) == 2
    assert [p["page"] for p in document["pages"]] == [1, 2]
    assert all(p["status"] == "OK" for p in document["pages"])
    assert all(p["has_text_layer"] for p in document["pages"])


def test_the_page_number_travels_with_the_content_not_beside_it(tmp_path: Path) -> None:
    """The structural requirement: no consumer should have to zip two lists to
    learn which page a value came from."""
    pdf = two_page_english(tmp_path / "report.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    document = json.loads((tmp_path / "out" / "document.json").read_text())

    for page in document["pages"]:
        assert "page" in page
        for table in page["tables"]:
            assert table["page"] == page["page"], "each table restates its own page"


def test_the_hash_file_holds_the_hash_and_the_original_is_untouched(tmp_path: Path) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")
    before = pdf.read_bytes()

    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    assert (tmp_path / "out" / "original.pdf.sha256").read_text().strip() == sha256_file(pdf)
    assert pdf.read_bytes() == before, "the input must never be modified"


def test_page_text_is_written_one_file_per_page(tmp_path: Path) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    assert (tmp_path / "out" / "text" / "page_001.txt").exists()
    assert (tmp_path / "out" / "text" / "page_002.txt").exists()
    assert "EGX Daily Report" in (tmp_path / "out" / "text" / "page_001.txt").read_text()


def test_manifest_records_tool_versions_and_status_counts(tmp_path: Path) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())

    assert manifest["tool_versions"]["pdfplumber"] != "not installed"
    assert manifest["page_status_counts"]["OK"] == 2
    assert manifest["source"]["sha256"] == sha256_file(pdf)
    assert manifest["ocr_mode"] == "off"
    assert manifest["artifacts"]["text"] == ["text/page_001.txt", "text/page_002.txt"]


# ---- tables -------------------------------------------------------------


def test_a_ruled_table_is_extracted_with_its_shape_and_position(tmp_path: Path) -> None:
    pdf = single_table(tmp_path / "table.pdf")

    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")
    document = json.loads((tmp_path / "out" / "document.json").read_text())
    page = document["pages"][0]

    assert document["tables_total"] == 1
    assert page["tables_found"] == 1
    table = page["tables"][0]
    assert (table["rows"], table["columns"]) == (4, 3)
    assert table["page"] == 1
    assert table["top"] is not None, "vertical position is recorded"


def test_the_table_csv_matches_the_declared_shape_and_content(tmp_path: Path) -> None:
    pdf = single_table(tmp_path / "table.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    csv_path = tmp_path / "out" / "tables" / table_filename(1, 1)
    rows = list(csv.reader(csv_path.open(encoding="utf-8")))

    assert len(rows) == 4
    assert all(len(r) == 3 for r in rows), "ragged rows are padded, never truncated"
    assert rows[0] == ["Ticker", "Close", "Volume"]
    assert rows[1] == ["COMI", "100.25", "1000000"]


def test_cells_are_not_coerced_to_numbers(tmp_path: Path) -> None:
    """Reading "100.25" as a float is an interpretation. It belongs to a
    component that knows what the column means, and doing it here destroys
    the evidence of what the document said."""
    pdf = single_table(tmp_path / "table.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    rows = list(csv.reader((tmp_path / "out" / "tables" / table_filename(1, 1)).open()))

    assert rows[1][1] == "100.25"
    assert isinstance(rows[1][1], str)


def test_the_table_filename_carries_the_page_number() -> None:
    assert table_filename(5, 1) == "table_p005_001.csv"
    assert table_filename(12, 3) == "table_p012_003.csv"


# ---- pages with no text layer ------------------------------------------


def test_a_page_with_no_text_layer_is_ocr_needed_when_ocr_is_off(tmp_path: Path) -> None:
    pdf = scanned_page(tmp_path / "scan.pdf")

    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")
    pages = json.loads((tmp_path / "out" / "document.json").read_text())["pages"]

    assert pages[0]["status"] == "OK"
    assert pages[1]["status"] == PageStatus.OCR_NEEDED.value
    assert pages[1]["has_text_layer"] is False
    assert pages[1]["ocr_used"] is False
    assert "OCR disabled" in pages[1]["error"]


def test_absent_tesseract_is_recorded_as_missing_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The graceful-degradation requirement. An empty string here would look
    exactly like a page that said nothing."""
    monkeypatch.setattr(
        ocr_module,
        "probe",
        lambda: (False, None, "the tesseract binary is not available"),
    )
    pdf = scanned_page(tmp_path / "scan.pdf")

    result = read_pdf(pdf, output_dir=tmp_path / "out", ocr="on")
    pages = json.loads((tmp_path / "out" / "document.json").read_text())["pages"]

    assert result.ok is True, "an un-OCRable page is a recorded gap, not a run failure"
    assert pages[1]["status"] == PageStatus.MISSING.value
    assert "tesseract" in pages[1]["error"]
    assert pages[1]["char_count"] == 0


def test_successful_ocr_is_marked_as_ocr_and_not_as_a_text_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Characters a machine guessed from pixels have a different provenance
    from characters the document contained. The record keeps them apart."""
    monkeypatch.setattr(
        ocr_module,
        "ocr_page",
        lambda page, dpi=300: OcrOutcome(
            text="البورصة المصرية\nEGX", used=True, reason=None, engine_version="5.0.0"
        ),
    )
    import pdf_reader.pipeline as pipeline_module

    monkeypatch.setattr(pipeline_module, "ocr_page", ocr_module.ocr_page)

    pdf = scanned_page(tmp_path / "scan.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="on")
    pages = json.loads((tmp_path / "out" / "document.json").read_text())["pages"]

    assert pages[1]["status"] == "OK"
    assert pages[1]["ocr_used"] is True
    assert pages[1]["has_text_layer"] is False, "OCR does not create a text layer"
    assert "ar" in pages[1]["languages_detected"]


def test_ocr_probe_names_which_piece_is_missing() -> None:
    """"OCR unavailable" without saying whether it is a pip install or a
    system package wastes the operator's afternoon."""
    available, _version, reason = ocr_module.probe()

    if not available:
        assert reason is not None
        assert "pytesseract" in reason or "tesseract" in reason


# ---- corrupt input ------------------------------------------------------


def test_a_corrupt_pdf_writes_a_manifest_and_exits_non_zero(tmp_path: Path) -> None:
    """A file that failed is a fact about the corpus. Losing it to an
    exception would leave a hole nothing records."""
    pdf = corrupt(tmp_path / "broken.pdf")

    result = read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    assert result.ok is False
    assert result.exit_code == 1
    manifest_path = tmp_path / "out" / "manifest.json"
    assert manifest_path.exists(), "the manifest is written even for an unreadable file"

    manifest = json.loads(manifest_path.read_text())
    assert manifest["fatal_error"] is not None
    assert "broken.pdf" in manifest["fatal_error"]
    assert manifest["source"]["sha256"] == sha256_file(pdf), (
        "the hash comes from the bytes, so even an unparseable file is identified"
    )
    assert manifest["pages"] == []


def test_ingest_raises_a_typed_error_for_a_corrupt_file(tmp_path: Path) -> None:
    with pytest.raises(UnreadableDocument, match="could not be opened as a PDF"):
        ingest(corrupt(tmp_path / "broken.pdf"))


def test_a_missing_file_is_rejected_before_anything_is_written(tmp_path: Path) -> None:
    assert main([str(tmp_path / "nope.pdf")]) == 2


# ---- idempotency --------------------------------------------------------


def test_running_twice_leaves_the_input_untouched_and_the_output_equal(
    tmp_path: Path,
) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")
    original_bytes = pdf.read_bytes()
    original_hash = sha256_file(pdf)

    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")
    first_text = (tmp_path / "out" / "text" / "page_001.txt").read_text()
    first_pages = json.loads((tmp_path / "out" / "document.json").read_text())["pages"]

    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")
    second_text = (tmp_path / "out" / "text" / "page_001.txt").read_text()
    second_pages = json.loads((tmp_path / "out" / "document.json").read_text())["pages"]

    assert pdf.read_bytes() == original_bytes
    assert sha256_file(pdf) == original_hash
    assert first_text == second_text
    assert first_pages == second_pages, "only the timestamp may differ between runs"


# ---- page accounting ----------------------------------------------------


def test_every_page_is_recorded_exactly_once(tmp_path: Path) -> None:
    """The same invariant the ingestion layer applies to rows: a silently
    absent page is indistinguishable from one that does not exist."""
    pdf = two_page_english(tmp_path / "report.pdf")
    result = read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    result.summary.verify_page_accounting()
    assert [p.page for p in result.summary.pages] == [1, 2]


def test_dropping_a_page_record_is_caught(tmp_path: Path) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")
    result = read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    result.summary.pages.pop()

    with pytest.raises(ValueError, match="page accounting violated"):
        result.summary.verify_page_accounting()


# ---- language handling --------------------------------------------------


def test_arabic_and_latin_are_both_detected_on_a_bilingual_line() -> None:
    profile = profile_script("البورصة المصرية EGX Daily Report")

    assert profile.languages == ["en", "ar"] or profile.languages == ["ar", "en"]
    assert set(profile.languages) == {"ar", "en"}


def test_a_stray_character_does_not_make_a_page_bilingual() -> None:
    """One glyph is not a language."""
    profile = profile_script("A page of ordinary English text with one ا in it")

    assert profile.languages == ["en"]


def test_a_latin_ticker_survives_a_page_of_arabic_prose() -> None:
    """Why the floor is absolute rather than proportional: a 2% rule would
    drop exactly the ticker codes a reader of Egyptian filings needs."""
    profile = profile_script("البورصة " * 40 + "COMI")

    assert set(profile.languages) == {"ar", "en"}
    assert profile.languages[0] == "ar", "most frequent script first"


def test_presentation_forms_are_folded_to_canonical_letters() -> None:
    """PDF extraction emits glyph-level presentation forms constantly. Left
    alone, the same word compares unequal to itself typed normally."""
    presentation = "ﺱﺎ"  # U+FEB1 SEEN ISOLATED + U+FE8E ALEF FINAL

    assert has_presentation_forms(presentation) is True
    normalized = normalize_rtl(presentation)
    assert has_presentation_forms(normalized) is False
    assert normalized == "سا", "seen + alef, as they would be typed"


def test_character_order_is_not_reversed() -> None:
    """Reversing visually-ordered Arabic is a guess that reads plausibly and
    is wrong on any line mixing scripts or digits."""
    text = "EGX 2026"

    assert normalize_rtl(text) == text


def test_empty_text_detects_no_languages() -> None:
    assert profile_script("").languages == []


# ---- the CLI summary ----------------------------------------------------


def test_the_summary_line_reports_each_count(tmp_path: Path) -> None:
    pdf = single_table(tmp_path / "table.pdf")
    result = read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    line = summarise(result)

    assert "1 pages" in line
    assert "1 tables" in line
    assert "0 errors" in line


def test_the_cli_runs_end_to_end_and_returns_zero(tmp_path: Path) -> None:
    pdf = two_page_english(tmp_path / "report.pdf")

    code = main([str(pdf), "--out", str(tmp_path / "out"), "--ocr", "off"])

    assert code == 0
    assert (tmp_path / "out" / "document.json").exists()


def test_the_cli_returns_non_zero_on_a_corrupt_file(tmp_path: Path) -> None:
    pdf = corrupt(tmp_path / "broken.pdf")

    code = main([str(pdf), "--out", str(tmp_path / "out"), "--ocr", "off"])

    assert code == 1
    assert (tmp_path / "out" / "manifest.json").exists()


# ---- regressions found in the 2026-08-25 review -------------------------


def test_the_manifest_lists_only_files_this_run_wrote(tmp_path: Path) -> None:
    """Found by review. Listing the output directory attributed a previous,
    longer document's pages to the new document's SHA-256 -- provenance
    corruption in the component whose whole job is provenance."""
    from _pdf_fixtures import build_pdf, text_content

    out = tmp_path / "out"
    five = build_pdf(tmp_path / "five.pdf", [text_content([f"Page {i}"]) for i in range(1, 6)])
    read_pdf(five, output_dir=out, ocr="off")

    two = two_page_english(tmp_path / "two.pdf")
    read_pdf(two, output_dir=out, ocr="off")

    manifest = json.loads((out / "manifest.json").read_text())

    assert manifest["source"]["pages_total"] == 2
    assert manifest["artifacts"]["text"] == ["text/page_001.txt", "text/page_002.txt"], (
        "artifacts describe the run that wrote them, not whatever is on disk"
    )
    assert manifest["source"]["sha256"] == sha256_file(two)


# ---- OCR confidence (2026-08-26 survey recommendation) ------------------


def test_confidences_ignore_tesseracts_minus_one_layout_boxes() -> None:
    """Tesseract emits -1 for layout boxes carrying no recognised text.
    Averaging those in would drag a page's score down by an amount that
    depends on its layout rather than on how well it was read."""
    from pdf_reader.ocr import summarise_confidences

    mean, lowest, words, low = summarise_confidences([-1, 96.0, 94.0, -1, 50.0])

    assert words == 3, "the two -1 boxes are not words"
    assert mean == pytest.approx(80.0)
    assert lowest == 50.0
    assert low == 1


def test_no_confidences_reported_is_none_not_zero() -> None:
    """"The engine reported nothing" and "the engine was unsure" are
    different facts."""
    from pdf_reader.ocr import summarise_confidences

    assert summarise_confidences([]) == (None, None, 0, 0)
    assert summarise_confidences([-1, -1]) == (None, None, 0, 0)


def test_a_low_mean_confidence_is_flagged_as_suspect() -> None:
    from pdf_reader.ocr import SUSPECT_MEAN_CONFIDENCE, OcrOutcome

    good = OcrOutcome(text="x", used=True, reason=None, mean_confidence=95.0)
    bad = OcrOutcome(text="x", used=True, reason=None, mean_confidence=40.0)
    silent = OcrOutcome(text="x", used=True, reason=None, mean_confidence=None)

    assert good.is_suspect is False
    assert bad.is_suspect is True
    assert silent.is_suspect is False, "unknown confidence is not low confidence"
    assert SUSPECT_MEAN_CONFIDENCE == 70.0


def test_text_is_reassembled_line_by_line_from_the_engines_own_grouping() -> None:
    """Line breaks come from tesseract's block/paragraph/line numbering, not
    from this module guessing at positions."""
    from pdf_reader.ocr import reassemble

    data = {
        "text": ["Trading", "Date", "", "24/08/2026"],
        "block_num": [1, 1, 1, 1],
        "par_num": [1, 1, 1, 1],
        "line_num": [1, 1, 2, 2],
    }

    assert reassemble(data) == "Trading Date\n24/08/2026"


def test_ocr_confidence_reaches_the_page_record_and_the_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole point: a page read at 40% must not look like one read at
    99% by the time it reaches a consumer."""
    import pdf_reader.pipeline as pipeline_module

    def weak_ocr(page: object, dpi: int = 300) -> OcrOutcome:
        return OcrOutcome(
            text="mostly guesswork", used=True, reason=None, engine_version="5.0.0",
            mean_confidence=41.5, min_confidence=12.0, word_count=20,
            low_confidence_words=15,
        )

    monkeypatch.setattr(pipeline_module, "ocr_page", weak_ocr)
    pdf = scanned_page(tmp_path / "scan.pdf")

    read_pdf(pdf, output_dir=tmp_path / "out", ocr="on")
    document = json.loads((tmp_path / "out" / "document.json").read_text())
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())

    scanned = document["pages"][1]
    assert scanned["status"] == "OK"
    assert scanned["ocr_confidence"]["mean_confidence"] == 41.5
    assert scanned["ocr_confidence"]["low_confidence_words"] == 15
    assert scanned["ocr_confidence"]["suspect"] is True
    assert manifest["suspect_ocr_pages"] == [2]


def test_a_page_with_a_text_layer_carries_no_confidence_block(tmp_path: Path) -> None:
    """Characters the document actually contained have no confidence to
    report, and a number there would imply a measurement nobody made."""
    pdf = two_page_english(tmp_path / "report.pdf")
    read_pdf(pdf, output_dir=tmp_path / "out", ocr="off")

    document = json.loads((tmp_path / "out" / "document.json").read_text())

    assert all(p["ocr_confidence"] is None for p in document["pages"])
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["suspect_ocr_pages"] == []
