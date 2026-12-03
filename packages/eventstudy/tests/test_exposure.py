"""Exposure statistics on SYNTHETIC markets with planted answers (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from eventstudy.exposure import (
    WindowSpec, carry_prices, event_car, fisher_combine, log_returns, placebo_p,
    spearman_permutation,
)

N = 1200


def world(exposures: list[float], events: list[int], seed: int = 3, beta: float = 1.2):
    """Market noise; each security = beta·market + noise + exposure·shock on events."""
    rng = np.random.default_rng(seed)
    mkt = rng.normal(0, 0.01, N)
    mkt[0] = np.nan
    shock = np.zeros(N)
    shock[events] = 0.10
    secs = []
    for e in exposures:
        r = beta * mkt + rng.normal(0, 0.005, N) + e * shock
        r[0] = np.nan
        secs.append(r)
    return mkt, secs


def test_carry_prices_respects_the_staleness_limit() -> None:
    cal = [date(2026, 1, 1) + timedelta(days=i) for i in range(7)]
    p = carry_prices(cal, {cal[0]: 10.0, cal[5]: 11.0}, max_stale=2)
    assert list(np.isnan(p)) == [False, False, False, True, True, False, False]


def test_log_returns_leave_gaps_missing() -> None:
    r = log_returns(np.array([10.0, 11.0, np.nan, 12.1]))
    assert np.isnan(r[0]) and r[1] == pytest.approx(np.log(1.1)) and np.isnan(r[2]) and np.isnan(r[3])


def test_a_planted_reaction_is_recovered_and_beta_is_estimated() -> None:
    mkt, (sec,) = world([0.5], [600])
    car = event_car(sec, mkt, 600)
    assert car.excluded is None and car.beta == pytest.approx(1.2, abs=0.1)
    assert car.reaction == pytest.approx(0.05, abs=0.03)       # 0.5 x 0.10 shock
    assert car.pre == pytest.approx(0.0, abs=0.03)


def test_short_history_is_excluded_with_a_reason() -> None:
    mkt, (sec,) = world([0.0], [600])
    sec[300:600] = np.nan
    car = event_car(sec, mkt, 600)
    assert car.reaction is None and "below 100" in (car.excluded or "")


def test_an_event_at_the_edge_is_excluded() -> None:
    mkt, (sec,) = world([0.0], [100])
    assert event_car(sec, mkt, 100).excluded == "event too close to the edge of the data"


def test_a_missing_price_inside_the_window_excludes_rather_than_fills() -> None:
    mkt, (sec,) = world([0.3], [600])
    sec[602] = np.nan
    assert event_car(sec, mkt, 600).reaction is None


def test_windows_must_not_overlap_estimation() -> None:
    with pytest.raises(ValueError):
        WindowSpec(estimation=(-250, -3))


def test_persistent_exposures_rank_alike_across_disjoint_events() -> None:
    """Exposures fixed per company; early and late events agree in rank."""
    exposures = list(np.linspace(-0.6, 0.6, 20))
    early, late = [400, 700], [900, 1000, 1100]
    mkt, secs = world(exposures, early + late, seed=11)
    def mean_car(sec, ts):
        return float(np.mean([event_car(sec, mkt, t).reaction for t in ts]))
    rho, p, n = spearman_permutation([mean_car(s, early) for s in secs],
                                     [mean_car(s, late) for s in secs], permutations=2000)
    assert n == 20 and rho > 0.8 and p < 0.01


def test_no_exposure_gives_no_persistence() -> None:
    mkt, secs = world([0.0] * 20, [400, 700, 900, 1000, 1100], seed=5)
    early = [event_car(s, mkt, 400).reaction for s in secs]
    late = [event_car(s, mkt, 1000).reaction for s in secs]
    _, p, _ = spearman_permutation(early, late, permutations=2000)
    assert p > 0.01


def test_placebo_p_is_never_zero_and_counts_ties() -> None:
    assert placebo_p(5.0, [1.0, 2.0, 3.0]) == pytest.approx(1 / 4)
    assert placebo_p(2.0, [1.0, 2.0, 3.0]) == pytest.approx(3 / 4)
    assert placebo_p(-3.0, [1.0, -3.5, 2.0], two_sided=True) == pytest.approx(2 / 4)


def test_fisher_combination_matches_the_chi_square() -> None:
    assert fisher_combine([1.0, 1.0]) == pytest.approx(1.0)
    assert fisher_combine([0.05]) == pytest.approx(0.05)
    assert fisher_combine([0.01, 0.01, 0.01]) < 0.001


def test_a_quarantined_session_in_the_reaction_window_excludes_the_event() -> None:
    mkt, (sec,) = world([0.3], [600])
    car = event_car(sec, mkt, 600, blocked=frozenset({602}))
    assert car.reaction is None
    assert car.excluded == "corporate action or data break in the reaction window"
    assert car.pre is not None, "the pre-event window is unaffected"


def test_a_quarantined_session_in_estimation_is_dropped_not_fatal() -> None:
    """A synthetic −80% jump inside estimation would wreck beta; blocking it restores it."""
    mkt, (sec,) = world([0.0], [600])
    sec[450] = -1.6
    clean = event_car(sec, mkt, 600, blocked=frozenset({450}))
    assert clean.excluded is None and clean.beta == pytest.approx(1.2, abs=0.1)
    assert clean.n_estimation == event_car(sec, mkt, 600).n_estimation - 1


def test_blocking_never_mutates_the_callers_array() -> None:
    mkt, (sec,) = world([0.0], [600])
    before = sec.copy()
    event_car(sec, mkt, 600, blocked=frozenset({450, 602}))
    assert np.array_equal(before, sec, equal_nan=True)
