"""Capability enforcement and daily liquidity measures, on known answers."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from microstructure.capability import (
    SOURCES, Access, Feature, FeatureUnavailable, Source, assess, require,
)
from microstructure.liquidity import amihud, roll_spread, zero_trading_share

# ---------------------------------------------------------------- capability

TRADE_LEVEL = (Feature.VOLUME_PROFILE, Feature.POC, Feature.VALUE_AREA, Feature.FOOTPRINT,
               Feature.DELTA, Feature.IMBALANCE, Feature.ABSORPTION, Feature.EXHAUSTION)


@pytest.mark.parametrize("feature", TRADE_LEVEL)
def test_no_trade_level_feature_is_available_from_verified_sources(feature: Feature) -> None:
    """As of 2026-10-17 no permitted source carries trades or the book."""
    with pytest.raises(FeatureUnavailable, match="Not inferred from daily bars"):
        require(feature)


def test_daily_liquidity_is_available_from_a_collectable_source() -> None:
    assert "EGX BFF" in require(Feature.DAILY_LIQUIDITY)


def test_share_flows_come_only_from_the_per_request_source() -> None:
    """The EGX feed mixes shares, T-bills and bonds; it must not qualify."""
    assert require(Feature.INVESTOR_FLOWS) == "ESTHMR investor_flows"
    bff = next(s for s in SOURCES if s.name == "EGX BFF investor-statistics")
    assert bff.fields == frozenset()


def test_a_disallowed_source_never_satisfies_a_feature_even_with_the_fields() -> None:
    """Data that exists but may not be collected is not available."""
    forbidden = Source("hypothetical tick feed",
                       frozenset({"trade_time", "trade_price", "trade_size", "aggressor_side"}),
                       Access.DISALLOWED, "test")
    with pytest.raises(FeatureUnavailable):
        require(Feature.DELTA, SOURCES + (forbidden,))


def test_a_view_only_source_never_satisfies_a_feature() -> None:
    viewed = Source("broker screen", frozenset({"trade_time", "trade_price", "trade_size"}),
                    Access.VIEW_ONLY, "test")
    with pytest.raises(FeatureUnavailable):
        require(Feature.VOLUME_PROFILE, SOURCES + (viewed,))


def test_a_permitted_trade_feed_would_unlock_exactly_what_it_carries() -> None:
    """Sided trades unlock footprint and delta, but not absorption (needs the book)."""
    feed = Source("licensed trades", frozenset({"trade_time", "trade_price", "trade_size",
                                                "aggressor_side"}), Access.COLLECTABLE, "test")
    sources = SOURCES + (feed,)
    assert require(Feature.FOOTPRINT, sources) == "licensed trades"
    assert require(Feature.DELTA, sources) == "licensed trades"
    with pytest.raises(FeatureUnavailable, match="book_levels"):
        require(Feature.ABSORPTION, sources)


def test_volume_profile_cannot_be_satisfied_by_daily_bars() -> None:
    """The rule the brief states: never infer trade-level data from daily OHLCV."""
    daily = next(a for a in assess() if a.feature is Feature.VOLUME_PROFILE)
    assert not daily.available and "trade_price" in daily.missing


# ---------------------------------------------------------------- Roll

def bounce_world(spread: float, n: int = 4000, seed: int = 1) -> list[float]:
    """Efficient log price follows a random walk; trades print at bid or ask."""
    rng = np.random.default_rng(seed)
    efficient = np.cumsum(rng.normal(0, 0.002, n)) + math.log(100)
    side = rng.choice([-1, 1], n)
    return [float(math.exp(e + s * spread / 2)) for e, s in zip(efficient, side)]


def test_roll_recovers_a_known_spread() -> None:
    estimate = roll_spread(bounce_world(0.01))
    assert estimate is not None and estimate == pytest.approx(0.01, rel=0.15)


def test_roll_is_undefined_not_zero_when_changes_are_positively_correlated() -> None:
    """Momentum (smoothed shocks) gives positive autocovariance: no spread."""
    rng = np.random.default_rng(5)
    momentum = np.cumsum(np.convolve(rng.normal(0, 0.01, 500), [1, 1, 1], "same"))
    assert roll_spread([float(math.exp(m) * 100) for m in momentum]) is None


def test_roll_needs_enough_prices() -> None:
    assert roll_spread([100.0, 101.0, 100.0]) is None


# ---------------------------------------------------------------- Amihud

def test_amihud_is_mean_absolute_return_per_million_traded() -> None:
    result = amihud([0.02, -0.01], [2e6, 1e6], value_basis="published value")
    assert result.value == pytest.approx((0.01 + 0.01) / 2) and result.n == 2


def test_amihud_skips_untraded_sessions_rather_than_calling_them_infinite() -> None:
    result = amihud([0.02, 0.05], [2e6, 0.0], value_basis="published value")
    assert result.n == 1


def test_amihud_requires_the_value_basis_to_be_stated() -> None:
    with pytest.raises(ValueError, match="close × volume"):
        amihud([0.01], [1e6], value_basis="")


# ---------------------------------------------------------------- zero trading

def test_zero_trading_share_against_the_exchange_calendar() -> None:
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(10)]
    assert zero_trading_share(sessions[::2], sessions) == pytest.approx(0.5)


def test_zero_trading_share_on_no_calendar_is_undefined() -> None:
    assert zero_trading_share([date(2026, 1, 1)], []) is None
