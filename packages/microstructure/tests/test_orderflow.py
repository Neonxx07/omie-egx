"""Order-flow measures on SYNTHETIC tapes with hand-computed answers.

Every trade and book snapshot in this file is invented for testing. None is
market data. The gate tests use the real source registry.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from microstructure.capability import (
    SOURCES, TRADE_PRICE, TRADE_SIZE, TRADE_TIME, Access, Feature, FeatureUnavailable, Source,
)
from microstructure.orderflow import (
    SYNTHETIC, Aggressor, BookSnapshot, BookTape, MissingAggressor, Trade, TradeTape,
    absorption, cumulative_delta, diagonal_imbalances, exhaustion, footprint,
    point_of_control, value_area, volume_profile,
)

B, S = Aggressor.BUY, Aggressor.SELL
T0 = datetime(2026, 1, 4, 10, 0, 0)   # synthetic clock


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def tape(*rows: tuple[float, float, int, Aggressor | None]) -> TradeTape:
    return TradeTape.synthetic([Trade(at(s), p, n, a) for s, p, n, a in rows], tick=0.01)


# ---------------------------------------------------------------- the gate

def source(name: str) -> Source:
    return next(s for s in SOURCES if s.name == name)


@pytest.mark.parametrize("name", [
    "EGX.news / RapidAPI 'EGX Live'",   # claims trades; unverified
    "EGID licensed feed",               # licence not held
    "EGX BFF price-volume-points",      # permitted, but daily bars only
    "Mubasher Trade Egypt app",         # view only
])
def test_no_registered_source_can_admit_real_trades(name: str) -> None:
    with pytest.raises(FeatureUnavailable):
        TradeTape.from_source(source(name), [], tick=0.01)


def test_an_unverified_claim_never_satisfies_a_feature() -> None:
    """EGX.news lists the trade fields; its access class still keeps it out."""
    claimed = source("EGX.news / RapidAPI 'EGX Live'")
    assert {TRADE_TIME, TRADE_PRICE, TRADE_SIZE} <= claimed.fields
    assert claimed.access is Access.UNVERIFIED


def test_a_permitted_unsided_feed_gives_a_profile_but_no_footprint() -> None:
    feed = Source("hypothetical licensed prints", frozenset({TRADE_TIME, TRADE_PRICE, TRADE_SIZE}),
                  Access.COLLECTABLE, "test")
    t = TradeTape.from_source(feed, [Trade(at(0), 10.00, 5)], tick=0.01)
    assert volume_profile(t) == {10.00: 5} and t.provenance == "hypothetical licensed prints"
    with pytest.raises(MissingAggressor):
        footprint(t, timedelta(minutes=1))
    with pytest.raises(FeatureUnavailable, match="aggressor_side"):
        TradeTape.from_source(feed, [], tick=0.01, feature=Feature.FOOTPRINT)


def test_a_missing_aggressor_is_never_inferred() -> None:
    t = tape((0, 10.00, 5, B), (1, 10.01, 5, None))
    with pytest.raises(MissingAggressor, match="none is inferred"):
        footprint(t, timedelta(minutes=1))


def test_a_price_off_the_tick_grid_is_rejected_not_rounded() -> None:
    with pytest.raises(ValueError, match="tick grid"):
        tape((0, 10.005, 5, B))


# ---------------------------------------------------------------- profile

PROFILE_TAPE = tape(
    (0, 10.00, 100, B), (1, 10.01, 300, S), (2, 10.02, 500, B),
    (3, 10.03, 200, S), (4, 10.04, 50, B),
)


def test_volume_profile_sums_shares_per_price() -> None:
    assert volume_profile(PROFILE_TAPE) == {
        10.00: 100, 10.01: 300, 10.02: 500, 10.03: 200, 10.04: 50}


def test_point_of_control_is_the_heaviest_price() -> None:
    assert point_of_control(volume_profile(PROFILE_TAPE)) == 10.02


def test_point_of_control_tie_goes_to_the_middle_then_the_lower_price() -> None:
    assert point_of_control({10.00: 5, 10.01: 9, 10.02: 1, 10.03: 9, 10.04: 5}) == 10.01
    assert point_of_control({10.00: 9, 10.01: 1, 10.02: 9}) == 10.00


def test_value_area_by_hand() -> None:
    """Total 1,150; 70% = 805. From POC 10.02 (500): below 300 > above 200,
    add 10.01 -> 800; then above 200 > below 100, add 10.03 -> 1,000."""
    assert value_area(volume_profile(PROFILE_TAPE)) == (10.01, 10.03)


def test_full_value_area_spans_the_profile() -> None:
    assert value_area(volume_profile(PROFILE_TAPE), share=1.0) == (10.00, 10.04)


# ---------------------------------------------------------------- footprint

FP_TAPE = tape(
    (5, 10.01, 100, B), (10, 10.00, 40, S), (20, 10.02, 300, B), (30, 10.01, 50, S),
    (65, 10.00, 200, S),
)


def test_footprint_splits_each_price_by_aggressor() -> None:
    first, second = footprint(FP_TAPE, timedelta(minutes=1))
    assert first.start == T0 and second.start == at(60)
    assert first.levels == {10.00: (40, 0), 10.01: (50, 100), 10.02: (0, 300)}
    assert second.levels == {10.00: (200, 0)}
    assert first.provenance == SYNTHETIC


def test_delta_and_cumulative_delta() -> None:
    bars = footprint(FP_TAPE, timedelta(minutes=1))
    assert [b.delta for b in bars] == [310, -200]   # (100+300)-(40+50); -200
    assert cumulative_delta(bars) == [310, 110]
    assert bars[0].volume == 490


def test_diagonal_imbalances_by_hand() -> None:
    """Only 10.02: 300 bought vs 50 sold one tick below (6x >= 3x).
    10.01: 100 vs 40 is 2.5x -- not an imbalance."""
    bar = footprint(FP_TAPE, timedelta(minutes=1))[0]
    found = diagonal_imbalances(bar, tick=0.01, ratio=3.0)
    assert [(i.price, i.side, i.aggressive, i.opposite) for i in found] == [(10.02, B, 300, 50)]


def test_buying_exhaustion_at_the_high() -> None:
    """Buys: 10, 200, 400, 20 by price; 20 at the high <= 10% of 400."""
    t = tape((0, 10.00, 500, S), (1, 10.00, 10, B), (2, 10.01, 100, S), (3, 10.01, 200, B),
             (4, 10.02, 50, S), (5, 10.02, 400, B), (6, 10.03, 20, B))
    bar = footprint(t, timedelta(minutes=1))[0]
    assert exhaustion(bar, fraction=0.1) == [(B, 10.03)]


def test_a_narrow_bar_is_not_judged_for_exhaustion() -> None:
    bar = footprint(tape((0, 10.00, 5, B), (1, 10.01, 1, B)), timedelta(minutes=1))[0]
    assert exhaustion(bar) == []


# ---------------------------------------------------------------- absorption

def book(seconds: float, bid: tuple[float, int], ask: tuple[float, int]) -> BookSnapshot:
    return BookSnapshot(at(seconds), (bid,), (ask,))


def test_absorption_when_a_level_trades_more_than_it_showed_and_holds() -> None:
    """100 shown at 10.05, 250 bought there, best ask still 10.05."""
    trades = tape((2, 10.05, 150, B), (4, 10.05, 100, B))
    depth = BookTape.synthetic([book(0, (10.04, 100), (10.05, 100)),
                                book(10, (10.04, 100), (10.05, 80))])
    [found] = absorption(trades, depth)
    assert (found.price, found.side, found.traded, found.displayed) == (10.05, B, 250, 100)
    assert found.provenance == SYNTHETIC


def test_no_absorption_when_the_level_gave_way() -> None:
    trades = tape((2, 10.05, 250, B))
    depth = BookTape.synthetic([book(0, (10.04, 100), (10.05, 100)),
                                book(10, (10.05, 50), (10.06, 100))])
    assert absorption(trades, depth) == []


def test_no_registered_source_can_admit_real_depth() -> None:
    for name in ("EGID licensed feed", "EGX.news / RapidAPI 'EGX Live'",
                 "EGX BFF market-watch"):
        with pytest.raises(FeatureUnavailable):
            BookTape.from_source(source(name), [])


def test_synthetic_and_real_inputs_never_mix() -> None:
    real_depth = BookTape((), "a licensed feed")   # constructed directly only to test the guard
    with pytest.raises(ValueError, match="cannot be combined"):
        absorption(tape((0, 10.00, 1, B)), real_depth)
