"""Reading numbers out of filing text — including refusing to.

Every case is offline and deterministic. The cases that matter most are the
ones where the right answer is *no answer*: a figure misread by a factor of a
thousand is the failure this component exists to prevent.

Filing-shaped figures below are SYNTHETIC — not company data; they mirror the
EGX filing and Mubasher number formats observed 2026-09 (Arabic-Indic digits,
U+066C grouping, parenthesised negatives, 1,000x-scaled totals) and match the
synthetic set in ``docs/EGX_FINANCIAL_PDF_TEST.md``.
"""

from __future__ import annotations

import pytest

from filings.numerals import (
    ARABIC_INDIC,
    EXTENDED_ARABIC_INDIC,
    digit_systems,
    normalise_digits,
    parse_number,
)

# ------------------------------------------------------------------- digits


def test_arabic_indic_digits_map_to_western() -> None:
    assert normalise_digits(ARABIC_INDIC) == "0123456789"


def test_extended_arabic_indic_digits_map_to_western() -> None:
    """A different code range that looks nearly identical."""
    assert normalise_digits(EXTENDED_ARABIC_INDIC) == "0123456789"


def test_normalisation_touches_digits_and_nothing_else() -> None:
    assert normalise_digits("Revenue ١٢٣, net") == "Revenue 123, net"
    assert normalise_digits("صافي الربح ١٣٤") == "صافي الربح 134"


def test_digit_systems_are_reported() -> None:
    assert digit_systems("123") == {"western"}
    assert digit_systems("١٢٣") == {"arabic_indic"}
    assert digit_systems("۱۲۳") == {"extended_arabic_indic"}
    assert digit_systems("123٤") == {"western", "arabic_indic"}


# ------------------------------------------------------ the brief's examples


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("١٢٣", 123.0),
        ("١٢٣٬٤٥٦", 123456.0),      # U+066C thousands
        ("١٢٣٫٤٥", 123.45),          # U+066B decimal
        ("١٬٢٣٤٫٥٦", 1234.56),       # both, unambiguous
    ],
)
def test_the_brief_examples(raw: str, expected: float) -> None:
    result = parse_number(raw)
    assert result.ok, result.reasons
    assert result.value == pytest.approx(expected)


def test_the_full_worked_example() -> None:
    """١٢٣٬٤٥٦٫٧٨ must read as 123456.78 and nothing else."""
    result = parse_number("١٢٣٬٤٥٦٫٧٨")
    assert result.ok
    assert result.value == pytest.approx(123456.78)
    assert result.confidence == 1.0


def test_western_digits_with_an_arabic_separator_are_not_mixed() -> None:
    """A separator is not a digit. 123٬456 uses one digit system."""
    result = parse_number("123\u066c456")
    assert result.ok and result.value == pytest.approx(123456.0)
    assert result.digit_systems == frozenset({"western"})
    assert result.confidence == 1.0


@pytest.mark.parametrize("raw", [
    "12٬3",              # a group of one
    "١٥٨٩٬٢٤",               # OCR'd ١٥٨٬٩٢٤ with the separator in the wrong place
    "١٢٣٤٬٥٦٧",              # four digits before the first separator
    "١٬٢٣٤٬٥٦٫٧٨",           # a short group before the decimal
])
def test_a_misplaced_arabic_thousands_separator_is_refused(raw: str) -> None:
    """The separator states its role; the groups must still be thousands."""
    result = parse_number(raw)
    assert not result.ok and result.value is None
    assert any("groups of three" in r for r in result.reasons)


@pytest.mark.parametrize("raw,expected", [("١٢٣٬456", 123456.0)])
def test_mixed_digit_systems_parse_but_lose_confidence(raw: str, expected: float) -> None:
    result = parse_number(raw)
    assert result.value == pytest.approx(expected)
    assert result.confidence < 1.0
    assert any("mixed digit systems" in r for r in result.reasons)
    assert len(result.digit_systems) == 2


# --------------------------------------------------------------- separators


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("4,812,450", 4812450.0),
        ("195,920,188", 195920188.0),
        ("1,048,265,390,000", 1048265390000.0),
        ("1.234.567", 1234567.0),      # period grouping, repeated
        ("1,234.56", 1234.56),         # both present: last is decimal
        ("1.234,56", 1234.56),         # European convention, both present
        ("12,345.678", 12345.678),
        ("0.0001", 0.0001),
        ("103.00", 103.0),
        ("1234,5", 12345e-1),          # left too long to be a group
    ],
)
def test_unambiguous_separators(raw: str, expected: float) -> None:
    result = parse_number(raw)
    assert result.ok, f"{raw!r}: {result.reasons}"
    assert result.value == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["1,234", "1.234", "12,345", "123.456"])
def test_a_single_separator_before_exactly_three_digits_is_ambiguous(raw: str) -> None:
    """The heart of it. 1,234 is 1234 or 1.234 and the text does not say.

    Returning either would be a coin flip dressed as a number.
    """
    result = parse_number(raw)
    assert result.ambiguous
    assert result.value is None
    assert result.confidence == 0.0
    assert "does not settle which" in result.reasons[0]


def test_the_ambiguity_reason_names_both_readings() -> None:
    reason = parse_number("1,234").reasons[0]
    assert "1234" in reason and "1.234" in reason


def test_arabic_separators_resolve_what_ascii_cannot() -> None:
    """The same digits, made unambiguous by the separator's own identity."""
    assert parse_number("1,234").ambiguous
    assert parse_number("١٬٢٣٤").value == pytest.approx(1234.0)   # U+066C
    assert parse_number("١٫٢٣٤").value == pytest.approx(1.234)    # U+066B


def test_both_arabic_and_ascii_separators_is_a_refusal() -> None:
    result = parse_number("1٬234,567")
    assert result.ambiguous
    assert "cannot be established" in result.reasons[0]


@pytest.mark.parametrize("raw", ["1,23,456", "1,2,3", "1,23,45"])
def test_bad_grouping_is_refused(raw: str) -> None:
    """Repeated separators that are not thousands groups have no reading."""
    assert parse_number(raw).ambiguous


@pytest.mark.parametrize("raw,expected", [("1,2345", 1.2345), ("12,34", 12.34)])
def test_a_separator_that_cannot_group_reads_as_decimal_at_lower_confidence(
    raw: str, expected: float
) -> None:
    """Two digits after a comma cannot be a thousands group, so the only
    coherent reading is a decimal point -- but that is reached by elimination,
    not stated by the text, so it is not full confidence."""
    result = parse_number(raw)
    assert result.ok
    assert result.value == pytest.approx(expected)
    assert result.confidence < 1.0
    assert any("by elimination" in r for r in result.reasons)


def test_spaces_used_as_group_separators() -> None:
    assert parse_number("1 234 567").value == pytest.approx(1234567.0)
    assert parse_number("1 234 567").value == pytest.approx(1234567.0)


# ------------------------------------------------------------------- signs


@pytest.mark.parametrize(
    "raw,expected,form",
    [
        ("-3,027,450", -3027450.0, "sign"),
        ("(3,027,450)", -3027450.0, "parentheses"),
        ("−1,234,567", -1234567.0, "sign"),      # U+2212 minus
        ("1,234,567-", -1234567.0, "sign"),      # trailing, accounting style
        ("+4,812,450", 4812450.0, ""),
    ],
)
def test_negatives_in_every_form_seen(raw: str, expected: float, form: str) -> None:
    result = parse_number(raw)
    assert result.ok, result.reasons
    assert result.value == pytest.approx(expected)
    assert result.negative_form == form


def test_parenthesised_arabic_negative() -> None:
    result = parse_number("(١٣٤٬٥٥٥)")
    assert result.value == pytest.approx(-134555.0)
    assert result.negative_form == "parentheses"


def test_a_double_negative_is_refused() -> None:
    assert parse_number("-(123)").ambiguous


# ------------------------------------------------------------ absent values


@pytest.mark.parametrize("raw", ["", "   ", "-", "—", "N/A", "n/a", "لا يوجد", "abc"])
def test_non_numbers_yield_no_value(raw: str) -> None:
    result = parse_number(raw)
    assert result.value is None
    assert result.ambiguous


def test_none_input_is_handled() -> None:
    assert parse_number(None).value is None  # type: ignore[arg-type]


def test_zero_is_a_value_not_an_absence() -> None:
    result = parse_number("0")
    assert result.ok
    assert result.value == 0.0
    assert result.value is not None


def test_arabic_zero_is_a_value() -> None:
    result = parse_number("٠")
    assert result.ok and result.value == 0.0


# ---------------------------------------------------------------- integrity


def test_the_raw_string_is_always_preserved() -> None:
    for raw in ("١٢٣٬٤٥٦", "1,234", "", "(4,812,450)"):
        assert parse_number(raw).raw == raw


def test_a_refusal_is_never_silently_usable() -> None:
    result = parse_number("1,234")
    assert not result.ok
    assert result.value is None, "an ambiguous parse must not carry a value"


def test_zero_width_marks_do_not_break_parsing() -> None:
    """RTL documents are full of directional marks."""
    assert parse_number("‏1,234,567‎").value == pytest.approx(1234567.0)


def test_summary_is_serialisable_and_complete() -> None:
    import json

    summary = parse_number("١٢٣٬٤٥٦٫٧٨").summary()
    json.dumps(summary)
    for key in ("raw", "value", "confidence", "ambiguous", "reasons", "digit_systems"):
        assert key in summary


def test_atlas_filing_figures_all_parse() -> None:
    """Figures shaped like those read from 344385_1.pdf, in Arabic-Indic with
    U+066C. SYNTHETIC — not company data; mirrors the EGX filing layout
    observed 2026-09-21."""
    cases = {
        "٤٬٨١٢٬٤٥٠": 4812450.0,
        "(٣٬٠٢٧٬٤٥٠)": -3027450.0,
        "١٬٧٨٥٬٠٠٠": 1785000.0,
        "١٣٤٬٥٥٥": 134555.0,
        "١٩٥٬٩٢٠٬١٨٨": 195920188.0,
    }
    for raw, expected in cases.items():
        result = parse_number(raw)
        assert result.ok, f"{raw!r}: {result.reasons}"
        assert result.value == pytest.approx(expected)
