"""The corrections must actually change conclusions.

A correction that never rejects anything is decoration. The central test
here is the one the specification demands: **a result that passes at trial
count 1 must fail at trial count 200** — and the trial count must come from
the log, not from the test handing one over.
"""

from datetime import datetime, timedelta

import numpy as np
import pytest

from core.domain import ExperimentRun, RunKind
from core.store import BitemporalStore
from core.trials import TrialLedger, trial_count
from inference import (
    HLZ_T_HURDLE,
    apply_hlz_hurdle,
    assess_significance,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    probability_of_backtest_overfitting,
    sharpe_ratio,
)

MODEL = "strategy.momentum_12_1"


def log_runs(store: BitemporalStore, model_id: str, count: int, kind: RunKind = RunKind.RESEARCH) -> None:
    base = datetime(2026, 1, 1)
    for i in range(count):
        store.log_run(
            ExperimentRun(
                run_id=f"{model_id}-{kind.value}-{i}",
                timestamp=base + timedelta(minutes=i),
                model_id=model_id,
                parameters={"variant": i},
                git_sha="deadbeef",
                result={"sharpe": 0.05},
                kind=kind,
            )
        )


def good_returns(seed: int = 3, n: int = 750, edge: float = 0.0007) -> np.ndarray:
    """A return series with a genuine but modest edge -- the realistic case,
    not an implausibly strong one."""
    rng = np.random.default_rng(seed)
    return np.asarray(rng.normal(edge, 0.01, size=n))


# ---- the headline requirement ------------------------------------------


def test_a_result_that_passes_at_one_trial_fails_at_two_hundred() -> None:
    """The requirement, stated directly. Same data, same Sharpe -- only the
    number of trials recorded in the log differs."""
    returns = good_returns()

    lonely = BitemporalStore()
    log_runs(lonely, MODEL, 1)
    single = deflated_sharpe_ratio(returns, trial_count(lonely, MODEL))

    searched = BitemporalStore()
    log_runs(searched, MODEL, 200)
    many = deflated_sharpe_ratio(returns, trial_count(searched, MODEL))

    assert single.survives, f"DSR at 1 trial was {single.probability:.3f}; expected > 0.95"
    assert not many.survives, f"DSR at 200 trials was {many.probability:.3f}; expected <= 0.95"
    assert many.probability < single.probability
    assert many.expected_max_sharpe_under_null > single.expected_max_sharpe_under_null


def test_the_benchmark_sharpe_grows_with_the_number_of_trials() -> None:
    """The mechanism behind the bite: the best of N worthless strategies
    looks better the larger N is."""
    std = 0.05
    benchmarks = [expected_max_sharpe(n, std) for n in (1, 10, 100, 1000)]

    assert benchmarks[0] == 0.0
    assert benchmarks == sorted(benchmarks)
    assert benchmarks[-1] > benchmarks[1]


def test_deflation_is_monotone_in_the_trial_count() -> None:
    returns = good_returns()
    probabilities = []
    for count in (1, 5, 25, 100, 400):
        store = BitemporalStore()
        log_runs(store, MODEL, count)
        probabilities.append(deflated_sharpe_ratio(returns, trial_count(store, MODEL)).probability)

    assert probabilities == sorted(probabilities, reverse=True)


# ---- the trial count is not the caller's to choose ---------------------


def test_no_public_entry_point_accepts_a_trial_count() -> None:
    """The structural guarantee. If a caller could pass this number, they
    would eventually pass a small one."""
    import inspect

    for function in (assess_significance, deflated_sharpe_ratio, trial_count):
        parameters = set(inspect.signature(function).parameters)
        assert not parameters & {"n_trials", "trials_count", "num_trials", "trial_count"}, (
            f"{function.__name__} exposes a caller-supplied trial count"
        )


def test_assess_significance_reads_the_count_from_the_log() -> None:
    store = BitemporalStore()
    log_runs(store, MODEL, 37)

    assessment = assess_significance(store, MODEL, returns=good_returns())

    assert assessment.trials.trials_for_model == 37
    assert assessment.trials.summary()["source"].startswith("derived from the immutable")


def test_ingestion_runs_do_not_inflate_the_trial_count() -> None:
    """Refreshing prices is not a hypothesis test. If it counted, the number
    would be meaningless and researchers would rightly ignore it."""
    store = BitemporalStore()
    log_runs(store, MODEL, 5)
    log_runs(store, "egx.eodhd_price_adapter", 500, kind=RunKind.INGESTION)

    counted = trial_count(store, MODEL)

    assert counted.trials_for_model == 5
    assert counted.ingestion_runs == 500
    assert counted.research_trials_total == 5


def test_renaming_a_model_is_visible_in_the_broader_count() -> None:
    """Resetting a model's own count by renaming it is the obvious way to
    game the first number. The total across research models is reported
    beside it so a reviewer can see the gap."""
    store = BitemporalStore()
    log_runs(store, "strategy.momentum_v1", 80)
    log_runs(store, "strategy.momentum_v2", 1)

    fresh_name = trial_count(store, "strategy.momentum_v2")

    assert fresh_name.trials_for_model == 1
    assert fresh_name.research_trials_total == 81
    assert fresh_name.distinct_research_models == 2


def test_an_unclassified_run_counts_as_a_trial() -> None:
    """The default errs toward over-counting. A run that vanishes from the
    trial count is worse than one that inflates it."""
    store = BitemporalStore()
    store.log_run(
        ExperimentRun(
            run_id="unclassified",
            timestamp=datetime(2026, 1, 1),
            model_id=MODEL,
            parameters={},
            git_sha="x",
            result={},
        )
    )

    assert trial_count(store, MODEL).trials_for_model == 1


def test_the_ledger_offers_no_way_to_remove_a_run() -> None:
    """A trial count that can be edited after the fact is not a trial count."""
    store = BitemporalStore()
    log_runs(store, MODEL, 3)
    ledger = TrialLedger(store)

    public = {name for name in dir(ledger) if not name.startswith("_")}

    assert not public & {"delete", "remove", "exclude", "filter", "reset", "clear"}


# ---- Harvey-Liu-Zhu hurdle ---------------------------------------------


def test_the_hurdle_is_three_not_two() -> None:
    assert HLZ_T_HURDLE == 3.0


def test_a_t_of_2_5_clears_the_conventional_bar_but_not_the_hlz_hurdle() -> None:
    """This band is exactly where the published factor literature's false
    discoveries concentrate, so the distinction is reported, not smoothed
    over."""
    result = apply_hlz_hurdle(2.5)

    assert result.clears_conventional is True
    assert result.clears_hurdle is False


@pytest.mark.parametrize("t_stat", [3.5, -3.5])
def test_the_hurdle_is_two_sided(t_stat: float) -> None:
    assert apply_hlz_hurdle(t_stat).clears_hurdle is True


def test_verdict_names_the_trial_count_and_never_recommends_an_action() -> None:
    store = BitemporalStore()
    log_runs(store, MODEL, 200)

    assessment = assess_significance(store, MODEL, returns=good_returns(), t_statistic=2.4)

    assert "Does not survive" in assessment.verdict
    assert "200" in assessment.verdict or "200" in str(assessment.trials.summary())
    for forbidden in ("buy", "sell", "should trade", "recommend"):
        assert forbidden not in assessment.verdict.lower()


# ---- PBO / CSCV --------------------------------------------------------


def test_pbo_is_high_when_every_strategy_is_pure_noise() -> None:
    """With nothing to find, the in-sample winner should be a coin flip
    out-of-sample -- PBO near 0.5."""
    rng = np.random.default_rng(5)
    noise = rng.normal(0.0, 0.01, size=(512, 12))

    result = probability_of_backtest_overfitting(noise, n_splits=10)

    assert result.probability_of_overfitting > 0.3
    assert result.n_strategies == 12


def test_pbo_is_low_when_one_strategy_genuinely_dominates() -> None:
    """A real, persistent edge should survive being selected in-sample."""
    rng = np.random.default_rng(6)
    matrix = rng.normal(0.0, 0.01, size=(512, 12))
    matrix[:, 3] += 0.004  # a genuine, stable edge in one column

    result = probability_of_backtest_overfitting(matrix, n_splits=10)

    assert result.probability_of_overfitting < 0.1
    assert result.median_logit > 0.0


def test_pbo_requires_more_than_one_candidate() -> None:
    """With one candidate there is no selection step, so there is nothing to
    overfit -- the question is meaningless rather than merely unanswerable."""
    rng = np.random.default_rng(7)

    with pytest.raises(ValueError, match="at least 2 candidate"):
        probability_of_backtest_overfitting(rng.normal(size=(256, 1)), n_splits=8)


def test_pbo_rejects_an_odd_split_count() -> None:
    rng = np.random.default_rng(8)

    with pytest.raises(ValueError, match="even"):
        probability_of_backtest_overfitting(rng.normal(size=(256, 4)), n_splits=7)


# ---- Sharpe mechanics --------------------------------------------------


def test_sharpe_is_not_silently_annualised() -> None:
    """Annualising quietly is how a daily Sharpe of 0.05 becomes a headline
    0.8. Asserted as an exact identity rather than a plausible range: the
    claim is that no scaling factor is applied at all."""
    rng = np.random.default_rng(21)
    returns = rng.normal(0.0005, 0.01, size=500)

    value = sharpe_ratio(returns)
    unscaled = float(np.mean(returns)) / float(np.std(returns, ddof=1))

    assert value == pytest.approx(unscaled, rel=1e-12)
    # Explicitly not the annualised figure a reader might assume.
    assert value != pytest.approx(unscaled * np.sqrt(252), rel=1e-6)


def test_negative_skew_and_fat_tails_reduce_the_deflated_sharpe() -> None:
    """The higher-moment correction: the same mean and variance is less
    impressive when the returns are negatively skewed."""
    rng = np.random.default_rng(9)
    symmetric = rng.normal(0.0007, 0.01, size=750)
    skewed = -np.asarray(rng.gamma(shape=2.0, scale=0.007, size=750))
    skewed = skewed - skewed.mean() + 0.0007
    skewed = skewed / skewed.std() * 0.01

    store = BitemporalStore()
    log_runs(store, MODEL, 10)
    counted = trial_count(store, MODEL)

    plain = deflated_sharpe_ratio(symmetric, counted)
    negative = deflated_sharpe_ratio(skewed, counted)

    assert negative.skewness < plain.skewness
    assert negative.probability < plain.probability


def test_variance_source_is_stated_when_it_falls_back() -> None:
    """The fallback is materially weaker than measured cross-trial variance,
    so it says so rather than presenting both as equivalent."""
    store = BitemporalStore()
    log_runs(store, MODEL, 20)

    without = deflated_sharpe_ratio(good_returns(), trial_count(store, MODEL))
    with_measured = deflated_sharpe_ratio(
        good_returns(), trial_count(store, MODEL), trial_sharpes=np.linspace(-0.05, 0.09, 20)
    )

    assert "fallback" in without.variance_source
    assert "measured across 20" in with_measured.variance_source
