"""Statement tables → facts, validation and benchmark.

SYNTHETIC — every statement, figure and company here is invented. The
digital-path test builds a real PDF with the reader's own fixture builder and
runs the real ``pdf_reader`` pipeline over it.
"""

from __future__ import annotations

import importlib.util
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from filings.statements import (
    ExpectedFigure, ReaderDocument, TableInput, benchmark, extract_statement_facts,
    load_reader_output, to_extracted_facts, validate,
)

_spec = importlib.util.spec_from_file_location(
    "_pdf_fixtures", Path(__file__).parents[2] / "pdfreader" / "tests" / "_pdf_fixtures.py")
assert _spec and _spec.loader
_pdf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pdf)

UTC = timezone.utc


def doc(tables: list[list[list[str]]], text: str, method: str = "text_layer",
        conf: float = 1.0) -> ReaderDocument:
    return ReaderDocument("sha-synthetic", {1: text}, {1: (method, conf)},
                          [TableInput(1, i + 1, t) for i, t in enumerate(tables)])


INCOME = [["Item", "Note", "FY 2025", "FY 2024"],
          ["Revenue", "4", "1,234,567", "1,100,000"],
          ["Cost of sales", "5", "(734,567)", "(700,000)"],
          ["Gross profit", "", "500,000", "400,000"]]


def by(facts, label, period_end):
    return next(f for f in facts if f.label == label and f.period_end == period_end)


# ---------------------------------------------------------------- end to end, digital

def test_digital_pdf_to_validated_facts_with_page_references(tmp_path: Path) -> None:
    pdf = _pdf.build_pdf(tmp_path / "statement.pdf", [
        _pdf.text_content(["Synthetic Co - statement of profit or loss",
                           "All amounts in EGP thousands"]) + "\n" + _pdf.table_content(INCOME, start_y=600)])
    from pdf_reader.pipeline import read_pdf
    assert read_pdf(pdf, tmp_path / "out", ocr="off").ok

    reader_doc = load_reader_output(tmp_path / "out")
    facts, checks = validate(extract_statement_facts(reader_doc))

    revenue = by(facts, "Revenue", date(2025, 12, 31))
    assert (revenue.page, revenue.table_index, revenue.row, revenue.column) == (1, 1, 1, 2)
    assert revenue.cell == "1,234,567" and revenue.value == 1_234_567
    assert revenue.scaled_value == 1_234_567_000 and revenue.currency == "EGP"
    assert revenue.status == "accepted" and revenue.validation == "validated"

    # "1,100,000" proves the comma groups thousands; "400,000" alone would not.
    gross24 = by(facts, "Gross profit", date(2024, 12, 31))
    assert gross24.value == 400_000 and any("column consensus" in r for r in gross24.reasons)

    assert not any(f.column == 1 for f in facts), "the note column is not a figure"
    assert {c["identity"]: c["ok"] for c in checks} == {"gross_profit": True}
    assert len(checks) == 2, "both period columns checked"

    report = benchmark(facts, [ExpectedFigure("Revenue", date(2025, 12, 31), 1_234_567_000),
                               ExpectedFigure("Gross profit", date(2024, 12, 31), 400_000_000),
                               ExpectedFigure("Net profit", date(2025, 12, 31), 1.0)])
    assert report.summary() == {"expected": 3, "matched": 2, "mismatched": 0, "unresolved": 0, "missing": 1}

    stored = to_extracted_facts(facts, source="SYNTHETIC", document_url="file:statement.pdf",
                                knowledge_date=datetime(2026, 2, 20, 12, tzinfo=UTC),
                                retrieval_date=datetime(2026, 2, 21, tzinfo=UTC))
    assert len(stored) == 6 and stored[0].effective_date in (date(2025, 12, 31), date(2024, 12, 31))
    assert all(s.knowledge_date == datetime(2026, 2, 20, 12, tzinfo=UTC) for s in stored)
    assert "validation validated" in (stored[0].note or "")


# ---------------------------------------------------------------- never infer

def test_without_separator_evidence_a_comma_stays_ambiguous() -> None:
    facts = extract_statement_facts(doc([[["Item", "FY 2025"], ["Revenue", "1,000"], ["Other", "400"]]],
                                        "All amounts in EGP thousands"))
    revenue = by(facts, "Revenue", date(2025, 12, 31))
    assert revenue.status == "ambiguous" and revenue.value is None and revenue.scaled_value is None


def test_conflicting_evidence_leaves_the_cell_ambiguous() -> None:
    table = [["Item", "FY 2025"], ["A", "1,234,567"], ["B", "12,5"], ["C", "1,000"]]
    facts = extract_statement_facts(doc([table], "EGP thousands"))
    assert by(facts, "C", date(2025, 12, 31)).status == "ambiguous"


def test_no_declared_scale_keeps_the_number_but_not_a_scaled_value() -> None:
    facts = extract_statement_facts(doc([INCOME], "Synthetic Co statement, EGP"))
    revenue = by(facts, "Revenue", date(2025, 12, 31))
    assert revenue.value == 1_234_567 and revenue.scaled_value is None
    assert revenue.status == "ambiguous" and any("unit not established" in r for r in revenue.reasons)


def test_ocr_garble_is_rejected_and_a_dash_is_not_zero() -> None:
    table = [["Item", "FY 2025"], ["Revenue", "E,A)Y,Eoe"], ["Other income", "-"], ["Tax", "1,234,567"]]
    facts = extract_statement_facts(doc([table], "EGP thousands", method="ocr", conf=0.66))
    assert by(facts, "Revenue", date(2025, 12, 31)).status == "rejected"
    dash = by(facts, "Other income", date(2025, 12, 31))
    assert dash.status == "ambiguous" and dash.value is None
    tax = by(facts, "Tax", date(2025, 12, 31))
    assert tax.confidence["extraction"] == 0.66 and tax.overall_confidence == 0.66


# ---------------------------------------------------------------- Arabic

ARABIC_BALANCE = [["٣١/١٢/٢٠٢٥", "إيضاح", "البيان"],
                  ["٤٬٨١٢٬٤٥٠", "٧", "إجمالي الأصول"],
                  ["٣٬٠٠٠٬٠٠٠", "", "إجمالي الالتزامات"],
                  ["١٬٨١٢٬٤٥٠", "", "إجمالي حقوق الملكية"]]


def test_arabic_balance_sheet_with_arabic_indic_digits_and_right_hand_labels() -> None:
    page = "شركة تجريبية - قائمة المركز المالي - جميع المبالغ بالألف جنيه مصري"
    facts, checks = validate(extract_statement_facts(doc([ARABIC_BALANCE], page)))
    assets = by(facts, "إجمالي الأصول", date(2025, 12, 31))
    assert assets.value == 4_812_450 and assets.scaled_value == 4_812_450_000
    assert assets.period_kind == "instant" and assets.is_flow is False
    assert assets.status == "accepted" and assets.validation == "validated"
    assert checks == [{"identity": "balance_sheet", "page": 1, "table": 1, "column": 0,
                       "total": 4_812_450, "computed": 4_812_450, "ok": True}]


def test_a_bare_date_outside_a_balance_sheet_is_not_assumed_to_be_an_instant() -> None:
    page = "شركة تجريبية - جميع المبالغ بالألف جنيه مصري"
    facts = extract_statement_facts(doc([ARABIC_BALANCE], page))
    assets = by(facts, "إجمالي الأصول", date(2025, 12, 31))
    assert assets.status == "ambiguous" and any("flow versus instant" in r for r in assets.reasons)


def test_a_broken_identity_fails_validation_without_changing_values() -> None:
    broken = [r[:] for r in ARABIC_BALANCE]
    broken[3][0] = "١٬٠٠٠٬٠٠٠"
    facts, checks = validate(extract_statement_facts(doc([broken], "قائمة المركز المالي بالألف جنيه مصري")))
    assert checks[0]["ok"] is False
    assets = by(facts, "إجمالي الأصول", date(2025, 12, 31))
    assert assets.validation == "failed" and assets.value == 4_812_450


# ---------------------------------------------------------------- benchmark and store

def test_an_unresolved_fact_is_not_counted_as_a_match() -> None:
    facts = extract_statement_facts(doc([INCOME], "EGP"))   # no scale declared
    report = benchmark(facts, [ExpectedFigure("Revenue", date(2025, 12, 31), 1_234_567_000)])
    assert report.summary()["unresolved"] == 1 and report.summary()["matched"] == 0


def test_a_mismatch_is_reported() -> None:
    facts = extract_statement_facts(doc([INCOME], "EGP thousands"))
    report = benchmark(facts, [ExpectedFigure("Revenue", date(2025, 12, 31), 999.0)])
    assert report.summary()["mismatched"] == 1


def test_storing_needs_a_publication_time_and_skips_unestablished_facts() -> None:
    facts = extract_statement_facts(doc([INCOME], "EGP"))
    assert to_extracted_facts(facts, source="S", document_url="u",
                              knowledge_date=datetime(2026, 2, 20, tzinfo=UTC),
                              retrieval_date=datetime(2026, 2, 21, tzinfo=UTC)) == []
    with pytest.raises(ValueError, match="timezone-aware"):
        to_extracted_facts(facts, source="S", document_url="u", knowledge_date=datetime(2026, 2, 20),
                           retrieval_date=datetime(2026, 2, 21, tzinfo=UTC))
