"""The Harvey-Liu-Zhu hurdle, and one surface that applies every correction.

``assess_significance`` is the intended entry point. It reads the trial
count from the experiment log itself, so a significance claim cannot be made
without one — and cannot be made with an understated one.
"""

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy import stats

from core.store import BitemporalStore
from core.trials import TrialCount, trial_count
from inference.deflated_sharpe import DeflatedSharpeResult, deflated_sharpe_ratio

#: Harvey, Liu & Zhu (2016), "...and the Cross-Section of Expected Returns".
#: See ADR 0028 for why 3.0 rather than the conventional 2.0.
HLZ_T_HURDLE = 3.0

#: The conventional threshold, kept only to report the gap between them.
CONVENTIONAL_T_HURDLE = 2.0


@dataclass(frozen=True)
class HurdleResult:
    t_statistic: float
    hurdle: float
    clears_hurdle: bool
    clears_conventional: bool
    implied_p_value: float

    def summary(self) -> dict[str, object]:
        return {
            "t_statistic": self.t_statistic,
            "hurdle": self.hurdle,
            "clears_hlz_hurdle": self.clears_hurdle,
            "clears_conventional_2.0": self.clears_conventional,
            "implied_two_sided_p": self.implied_p_value,
            "rationale": "Harvey, Liu & Zhu (2016); see ADR 0028",
        }


def apply_hlz_hurdle(t_statistic: float, hurdle: float = HLZ_T_HURDLE) -> HurdleResult:
    """Judge a t-statistic against the HLZ hurdle rather than t > 2.

    A result clearing 2.0 but not 3.0 is reported as **not clearing** —
    with the gap visible, because that band is precisely where the published
    factor literature's false discoveries live.
    """
    magnitude = abs(t_statistic)
    return HurdleResult(
        t_statistic=t_statistic,
        hurdle=hurdle,
        clears_hurdle=magnitude > hurdle,
        clears_conventional=magnitude > CONVENTIONAL_T_HURDLE,
        implied_p_value=float(2.0 * (1.0 - stats.norm.cdf(magnitude))),
    )


@dataclass(frozen=True)
class SignificanceAssessment:
    """Everything needed to judge a claim, with the search that produced it.

    ``docs/BRIEF.md`` §1 requires ``n_observations`` on every statistical
    output so a result built on 12 observations is distinguishable from one
    built on 400. This adds the second question that matters just as much:
    how many times did someone look?
    """

    model_id: str
    trials: TrialCount
    n_observations: int
    deflated_sharpe: DeflatedSharpeResult | None
    hurdle: HurdleResult | None
    verdict: str

    def summary(self) -> dict[str, object]:
        return {
            "model_id": self.model_id,
            "n_observations": self.n_observations,
            "trials": self.trials.summary(),
            "deflated_sharpe": self.deflated_sharpe.summary() if self.deflated_sharpe else None,
            "hurdle": self.hurdle.summary() if self.hurdle else None,
            "verdict": self.verdict,
        }


def assess_significance(
    store: BitemporalStore,
    model_id: str,
    returns: npt.NDArray[np.float64] | None = None,
    t_statistic: float | None = None,
    trial_sharpes: npt.NDArray[np.float64] | None = None,
) -> SignificanceAssessment:
    """Assess a claim, reading the trial count from the log.

    There is **no** ``n_trials`` parameter, by design. The count comes from
    ``core.trials.trial_count`` and nowhere else, so a researcher cannot
    understate the search behind their own result — they never supply it.

    Supply a return series to get a Deflated Sharpe, a t-statistic to get
    the HLZ hurdle, or both.
    """
    trials = trial_count(store, model_id)

    deflated = None
    if returns is not None and len(returns) >= 3:
        deflated = deflated_sharpe_ratio(returns, trials, trial_sharpes)

    hurdle = apply_hlz_hurdle(t_statistic) if t_statistic is not None else None

    n_observations = len(returns) if returns is not None else 0
    return SignificanceAssessment(
        model_id=model_id,
        trials=trials,
        n_observations=n_observations,
        deflated_sharpe=deflated,
        hurdle=hurdle,
        verdict=_verdict(trials, deflated, hurdle),
    )


def _verdict(
    trials: TrialCount,
    deflated: DeflatedSharpeResult | None,
    hurdle: HurdleResult | None,
) -> str:
    """Plain language, phrased as evidence rather than instruction.

    Never recommends an action — ``RESEARCH_ETHICS.md`` §2 — and never
    reports a pass without the trial count that qualifies it.
    """
    failures: list[str] = []
    if deflated is not None and not deflated.survives:
        failures.append(
            f"the Deflated Sharpe probability is {deflated.probability:.2f}, below 0.95, "
            f"after accounting for {trials.effective_trials} trial(s)"
        )
    if hurdle is not None and not hurdle.clears_hurdle:
        near_miss = " (it clears the conventional 2.0, which is the band where the published "
        near_miss += "factor literature's false discoveries concentrate)" if hurdle.clears_conventional else ""
        failures.append(
            f"the t-statistic of {hurdle.t_statistic:.2f} does not clear the "
            f"{hurdle.hurdle} hurdle{near_miss}"
        )

    if failures:
        return "Does not survive multiple-testing correction: " + "; ".join(failures) + "."
    if deflated is None and hurdle is None:
        return (
            f"No significance claim was assessed. {trials.effective_trials} trial(s) are on "
            "record for this model."
        )
    return (
        f"Survives the corrections applied, on {trials.effective_trials} recorded trial(s). "
        "That is a minimum standard, not evidence of an exploitable effect."
    )
