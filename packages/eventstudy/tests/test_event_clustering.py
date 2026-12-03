"""Event clustering during a market trend: the mean-adjusted failure mode.

The mean-adjusted specification (``AR = R_it − mean(R_i)``) is tempting
because it needs no benchmark, and this project has no EGX index (ADR 0030).
It is also **wrong in exactly the situation EGX presents**, and these tests
pin that so nobody reaches for it as the answer to the missing index.

The mechanism, stated once:

- Mean-adjustment subtracts a constant. It removes **no market movement.**
- When events are spread across calendar time, each one's market component
  is a different draw, and averaging across events cancels them.
- When events **cluster** — earnings season, a regulatory deadline, a
  sector-wide announcement — every event sees the *same* market movement.
  It is common, not independent, so averaging does not cancel it. It
  accumulates in the CAAR.

The result is a significant CAAR where the true stock-specific effect is
exactly zero. Not a small bias: measured below at 11–26% "abnormal" return
against a true effect of nothing.
"""

import numpy as np
import pytest

from eventstudy.engine import run_event_study
from eventstudy.events import BetaMethod, EventStudyConfig
from synthetic import BENCHMARK, SyntheticMarket

#: A market that is flat through the estimation window and then trends
#: steadily through the event window. The separation is deliberate: the
#: estimation-window mean carries no drift, so whatever a specification
#: fails to remove during the event window arrives undiluted.
DRIFT_FROM_OFFSET = 310
DRIFT_PER_DAY = 0.004
BETA = 1.2

MEAN_ADJUSTED = EventStudyConfig(beta_method=BetaMethod.MEAN_ADJUSTED)
MARKET_ADJUSTED = EventStudyConfig(beta_method=BetaMethod.DIMSON)


def clustered_world(seed: int = 5) -> SyntheticMarket:
    """25 events, all on the same trading day, during a market trend, with
    a true stock-specific effect of **zero**."""
    return SyntheticMarket(
        planted_effect=0.0,
        n_securities=25,
        beta=BETA,
        market_drift_from_offset=DRIFT_FROM_OFFSET,
        market_drift_per_day=DRIFT_PER_DAY,
        seed=seed,
    )


def realized_market_move(world: SyntheticMarket, config: EventStudyConfig) -> float:
    """The market's cumulative return across the event window as it actually
    turned out — which is what accumulates, not the drift that was intended."""
    anchor = world.days.index(world.event_day)
    return float(world.market_returns[anchor + config.event_start : anchor + config.event_end + 1].sum())


# ---- the headline failure ---------------------------------------------


def test_mean_adjusted_reports_a_significant_caar_where_the_true_effect_is_zero() -> None:
    """**The headline limitation of the mean-adjusted specification.**

    Same world, same events, true stock-specific effect zero. Mean
    adjustment reports a large CAAR whose interval excludes zero and which
    the significance tests confirm. Every part of that is a false positive.
    """
    world = clustered_world()
    result = run_event_study(world.store(), world.events(), BENCHMARK, world.days[-1], MEAN_ADJUSTED)

    assert result.caar > 0.05, f"expected a large false CAAR, got {result.caar:+.4f}"
    assert result.interval.lower > 0.0, (
        "the bootstrap interval excludes zero — the study is confident about nothing"
    )

    by_name = {t.name: t for t in result.tests}
    assert by_name["generalized_sign"].p_value < 0.01
    assert by_name["parametric_t"].p_value < 0.01


def test_market_adjusted_reports_no_effect_on_the_same_world() -> None:
    """The control. Identical data; the only change is that the
    specification removes the market. The false positive disappears."""
    world = clustered_world()
    result = run_event_study(world.store(), world.events(), BENCHMARK, world.days[-1], MARKET_ADJUSTED)

    assert abs(result.caar) < 0.05
    assert result.interval.lower < 0.0 < result.interval.upper, (
        "with no true effect the interval should straddle zero"
    )
    for test in result.tests:
        assert test.p_value > 0.01, f"{test.name} fired on a world with no effect"


def test_the_two_specifications_disagree_by_the_market_move() -> None:
    """Side by side, which is how the limitation should be read: the gap
    between them is not noise, it is the market."""
    world = clustered_world()
    store = world.store()
    events = world.events()

    mean_adjusted = run_event_study(store, events, BENCHMARK, world.days[-1], MEAN_ADJUSTED)
    market_adjusted = run_event_study(store, events, BENCHMARK, world.days[-1], MARKET_ADJUSTED)

    gap = mean_adjusted.caar - market_adjusted.caar
    assert gap == pytest.approx(BETA * realized_market_move(world, MEAN_ADJUSTED), rel=0.35)


# ---- the mechanism ----------------------------------------------------


@pytest.mark.parametrize("seed", [5, 11, 23, 29])
def test_the_false_caar_equals_beta_times_the_realized_market_move(seed: int) -> None:
    """The mechanism, as an identity rather than an anecdote.

    Under clustering, mean-adjusted CAAR ≈ β × (market return over the event
    window). It is not measuring the securities at all — it is measuring the
    market, scaled by beta. Holding across seeds is what makes this a
    mechanism rather than one unlucky draw.
    """
    world = clustered_world(seed=seed)
    result = run_event_study(world.store(), world.events(), BENCHMARK, world.days[-1], MEAN_ADJUSTED)

    expected = BETA * realized_market_move(world, MEAN_ADJUSTED)
    assert result.caar == pytest.approx(expected, rel=0.25)


def test_mean_adjusted_caar_tracks_the_market_while_market_adjusted_does_not() -> None:
    """Across worlds, the mean-adjusted CAAR swings with whatever the market
    happened to do; the market-adjusted CAAR stays near zero.

    Dispersion is the tell. A specification whose answer moves with the
    benchmark is reporting the benchmark.
    """
    mean_caars: list[float] = []
    market_caars: list[float] = []
    market_moves: list[float] = []

    for seed in (5, 11, 17, 23, 29):
        world = clustered_world(seed=seed)
        store = world.store()
        events = world.events()
        mean_caars.append(run_event_study(store, events, BENCHMARK, world.days[-1], MEAN_ADJUSTED).caar)
        market_caars.append(
            run_event_study(store, events, BENCHMARK, world.days[-1], MARKET_ADJUSTED).caar
        )
        market_moves.append(realized_market_move(world, MEAN_ADJUSTED))

    assert np.std(mean_caars) > 3 * np.std(market_caars)
    correlation = float(np.corrcoef(mean_caars, market_moves)[0, 1])
    assert correlation > 0.95, f"mean-adjusted CAAR tracks the market (r={correlation:.3f})"
    assert max(abs(c) for c in market_caars) < 0.05


def test_a_small_market_move_produces_no_false_positive() -> None:
    """Consistency check on the mechanism: the false CAAR is proportional to
    the market move, so a window where the market barely moved yields no
    false finding. If this failed, the effect would be coming from somewhere
    other than the market."""
    world = clustered_world(seed=17)  # realized market move ~2%
    result = run_event_study(world.store(), world.events(), BENCHMARK, world.days[-1], MEAN_ADJUSTED)

    assert abs(realized_market_move(world, MEAN_ADJUSTED)) < 0.05
    assert abs(result.caar) < 0.05
    assert {t.name: t.p_value for t in result.tests}["parametric_t"] > 0.05


# ---- which tests survive it --------------------------------------------


def test_the_rank_test_resists_clustering_better_than_sign_or_t() -> None:
    """The first evidence in this suite that a non-parametric test actually
    outperforms the t-test — and it is narrower than "non-parametric wins".

    Under clustering with a true effect of zero, all three tests
    false-positive far above their nominal 5%. But Corrado's rank test fires
    materially less often than the generalized sign test or the t-test.

    The mechanism is the bounded transformation: ranks are confined to their
    own window, so a common drift can elevate them but cannot run away. The
    sign test merely counts positive CARs, and a common drift makes nearly
    all of them positive; the t-test divides by a cross-sectional standard
    deviation that a common shift leaves small. Both are unbounded in the
    direction that hurts.

    Note that the sign test is *also* non-parametric and fails as badly as
    the t-test — so the honest claim is about the rank test specifically,
    not about non-parametric tests as a class. ADR 0027's qualification is
    updated accordingly.
    """
    fired = {"corrado_rank": 0, "generalized_sign": 0, "parametric_t": 0}
    seeds = (5, 11, 17, 23, 29)

    for seed in seeds:
        world = clustered_world(seed=seed)
        result = run_event_study(
            world.store(), world.events(), BENCHMARK, world.days[-1], MEAN_ADJUSTED
        )
        for test in result.tests:
            if test.p_value < 0.05:
                fired[test.name] += 1

    assert fired["corrado_rank"] < fired["generalized_sign"]
    assert fired["corrado_rank"] < fired["parametric_t"]
    # All three are still badly broken: this is a difference of degree, and
    # none of them makes the specification safe under clustering.
    assert fired["corrado_rank"] >= 2, "the rank test is more resistant, not immune"


# ---- why this matters for EGX specifically -----------------------------


def test_the_specification_still_requires_a_benchmark_so_it_solves_nothing() -> None:
    """The trap closed from the other side.

    Mean adjustment looks like the answer to "we have no EGX index"
    (ADR 0030). It is not — the engine still derives its trading-day grid
    from the benchmark's own bars, so a study cannot be run without one
    anyway. It removes the market from the *model* while still needing it
    for the *calendar*: all of the exposure, none of the correction.
    """
    from eventstudy.engine import NoUsableEvents
    from core.store import BitemporalStore
    from core.types import EntityRef

    world = clustered_world()
    store = BitemporalStore()
    # Securities only; no benchmark bars at all.
    from synthetic import make_bar

    for security in world.securities:
        prices = world.security_prices[security.ticker]
        store.seed_bars(
            [make_bar(security, day, float(prices[i])) for i, day in enumerate(world.days)]
        )

    with pytest.raises(NoUsableEvents, match="no usable bars"):
        run_event_study(
            store, world.events(), EntityRef(ticker="EGX30", venue="EGX"), world.days[-1], MEAN_ADJUSTED
        )
