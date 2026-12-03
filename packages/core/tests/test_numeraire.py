"""EGP/USD conversion. The rule is: never invent a rate.

SYNTHETIC — not market data. The rates are invented to mirror the shape of
the 2024-03-06 float: one session in which EGP per USD rises by more than
half (here 30.000 -> 48.000, +60%). The test dates are labels for "before"
and "after" (ADR 0047 corrected a one-day vendor dating offset). A return reported without its numeraire over that stretch does not
have the wrong magnitude, it has the wrong sign.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from core.numeraire import (
    ConvertedReturn,
    ConvertedValue,
    FxRate,
    FxSeries,
    NumeraireError,
    Unavailable,
    convert_amount,
    convert_return,
    convert_series,
)
from core.types import Currency

# SYNTHETIC rates shaped like the 2024-03-06 devaluation.
BEFORE, AFTER = date(2024, 3, 6), date(2024, 3, 7)
RATE_BEFORE, RATE_AFTER = 30.000, 48.000


def series(*rates: tuple[date, float]) -> FxSeries:
    return FxSeries(
        [
            FxRate(
                on=day,
                egp_per_usd=value,
                knowledge_date=datetime.combine(day, datetime.max.time()),
                source="YAHOO",
            )
            for day, value in rates
        ]
    )


DEVALUATION = series((BEFORE, RATE_BEFORE), (AFTER, RATE_AFTER))


# ---- the rate itself ---------------------------------------------------


def test_a_non_positive_rate_is_rejected() -> None:
    for bad in (0.0, -1.0):
        with pytest.raises(ValueError, match="not a rate"):
            FxRate(on=BEFORE, egp_per_usd=bad, knowledge_date=datetime.now(), source="X")


def test_the_series_offers_no_nearest_or_last_known_accessor() -> None:
    """Every such convenience is a forward-fill under another name, and the
    day it would be used is very often a day around a disruption."""
    public = {name for name in dir(FxSeries) if not name.startswith("_")}

    assert public == {"asof", "on", "dates", "from_observations"}


def test_a_missing_date_returns_none_not_a_neighbour() -> None:
    assert DEVALUATION.on(date(2024, 3, 8)) is None
    assert DEVALUATION.on(BEFORE) is not None


# ---- amounts -----------------------------------------------------------


def test_an_amount_converts_using_only_that_days_rate() -> None:
    result = convert_amount(1_000.0, BEFORE, DEVALUATION)

    assert isinstance(result, ConvertedValue)
    assert result.egp == 1_000.0
    assert result.usd == pytest.approx(1_000.0 / RATE_BEFORE)
    assert result.rate_date == BEFORE


def test_converting_from_usd_goes_the_other_way() -> None:
    result = convert_amount(100.0, BEFORE, DEVALUATION, from_currency=Currency.USD)

    assert isinstance(result, ConvertedValue)
    assert result.usd == 100.0
    assert result.egp == pytest.approx(100.0 * RATE_BEFORE)


def test_a_missing_rate_is_unavailable_with_a_reason_not_a_carried_rate() -> None:
    """Carrying yesterday's rate across a devaluation hides the devaluation --
    the one event the conversion exists to capture."""
    result = convert_amount(1_000.0, date(2024, 3, 8), DEVALUATION)

    assert isinstance(result, Unavailable)
    assert result.available is False
    assert "refusing to carry" in result.reason
    assert result.missing_dates == (date(2024, 3, 8),)


# ---- returns: the case that matters ------------------------------------


def test_a_positive_egp_return_across_a_devaluation_is_a_usd_loss() -> None:
    """The whole reason this module exists. +20% in pounds across
    the 2024 float is about -25% in dollars."""
    result = convert_return(0.20, BEFORE, AFTER, DEVALUATION)

    assert isinstance(result, ConvertedReturn)
    assert result.egp_return == 0.20
    assert result.usd_return == pytest.approx(1.20 * (RATE_BEFORE / RATE_AFTER) - 1)
    assert result.usd_return < -0.24
    assert result.egp_return > 0 > result.usd_return, "the sign flips"


def test_the_currency_contribution_is_reported_separately() -> None:
    """"The USD number is different" is not useful. "The pound moved 37.7%
    that session" is."""
    result = convert_return(0.20, BEFORE, AFTER, DEVALUATION)

    assert isinstance(result, ConvertedReturn)
    assert result.fx_effect == pytest.approx(RATE_BEFORE / RATE_AFTER - 1)
    assert result.fx_effect < -0.37


def test_a_return_needs_a_real_rate_at_both_ends() -> None:
    """One real rate and one guessed one is not a return."""
    partial = series((BEFORE, RATE_BEFORE))

    result = convert_return(0.20, BEFORE, AFTER, partial)

    assert isinstance(result, Unavailable)
    assert result.missing_dates == (AFTER,)


def test_a_backwards_window_raises_rather_than_returning_a_number() -> None:
    with pytest.raises(NumeraireError, match="precedes start"):
        convert_return(0.1, AFTER, BEFORE, DEVALUATION)


def test_a_flat_rate_leaves_the_return_unchanged() -> None:
    flat = series((BEFORE, 30.0), (AFTER, 30.0))

    result = convert_return(0.05, BEFORE, AFTER, flat)

    assert isinstance(result, ConvertedReturn)
    assert result.usd_return == pytest.approx(0.05)
    assert result.fx_effect == pytest.approx(0.0)


# ---- point-in-time -----------------------------------------------------


def test_rates_obey_asof_so_a_past_query_cannot_see_a_later_rate() -> None:
    """Otherwise tomorrow's exchange rate leaks into yesterday's research."""
    full = DEVALUATION
    early = full.asof(datetime.combine(BEFORE, datetime.max.time()))

    assert len(full) == 2
    assert len(early) == 1
    assert early.on(AFTER) is None


def test_a_revised_rate_for_the_same_day_supersedes_the_first_print() -> None:
    revised = FxSeries(
        [
            FxRate(on=BEFORE, egp_per_usd=30.0, knowledge_date=datetime(2024, 3, 6, 23), source="A"),
            FxRate(on=BEFORE, egp_per_usd=30.000, knowledge_date=datetime(2024, 3, 8, 9), source="A"),
        ]
    )

    assert revised.on(BEFORE) is not None
    assert revised.on(BEFORE).egp_per_usd == 30.000
    early = revised.asof(datetime(2024, 3, 7))
    assert early.on(BEFORE) is not None
    assert early.on(BEFORE).egp_per_usd == 30.0, "the vintage known then"


# ---- many values -------------------------------------------------------


def test_converting_a_series_keeps_the_holes_separate_from_the_answers() -> None:
    """The holes are a result in their own right; a caller that ignores them
    has to do so deliberately."""
    done, missing = convert_series(
        {BEFORE: 100.0, AFTER: 100.0, date(2024, 3, 8): 100.0}, DEVALUATION
    )

    assert sorted(done) == [BEFORE, AFTER]
    assert sorted(missing) == [date(2024, 3, 8)]
    assert done[AFTER].usd == pytest.approx(100.0 / RATE_AFTER)


def test_every_vintage_is_kept_so_asof_can_recover_an_earlier_print() -> None:
    """Found by the test above. Collapsing to one rate per day at
    construction made `asof` unable to see the rate that was actually known
    at a past moment -- the revision had already replaced it."""
    revised = FxSeries(
        [
            FxRate(on=BEFORE, egp_per_usd=30.0, knowledge_date=datetime(2024, 3, 6, 23), source="A"),
            FxRate(on=BEFORE, egp_per_usd=30.000, knowledge_date=datetime(2024, 3, 8, 9), source="A"),
        ]
    )

    assert len(revised) == 1, "one date"
    assert len(revised._rates) == 2, "two vintages"
    latest = revised.on(BEFORE)
    assert latest is not None and latest.egp_per_usd == 30.000
