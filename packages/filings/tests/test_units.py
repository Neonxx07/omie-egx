"""Unit-scale recognition, in English and Arabic, including refusing to guess.

The case that motivates all of this: Mubasher publishes COMI's 2024 total
assets twice, the same digits 1,000× apart under two period labels, and states
no unit anywhere. A parser that defaults to 1 reports a bank's balance sheet out by
three orders of magnitude and raises nothing.
"""

from __future__ import annotations

import pytest

from filings.units import parse_unit

# --------------------------------------------------------------- English


@pytest.mark.parametrize(
    "raw,currency,scale",
    [
        ("EGP", "EGP", None),
        ("EGP thousand", "EGP", 1_000),
        ("EGP thousands", "EGP", 1_000),
        ("EGP million", "EGP", 1_000_000),
        ("EGP millions", "EGP", 1_000_000),
        ("EGP billion", "EGP", 1_000_000_000),
        ("LE million", "EGP", 1_000_000),
        ("L.E. thousand", "EGP", 1_000),
        ("USD million", "USD", 1_000_000),
        ("in EGP mn", "EGP", 1_000_000),
        ("Figures in EGP '000s", "EGP", 1_000),
    ],
)
def test_english_declarations(raw: str, currency: str | None, scale: int | None) -> None:
    result = parse_unit(raw)
    assert result.currency == currency
    assert result.scale == scale


# ----------------------------------------------------------------- Arabic


@pytest.mark.parametrize(
    "raw,currency,scale",
    [
        ("جنيه مصري", "EGP", None),
        ("بالألف جنيه مصري", "EGP", 1_000),
        ("بالالف جنيه", "EGP", 1_000),
        ("بالمليون جنيه مصري", "EGP", 1_000_000),
        ("مليون جنيه", "EGP", 1_000_000),
        ("ألف جنيه", "EGP", 1_000),
        ("مليار جنيه", "EGP", 1_000_000_000),
        ("دولار", "USD", None),
        ("مليون دولار", "USD", 1_000_000),
    ],
)
def test_arabic_declarations(raw: str, currency: str | None, scale: int | None) -> None:
    result = parse_unit(raw)
    assert result.currency == currency, result.reasons
    assert result.scale == scale, result.reasons


def test_the_atlas_filing_declaration() -> None:
    """344385_1.pdf prints 'جنيه مصري' per column: whole pounds, no scaling."""
    result = parse_unit("جنيه مصري")
    assert result.currency == "EGP"
    assert result.scale is None, "the filing declares no scale, and none may be assumed"
    assert any("no scale word found" in r for r in result.reasons)


# ------------------------------------------------------------- the refusals


def test_a_missing_scale_is_none_and_never_one() -> None:
    result = parse_unit("EGP")
    assert result.scale is None
    assert result.scale != 1, "None must not be conflated with an absolute scale"
    assert not result.established


def test_apply_refuses_when_the_scale_is_unknown() -> None:
    """The guard that stops an unscaled figure being treated as absolute."""
    result = parse_unit("EGP")
    assert result.apply(84_200.0) is None


def test_apply_scales_when_the_scale_is_known() -> None:
    result = parse_unit("EGP million")
    assert result.apply(84_200.0) == 84_200_000_000.0


def test_the_briefs_worked_example() -> None:
    """Revenue 84,200 with 'EGP million' is 84.2bn, not 84,200."""
    unit = parse_unit("EGP million")
    assert unit.currency == "EGP" and unit.scale == 1_000_000
    assert unit.apply(84_200) == 84_200_000_000


@pytest.mark.parametrize("raw", ["", "   ", "see note 3", "Consolidated"])
def test_nothing_recognisable_yields_no_unit(raw: str) -> None:
    result = parse_unit(raw)
    assert result.currency is None and result.scale is None
    assert result.confidence == 0.0
    assert not result.established


# ---------------------------------------------------------------- conflicts


def test_two_scales_on_one_page_is_a_conflict_not_a_contest() -> None:
    result = parse_unit("EGP thousand ... EGP million")
    assert result.conflicting
    assert result.scale is None
    assert set(result.candidates) == {1_000, 1_000_000}
    assert result.apply(5.0) is None
    assert "not resolved by precedence" in result.reasons[-1].lower()


def test_two_currencies_is_also_unresolved() -> None:
    result = parse_unit("EGP and USD million")
    assert result.currency is None
    assert any("more than one currency" in r for r in result.reasons)


def test_a_conflicted_unit_is_never_established() -> None:
    assert not parse_unit("EGP thousand / EGP million").established


# -------------------------------------------------------------- confidence


def test_confidence_tracks_what_was_established() -> None:
    assert parse_unit("EGP million").confidence == 1.0
    assert parse_unit("EGP").confidence == 0.5
    assert parse_unit("million").confidence == 0.5
    assert parse_unit("").confidence == 0.0


def test_a_bare_scale_without_a_currency_is_half_established() -> None:
    result = parse_unit("in thousands")
    assert result.scale == 1_000
    assert result.currency is None
    assert not result.established


# ------------------------------------------------------------ word bounding


def test_a_scale_word_inside_another_word_does_not_match() -> None:
    """'millionaire' is not a scale declaration."""
    assert parse_unit("millionaire holdings").scale is None


def test_currency_tokens_are_word_bounded() -> None:
    assert parse_unit("LEGAL provisions").currency is None


def test_arabic_diacritics_do_not_defeat_matching() -> None:
    assert parse_unit("بِالمليون جنيه").scale == 1_000_000


def test_summary_is_serialisable() -> None:
    import json

    json.dumps(parse_unit("بالألف جنيه مصري").summary())
