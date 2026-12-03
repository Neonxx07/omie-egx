"""Deflated Sharpe Ratio — Bailey & López de Prado (2014).

The problem it solves: a Sharpe ratio computed on the best of many trials is
biased upward, and the bias grows with the number of trials. Run enough
variations of a strategy on the same data and one of them will look
excellent for no reason at all.

The DSR asks a sharper question than "is this Sharpe significantly greater
than zero?". It asks: **given that N strategies were tried, how likely is it
that the best one's Sharpe exceeds what the best of N random strategies
would have produced anyway?**

It also corrects for two things a naive Sharpe t-test ignores: the skewness
and kurtosis of the return series. Negatively skewed, fat-tailed returns —
which is what most strategies that "work" actually have — make a given
Sharpe less impressive, not more.
"""

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy import stats

from core.trials import TrialCount

EULER_MASCHERONI = 0.5772156649015329


@dataclass(frozen=True)
class DeflatedSharpeResult:
    """``probability`` is the DSR: the probability the observed Sharpe is
    genuinely above the benchmark, given how many trials produced it."""

    observed_sharpe: float
    expected_max_sharpe_under_null: float
    probability: float
    n_observations: int
    trials: TrialCount
    skewness: float
    kurtosis: float
    variance_source: str
    """How the cross-trial Sharpe variance was obtained. Stated because the
    fallback is materially less rigorous than the measured version."""

    @property
    def survives(self) -> bool:
        """Conventionally DSR > 0.95. Not a licence to trade — a minimum."""
        return self.probability > 0.95

    def summary(self) -> dict[str, object]:
        return {
            "observed_sharpe": self.observed_sharpe,
            "expected_max_sharpe_under_null": self.expected_max_sharpe_under_null,
            "deflated_sharpe_probability": self.probability,
            "survives_at_0.95": self.survives,
            "n_observations": self.n_observations,
            "skewness": self.skewness,
            "kurtosis": self.kurtosis,
            "variance_source": self.variance_source,
            "trials": self.trials.summary(),
        }


def sharpe_ratio(returns: npt.NDArray[np.float64]) -> float:
    """Non-annualised Sharpe over the observation frequency of ``returns``.

    Deliberately not annualised here: annualising multiplies the estimate
    and its error by the same factor, and doing it silently is how a daily
    Sharpe of 0.05 becomes a headline "0.8".
    """
    if len(returns) < 2:
        return float("nan")
    deviation = float(np.std(returns, ddof=1))
    if deviation < 1e-15:
        return float("nan")
    return float(np.mean(returns)) / deviation


def expected_max_sharpe(n_trials: int, trial_sharpe_std: float) -> float:
    """Expected maximum Sharpe across ``n_trials`` independent random
    strategies, each with Sharpe of standard deviation ``trial_sharpe_std``.

    This is Bailey & López de Prado's benchmark: the Sharpe you would expect
    to see from the *best* of N worthless strategies. A real strategy has to
    beat it, not zero.

    Grows with N — slowly, as the square root of the log — which is exactly
    why quietly running 200 variants and reporting the best is so
    misleading.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be at least 1")
    if n_trials == 1:
        return 0.0

    quantile_a = float(stats.norm.ppf(1.0 - 1.0 / n_trials))
    quantile_b = float(stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
    return trial_sharpe_std * (
        (1.0 - EULER_MASCHERONI) * quantile_a + EULER_MASCHERONI * quantile_b
    )


def deflated_sharpe_ratio(
    returns: npt.NDArray[np.float64],
    trials: TrialCount,
    trial_sharpes: npt.NDArray[np.float64] | None = None,
) -> DeflatedSharpeResult:
    """Deflate the Sharpe of ``returns`` by the search that produced it.

    ``trials`` comes from ``core.trials`` — read from the experiment log.
    There is deliberately no parameter for supplying a trial count directly.

    ``trial_sharpes`` are the Sharpe ratios of the *other* candidates tried,
    when they are available. When they are not, the cross-trial standard
    deviation falls back to the asymptotic standard error of a single Sharpe
    estimate, which is a weaker assumption and is recorded as such in
    ``variance_source``.
    """
    n = len(returns)
    if n < 3:
        raise ValueError("at least 3 return observations are needed to deflate a Sharpe ratio")

    observed = sharpe_ratio(returns)
    if observed != observed:  # NaN
        raise ValueError("Sharpe ratio is undefined for this return series (zero variance)")

    skewness = float(stats.skew(returns, bias=False))
    kurtosis = float(stats.kurtosis(returns, fisher=False, bias=False))

    if trial_sharpes is not None and len(trial_sharpes) >= 2:
        trial_std = float(np.std(trial_sharpes, ddof=1))
        variance_source = f"measured across {len(trial_sharpes)} recorded trial Sharpe ratios"
    else:
        # Asymptotic standard error of a Sharpe estimate under normality.
        trial_std = math.sqrt((1.0 + 0.5 * observed**2) / n)
        variance_source = (
            "fallback: asymptotic standard error of a single Sharpe estimate; no per-trial "
            "Sharpes were recorded in the log, so cross-trial dispersion is assumed rather "
            "than measured"
        )

    benchmark = expected_max_sharpe(trials.effective_trials, trial_std)

    # Bailey & Lopez de Prado's denominator: the standard error of the
    # Sharpe estimate adjusted for skew and excess kurtosis.
    denominator_squared = 1.0 - skewness * observed + ((kurtosis - 1.0) / 4.0) * observed**2
    if denominator_squared <= 0.0:
        # Extreme higher moments can drive this non-positive; the statistic
        # is then undefined rather than merely large.
        raise ValueError(
            "the skew/kurtosis adjustment is non-positive; the Sharpe distribution is too "
            "far from normal for this correction to apply"
        )

    statistic = (observed - benchmark) * math.sqrt(n - 1) / math.sqrt(denominator_squared)
    probability = float(stats.norm.cdf(statistic))

    return DeflatedSharpeResult(
        observed_sharpe=observed,
        expected_max_sharpe_under_null=benchmark,
        probability=probability,
        n_observations=n,
        trials=trials,
        skewness=skewness,
        kurtosis=kurtosis,
        variance_source=variance_source,
    )
