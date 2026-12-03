"""Tests for the plain-language reading rules (docs/BRIEF.md §5, §8).

These are research-integrity rules, not cosmetics: the wording is what a
non-technical reader actually acts on. They live in packages/ precisely so
they can be tested without launching a UI.
"""

from datetime import date

import pytest

from core.interpretation import find_verdict_language, read_divergence
from core.types import Currency, EntityRef, Evidence, Interval, SourceRef, UnitKind

GOLD = EntityRef(ticker="GOLD", venue="XAU")


def divergence(value: float, lower: float, upper: float) -> Evidence:
    return Evidence(
        asof=date(2025, 4, 29),
        entity=GOLD,
        engine="gold_macro_state",
        model_id="gold.macro_state_v0",
        value=value,
        uncertainty=Interval(lower=lower, upper=upper),
        unit_kind=UnitKind.DIMENSIONLESS,
        numeraire=None,
        provenance=[SourceRef(description="test")],
        assumptions={},
        n_observations=60,
    )


def test_interval_crossing_zero_is_reported_as_inconclusive() -> None:
    reading = read_divergence(divergence(-0.021, -0.071, 0.031))

    assert reading.inconclusive is True
    assert reading.interval_crosses_zero is True
    assert reading.headline == "Evidence is inconclusive"
    assert "spans both downside and upside" in reading.explanation
    assert "does not have strong evidence of mispricing" in reading.explanation


def test_a_large_point_estimate_is_still_inconclusive_if_the_interval_crosses_zero() -> None:
    """The most dangerous case the page can show: a big, confident-looking
    central number whose range runs through zero. It must not read as a
    finding."""
    reading = read_divergence(divergence(-0.25, -0.60, 0.10))

    assert reading.inconclusive is True
    assert reading.headline == "Evidence is inconclusive"
    assert "crosses zero" in reading.explanation


@pytest.mark.parametrize(
    "value,lower,upper,expected_headline,expected_direction",
    [
        (-0.08, -0.14, -0.02, "Potentially undervalued", "below"),
        (0.08, 0.02, 0.14, "Potentially overvalued", "above"),
    ],
)
def test_intervals_clear_of_zero_get_a_directional_reading(
    value: float, lower: float, upper: float, expected_headline: str, expected_direction: str
) -> None:
    reading = read_divergence(divergence(value, lower, upper))

    assert reading.headline == expected_headline
    assert reading.direction == expected_direction
    assert reading.inconclusive is False
    assert reading.interval_crosses_zero is False


def test_a_directional_reading_still_states_it_is_evidence_not_proof() -> None:
    reading = read_divergence(divergence(-0.08, -0.14, -0.02))

    assert "evidence of a gap, not proof of one" in reading.explanation


@pytest.mark.parametrize("bound", [0.0])
def test_an_interval_touching_zero_exactly_counts_as_crossing(bound: float) -> None:
    """Boundary case: an interval whose endpoint is exactly zero has not
    excluded zero, so it must not read as a finding."""
    assert read_divergence(divergence(-0.05, -0.10, bound)).inconclusive is True
    assert read_divergence(divergence(0.05, bound, 0.10)).inconclusive is True


@pytest.mark.parametrize(
    "case",
    [
        (-0.021, -0.071, 0.031),
        (-0.08, -0.14, -0.02),
        (0.08, 0.02, 0.14),
        (0.0, -0.01, 0.01),
    ],
)
def test_no_reading_ever_contains_recommendation_language(case: tuple[float, float, float]) -> None:
    """docs/BRIEF.md §5: never "BUY" / "SELL". Checked across every branch,
    since a single careless word in one branch is all it takes."""
    reading = read_divergence(divergence(*case))
    offending = find_verdict_language(f"{reading.headline} {reading.explanation}")

    assert not offending, f"reading contained verdict language: {offending}"


def test_verdict_detector_matches_whole_words_not_substrings() -> None:
    """The detector must flag a real verdict and ignore ordinary prose that
    merely contains those letters -- otherwise legitimate sentences like
    "net gold buying by central banks" trip it and the rule gets weakened
    to make the noise stop."""
    assert find_verdict_language("Our rating: BUY") == ["buy"]
    assert find_verdict_language("We would sell into strength") == ["sell"]

    assert find_verdict_language("Net gold buying by central banks") == []
    assert find_verdict_language("Holding a non-yielding asset costs little") == []
    assert find_verdict_language("This is not a recommendation") == []
    assert find_verdict_language("The household sector") == []
