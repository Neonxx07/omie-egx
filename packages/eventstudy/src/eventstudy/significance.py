"""Significance tests for cumulative abnormal returns.

``docs/BRIEF.md`` §4 requires "**both** parametric and non-parametric tests
(rank test, generalized sign test). Thin trading makes normality
untenable."

**The non-parametric results are primary.** On a market where many names
trade infrequently, daily abnormal returns are fat-tailed, skewed, and
contaminated by zero-return days. A t-test on that distribution reports a
precision the data does not have. The parametric test is retained so the
disagreement between them is visible — when the t-test is significant and
the rank test is not, that gap *is* the finding.
"""

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy import stats


@dataclass(frozen=True)
class TestResult:
    """One test's outcome. ``n_observations`` is the number of *events*."""

    name: str
    statistic: float
    p_value: float
    n_observations: int
    primary: bool
    note: str = ""


@dataclass(frozen=True)
class BootstrapInterval:
    lower: float
    upper: float
    level: float
    samples: int


def parametric_t_test(cumulative_returns: npt.NDArray[np.float64]) -> TestResult:
    """Cross-sectional t-test on the mean CAR.

    Assumes CARs are independent across events and approximately normal.
    The independence assumption is reasonable for corporate events at
    different firms on different dates; the normality assumption is the one
    thin trading breaks, which is why this is not the primary test.
    """
    n = len(cumulative_returns)
    if n < 2:
        return TestResult(
            name="parametric_t",
            statistic=float("nan"),
            p_value=float("nan"),
            n_observations=n,
            primary=False,
            note="fewer than 2 events; a t-test is undefined",
        )

    mean = float(np.mean(cumulative_returns))
    standard_deviation = float(np.std(cumulative_returns, ddof=1))
    if standard_deviation < 1e-15:
        return TestResult(
            name="parametric_t",
            statistic=float("nan"),
            p_value=float("nan"),
            n_observations=n,
            primary=False,
            note="zero cross-sectional variance; the statistic is undefined",
        )

    statistic = mean / (standard_deviation / math.sqrt(n))
    p_value = float(2.0 * (1.0 - stats.t.cdf(abs(statistic), df=n - 1)))
    return TestResult(
        name="parametric_t",
        statistic=statistic,
        p_value=p_value,
        n_observations=n,
        primary=False,
        note="assumes normality, which thin trading breaks; treat as secondary",
    )


def corrado_rank_test(
    abnormal_returns: list[npt.NDArray[np.float64]], event_window_slice: slice
) -> TestResult:
    """Corrado (1989) rank test.

    Each event's abnormal returns are ranked **within their own combined
    estimation-plus-event window**, so the test depends only on the ordering
    of returns and not on their distribution. That is what makes it robust
    to the fat tails and skewness of thin-trading data.

    ``abnormal_returns`` holds one array per event, each covering the
    estimation window followed by the event window; ``event_window_slice``
    selects the event-window portion.
    """
    n = len(abnormal_returns)
    if n < 2:
        return TestResult(
            name="corrado_rank",
            statistic=float("nan"),
            p_value=float("nan"),
            n_observations=n,
            primary=True,
            note="fewer than 2 events",
        )

    # Uniform-scaled ranks: K/(L+1) lies in (0,1) with mean 0.5 under the
    # null, whatever the underlying return distribution.
    scaled: list[npt.NDArray[np.float64]] = []
    for series in abnormal_returns:
        length = len(series)
        ranks = stats.rankdata(series)
        scaled.append(np.asarray(ranks / (length + 1.0), dtype=np.float64))

    lengths = {len(series) for series in scaled}
    if len(lengths) != 1:
        return TestResult(
            name="corrado_rank",
            statistic=float("nan"),
            p_value=float("nan"),
            n_observations=n,
            primary=True,
            note="events have unequal window lengths; ranks are not comparable",
        )

    matrix = np.vstack(scaled)
    deviations = matrix - 0.5
    # Standard deviation of the cross-event mean deviation, estimated across
    # the whole window (estimation + event), which is the null distribution.
    per_day_mean = deviations.mean(axis=0)
    sigma = float(np.sqrt(np.mean(per_day_mean**2)))
    if sigma < 1e-15:
        return TestResult(
            name="corrado_rank",
            statistic=float("nan"),
            p_value=float("nan"),
            n_observations=n,
            primary=True,
            note="degenerate rank distribution",
        )

    event_means = per_day_mean[event_window_slice]
    window_length = len(event_means)
    statistic = float(np.sum(event_means) / (math.sqrt(window_length) * sigma))
    p_value = float(2.0 * (1.0 - stats.norm.cdf(abs(statistic))))

    return TestResult(
        name="corrado_rank",
        statistic=statistic,
        p_value=p_value,
        n_observations=n,
        primary=True,
        note="distribution-free; primary test under thin trading",
    )


def generalized_sign_test(
    cumulative_returns: npt.NDArray[np.float64],
    estimation_abnormal_returns: list[npt.NDArray[np.float64]],
) -> TestResult:
    """Cowan (1992) generalized sign test.

    Compares how many events had a positive CAR against the proportion of
    positive abnormal returns during the **estimation** windows — rather
    than against a naive 0.5. That matters: a security whose abnormal
    returns are positive 55% of the time in normal conditions would look
    significant against 0.5 for no reason at all.
    """
    n = len(cumulative_returns)
    if n < 2:
        return TestResult(
            name="generalized_sign",
            statistic=float("nan"),
            p_value=float("nan"),
            n_observations=n,
            primary=True,
            note="fewer than 2 events",
        )

    all_estimation = np.concatenate(estimation_abnormal_returns) if estimation_abnormal_returns else np.array([])
    if all_estimation.size == 0:
        proportion = 0.5
        basis = "no estimation-window data; fell back to 0.5"
    else:
        proportion = float(np.mean(all_estimation > 0.0))
        basis = "benchmarked against estimation-window positive rate"

    # Guard the variance term: a degenerate proportion makes the normal
    # approximation meaningless rather than merely imprecise.
    proportion = min(max(proportion, 1e-6), 1 - 1e-6)

    positives = int(np.sum(cumulative_returns > 0.0))
    expected = n * proportion
    variance = n * proportion * (1.0 - proportion)
    statistic = (positives - expected) / math.sqrt(variance)
    p_value = float(2.0 * (1.0 - stats.norm.cdf(abs(statistic))))

    return TestResult(
        name="generalized_sign",
        statistic=float(statistic),
        p_value=p_value,
        n_observations=n,
        primary=True,
        note=f"distribution-free; {basis} (p0={proportion:.3f})",
    )


def bootstrap_caar_interval(
    cumulative_returns: npt.NDArray[np.float64],
    samples: int,
    confidence_level: float,
    seed: int,
) -> BootstrapInterval:
    """Percentile bootstrap over **events**, resampled with replacement.

    Resampling events rather than days preserves whatever within-event
    dependence exists across the window, which is the dependence structure
    that would otherwise inflate confidence.

    Seeded, so a published interval is reproducible; an interval that moves
    between runs cannot be cited.
    """
    n = len(cumulative_returns)
    if n < 2:
        value = float(cumulative_returns[0]) if n == 1 else float("nan")
        return BootstrapInterval(lower=value, upper=value, level=confidence_level, samples=0)

    generator = np.random.default_rng(seed)
    draws = generator.integers(0, n, size=(samples, n))
    means = cumulative_returns[draws].mean(axis=1)

    tail = (1.0 - confidence_level) / 2.0
    lower = float(np.quantile(means, tail))
    upper = float(np.quantile(means, 1.0 - tail))
    return BootstrapInterval(lower=lower, upper=upper, level=confidence_level, samples=samples)
