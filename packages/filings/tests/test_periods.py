"""Period recognition, and the two distinctions that actually matter.

1. **Flow versus instant.** "For the year ended 31 December" and "As at
   31 December" share an end date and describe different things.
2. **Cumulative versus standalone.** The Atlas filing's income statement has
   four columns — six months and three months, for two years. A parser that
   reads "the period ended 30 June" and stops has even odds of halving or
   doubling every figure.
"""

from __future__ import annotations

import pytest

from filings.periods import PeriodKind, parse_period

# ------------------------------------------------------------------- kinds


@pytest.mark.parametrize(
    "raw,kind,year",
    [
        ("FY 2025", PeriodKind.ANNUAL, 2025),
        ("FY2025", PeriodKind.ANNUAL, 2025),
        ("2025", PeriodKind.ANNUAL, 2025),
        ("H1 2026", PeriodKind.HALF_YEAR, 2026),
        ("H2 2026", PeriodKind.HALF_YEAR, 2026),
        ("Q1 2026", PeriodKind.QUARTER, 2026),
        ("Q2 2026", PeriodKind.QUARTER, 2026),
        ("Q3 2026", PeriodKind.QUARTER, 2026),
        ("Q4 2026", PeriodKind.QUARTER, 2026),
        ("9M 2026", PeriodKind.NINE_MONTH, 2026),
        ("6M 2026", PeriodKind.HALF_YEAR, 2026),
    ],
)
def test_the_brief_examples(raw: str, kind: PeriodKind, year: int) -> None:
    result = parse_period(raw)
    assert result.kind is kind, result.reasons
    assert result.year == year


def test_ordinals_are_captured_where_stated() -> None:
    assert parse_period("Q3 2026").ordinal == 3
    assert parse_period("H2 2026").ordinal == 2


def test_an_unrecognisable_label_is_unknown_not_guessed() -> None:
    result = parse_period("the current reporting cycle")
    assert result.kind is PeriodKind.UNKNOWN
    assert result.ambiguous
    assert not result.established


# ------------------------------------------------------- flow versus instant


def test_year_ended_is_a_flow() -> None:
    result = parse_period("For the year ended 31 December 2025")
    assert result.is_flow is True
    assert result.kind is PeriodKind.ANNUAL


def test_as_at_is_an_instant_not_a_flow() -> None:
    """The distinction the mission calls out explicitly."""
    result = parse_period("As at 31 December 2025")
    assert result.is_flow is False
    assert result.kind is PeriodKind.INSTANT


@pytest.mark.parametrize("raw", ["As of 30 June 2026", "at the end of 2025"])
def test_other_instant_wordings(raw: str) -> None:
    assert parse_period(raw).is_flow is False


@pytest.mark.parametrize(
    "raw", ["كما في ٣٠ يونيو ٢٠٢٦", "في نهاية ٢٠٢٥", "بتاريخ ٣١ ديسمبر ٢٠٢٥"]
)
def test_arabic_instant_wordings(raw: str) -> None:
    assert parse_period(raw).is_flow is False


def test_arabic_flow_wording() -> None:
    """The Atlas filing's own header."""
    result = parse_period("عن الستة أشهر المنتهية في ٣٠ يونيو ٢٠٢٦")
    assert result.is_flow is True
    assert result.kind is PeriodKind.HALF_YEAR
    assert result.year == 2026


def test_a_label_with_both_wordings_leaves_it_unestablished() -> None:
    result = parse_period("As at the year ended 31 December 2025")
    assert result.is_flow is None
    assert any("not established" in r for r in result.reasons)


def test_a_label_with_neither_wording_says_nothing_about_flow() -> None:
    assert parse_period("Q2 2026").is_flow is None


# ------------------------------------------------------------ derived dates


@pytest.mark.parametrize(
    "raw,end",
    [
        ("FY 2025", "2025-12-31"),
        ("Q1 2026", "2026-03-31"),
        ("Q2 2026", "2026-06-30"),
        ("Q3 2026", "2026-09-30"),
        ("Q4 2026", "2026-12-31"),
        ("H1 2026", "2026-06-30"),
        ("H2 2026", "2026-12-31"),
        ("9M 2026", "2026-09-30"),
    ],
)
def test_period_end_is_derived(raw: str, end: str) -> None:
    result = parse_period(raw)
    assert result.period_end is not None
    assert result.period_end.isoformat() == end


def test_annual_and_h1_have_a_known_start() -> None:
    assert parse_period("FY 2025").period_start.isoformat() == "2025-01-01"
    assert parse_period("H1 2026").period_start.isoformat() == "2026-01-01"
    assert parse_period("9M 2026").period_start.isoformat() == "2026-01-01"


@pytest.mark.parametrize("raw", ["Q2 2026", "Q3 2026", "Q4 2026", "H2 2026"])
def test_a_later_interim_withholds_its_start(raw: str) -> None:
    """Q3 could be the quarter alone or the nine months to September. The
    label does not say, so period_start stays null."""
    result = parse_period(raw)
    assert result.period_end is not None
    assert result.period_start is None
    assert any("standing alone" in r or "year to date" in r for r in result.reasons)


def test_a_non_january_fiscal_year_withholds_dates_rather_than_shifting_them() -> None:
    result = parse_period("Q2 2026", fiscal_year_start_month=7)
    assert result.period_end is None
    assert any("withheld rather than shifted" in r for r in result.reasons)


def test_a_bare_three_month_label_names_a_length_not_a_quarter() -> None:
    result = parse_period("3M 2026")
    assert result.kind is PeriodKind.QUARTER
    assert result.ordinal is None
    assert result.period_end is None
    assert any("names a length" in r for r in result.reasons)


# ----------------------------------------------------------------- Arabic


def test_arabic_indic_year_digits_are_read() -> None:
    result = parse_period("السنة المنتهية في ٣١ ديسمبر ٢٠٢٥")
    assert result.year == 2025


def test_arabic_quarter_with_ordinal() -> None:
    result = parse_period("الربع الثالث ٢٠٢٦")
    assert result.kind is PeriodKind.QUARTER
    assert result.ordinal == 3
    assert result.year == 2026


def test_arabic_nine_month() -> None:
    result = parse_period("عن التسعة أشهر المنتهية في ٣٠ سبتمبر ٢٠٢٦")
    assert result.kind is PeriodKind.NINE_MONTH
    assert result.year == 2026


# -------------------------------------------------------------- confidence


def test_confidence_is_highest_when_everything_is_established() -> None:
    full = parse_period("For the year ended 31 December 2025")
    assert full.confidence == 1.0


def test_confidence_falls_when_the_year_is_missing() -> None:
    partial = parse_period("Q3")
    assert partial.year is None
    assert partial.ambiguous
    assert partial.confidence < parse_period("Q3 2026").confidence


def test_confidence_is_zero_for_an_empty_label() -> None:
    assert parse_period("").confidence == 0.0


def test_an_ambiguous_result_always_carries_a_reason() -> None:
    for raw in ("", "something else", "Q3"):
        result = parse_period(raw)
        if result.ambiguous:
            assert result.reasons, f"{raw!r} is ambiguous with no reason given"


def test_the_raw_label_is_preserved() -> None:
    raw = "عن الستة أشهر المنتهية في ٣٠ يونيو ٢٠٢٦"
    assert parse_period(raw).raw == raw


def test_summary_is_serialisable() -> None:
    import json

    json.dumps(parse_period("H1 2026").summary())
