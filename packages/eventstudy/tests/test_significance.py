"""Direct tests of the significance machinery.

These check the properties that actually matter for a test statistic:
**size** (how often it cries wolf when nothing is happening) and **power**
(whether it notices something real). Run against the functions directly
rather than through the engine, so a failure localises to the statistics
rather than to the data plumbing.

A finding worth recording, because it qualifies a claim made elsewhere in
this package: these experiments do **not** show the non-parametric tests
outperforming the t-test. See
``test_the_suite_does_not_demonstrate_nonparametric_superiority`` at the
bottom.
"""

import numpy as np
import pytest

from eventstudy.significance import (
    bootstrap_caar_interval,
    corrado_rank_test,
    generalized_sign_test,
    parametric_t_test,
)

ESTIMATION_LENGTH = 220
WINDOW_LENGTH = 3
N_EVENTS = 20


def make_world(
    effect: float, seed: int, n_events: int = N_EVENTS, fat_tails: bool = False
) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray]]:
    """Returns (CARs, combined AR series per event, estimation ARs per event)."""
    rng = np.random.default_rng(seed)

    def draw(size: int) -> np.ndarray:
        if fat_tails:
            return np.asarray(rng.standard_t(2.5, size=size) * 0.01)
        return np.asarray(rng.normal(0.0, 0.01, size=size))

    combined: list[np.ndarray] = []
    estimation: list[np.ndarray] = []
    cars: list[float] = []
    for _ in range(n_events):
        estimation_ar = draw(ESTIMATION_LENGTH)
        window_ar = draw(WINDOW_LENGTH) + effect / WINDOW_LENGTH
        combined.append(np.concatenate([estimation_ar, window_ar]))
        estimation.append(estimation_ar)
        cars.append(float(window_ar.sum()))
    return np.array(cars), combined, estimation


def rejection_rates(effect: float, reps: int, fat_tails: bool = False, seed0: int = 0) -> dict[str, float]:
    counts = {"parametric_t": 0, "corrado_rank": 0, "generalized_sign": 0}
    for rep in range(reps):
        cars, combined, estimation = make_world(effect, seed=seed0 + rep, fat_tails=fat_tails)
        results = [
            parametric_t_test(cars),
            corrado_rank_test(combined, slice(ESTIMATION_LENGTH, None)),
            generalized_sign_test(cars, estimation),
        ]
        for result in results:
            if result.p_value == result.p_value and result.p_value < 0.05:
                counts[result.name] += 1
    return {name: count / reps for name, count in counts.items()}


# ---- size: how often each test cries wolf ------------------------------


def test_every_test_holds_its_size_under_a_normal_null() -> None:
    """At a 5% threshold with nothing happening, each test should reject
    about 5% of the time. Materially above that means false discoveries;
    materially below means wasted power."""
    rates = rejection_rates(effect=0.0, reps=300)

    for name, rate in rates.items():
        assert 0.0 < rate < 0.12, f"{name} rejected {rate:.1%} of null samples"


def test_every_test_holds_its_size_under_a_fat_tailed_null() -> None:
    """Thin-trading returns are fat-tailed. A test that over-rejects here
    would manufacture findings on exactly the market this project targets."""
    rates = rejection_rates(effect=0.0, reps=300, fat_tails=True, seed0=5000)

    for name, rate in rates.items():
        assert rate < 0.12, f"{name} rejected {rate:.1%} of fat-tailed null samples"


# ---- power: does it notice something real ------------------------------


def test_every_test_detects_a_large_effect() -> None:
    rates = rejection_rates(effect=0.05, reps=200, seed0=9000)

    for name, rate in rates.items():
        assert rate > 0.5, f"{name} detected only {rate:.1%} of a large real effect"


def test_the_suite_does_not_demonstrate_nonparametric_superiority() -> None:
    """An honest limitation, asserted so it cannot be quietly forgotten.

    ``docs/BRIEF.md`` §4 designates the non-parametric tests primary because
    "thin trading makes normality untenable". That is a sound design
    decision, but **these synthetic worlds do not demonstrate it**: the
    idiosyncratic returns here are well behaved enough that the t-test holds
    its size even with fat tails (averaging 20 CARs invokes the central
    limit theorem) and is the more powerful test under normality.

    Demonstrating the advantage would need the pathologies real thin trading
    produces — event-induced variance changes, cross-sectional dependence,
    long runs of zero returns — which this generator does not model. Until
    then the "primary" designation rests on the brief and the literature,
    not on evidence from this suite. See ADR 0027.
    """
    normal = rejection_rates(effect=0.05, reps=150, seed0=21000)
    assert normal["parametric_t"] >= normal["corrado_rank"], (
        "if this ever reverses, the synthetic world has become realistic enough "
        "to demonstrate the non-parametric advantage -- update ADR 0027"
    )


# ---- individual test behaviour ----------------------------------------


def test_generalized_sign_uses_the_estimation_window_as_its_benchmark() -> None:
    """A security positive 70% of the time in normal conditions must not look
    significant merely for continuing to be positive."""
    cars = np.array([0.01] * 14 + [-0.01] * 6)
    biased_estimation = [np.array([0.01] * 7 + [-0.01] * 3) for _ in range(20)]

    against_bias = generalized_sign_test(cars, biased_estimation)
    against_even = generalized_sign_test(cars, [np.array([0.01, -0.01]) for _ in range(20)])

    assert against_bias.p_value > against_even.p_value
    assert "0.700" in against_bias.note


def test_tests_degrade_gracefully_with_too_few_events() -> None:
    single = np.array([0.05])
    for result in (
        parametric_t_test(single),
        corrado_rank_test([np.zeros(10)], slice(5, None)),
        generalized_sign_test(single, [np.zeros(5)]),
    ):
        assert result.p_value != result.p_value, "expected NaN rather than a fabricated p-value"
        assert result.note


def test_bootstrap_interval_widens_with_dispersion() -> None:
    tight = bootstrap_caar_interval(np.full(30, 0.05) + np.linspace(-0.001, 0.001, 30), 500, 0.95, 1)
    loose = bootstrap_caar_interval(np.full(30, 0.05) + np.linspace(-0.10, 0.10, 30), 500, 0.95, 1)

    assert (loose.upper - loose.lower) > (tight.upper - tight.lower)


def test_bootstrap_is_seeded_and_reproducible() -> None:
    cars = np.linspace(-0.02, 0.08, 25)

    first = bootstrap_caar_interval(cars, 500, 0.95, seed=99)
    second = bootstrap_caar_interval(cars, 500, 0.95, seed=99)
    different = bootstrap_caar_interval(cars, 500, 0.95, seed=100)

    assert (first.lower, first.upper) == (second.lower, second.upper)
    assert (first.lower, first.upper) != (different.lower, different.upper)


def test_parametric_test_is_marked_secondary_and_says_why() -> None:
    result = parametric_t_test(np.linspace(-0.01, 0.05, 20))

    assert result.primary is False
    assert "normality" in result.note


@pytest.mark.parametrize("name", ["corrado_rank", "generalized_sign"])
def test_nonparametric_tests_are_marked_primary(name: str) -> None:
    cars, combined, estimation = make_world(0.02, seed=1)
    results = {
        "corrado_rank": corrado_rank_test(combined, slice(ESTIMATION_LENGTH, None)),
        "generalized_sign": generalized_sign_test(cars, estimation),
    }

    assert results[name].primary is True
