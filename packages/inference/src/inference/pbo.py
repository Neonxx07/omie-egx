"""Probability of Backtest Overfitting via CSCV — Bailey et al. (2017).

Combinatorially Symmetric Cross-Validation asks a question no in-sample
statistic can: **does the strategy that looked best in-sample keep working
out-of-sample, or does it swap places with something else?**

The procedure:

1. Split the observation period into ``S`` equal blocks.
2. For every way of choosing ``S/2`` blocks as in-sample (leaving the rest
   out-of-sample), pick the strategy with the highest in-sample Sharpe.
3. Find where *that* strategy ranks out-of-sample.
4. PBO is the fraction of splits where the in-sample winner lands in the
   bottom half out-of-sample.

A PBO near 0.5 means the in-sample winner is a coin flip out-of-sample —
the selection procedure is picking noise. It is "symmetric" because every
block serves as both in-sample and out-of-sample across the combinations,
so no particular split can be blamed for the answer.

This complements the Deflated Sharpe rather than duplicating it: DSR asks
whether one Sharpe is large given the search, PBO asks whether the *choice*
between candidates generalises at all.
"""

import math
from dataclasses import dataclass
from itertools import combinations

import numpy as np
import numpy.typing as npt


@dataclass(frozen=True)
class PBOResult:
    probability_of_overfitting: float
    n_splits: int
    n_combinations: int
    n_strategies: int
    n_observations: int
    median_logit: float
    """Median of the logit-transformed out-of-sample ranks. Negative means
    the in-sample winner typically underperforms the median strategy
    out-of-sample."""

    def summary(self) -> dict[str, object]:
        return {
            "probability_of_backtest_overfitting": self.probability_of_overfitting,
            "median_logit_rank": self.median_logit,
            "n_splits": self.n_splits,
            "n_combinations": self.n_combinations,
            "n_strategies": self.n_strategies,
            "n_observations": self.n_observations,
        }


def _sharpe_columns(block: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    means = block.mean(axis=0)
    deviations = block.std(axis=0, ddof=1)
    # A strategy with no variance in a block has an undefined Sharpe; treat
    # it as uninformative rather than infinite, which would always "win".
    safe = np.where(deviations < 1e-15, np.nan, deviations)
    return np.asarray(means / safe, dtype=np.float64)


def probability_of_backtest_overfitting(
    returns_matrix: npt.NDArray[np.float64],
    n_splits: int = 16,
) -> PBOResult:
    """CSCV over an observations x strategies matrix.

    ``returns_matrix[t, s]`` is strategy ``s``'s return in period ``t``.
    Requires at least two strategies — with one candidate there is no
    selection to overfit, and the question is meaningless rather than
    merely unanswerable.
    """
    if returns_matrix.ndim != 2:
        raise ValueError("returns_matrix must be 2-dimensional (observations x strategies)")

    n_observations, n_strategies = returns_matrix.shape
    if n_strategies < 2:
        raise ValueError(
            "PBO needs at least 2 candidate strategies: with one candidate there is no "
            "selection step, and therefore no selection to overfit"
        )
    if n_splits % 2 != 0:
        raise ValueError("n_splits must be even so that in-sample and out-of-sample halves match")
    if n_observations < n_splits * 2:
        raise ValueError(
            f"{n_observations} observations cannot be split into {n_splits} usable blocks"
        )

    combination_count = math.comb(n_splits, n_splits // 2)
    if combination_count > 20_000:
        raise ValueError(
            f"n_splits={n_splits} implies {combination_count} combinations; "
            "reduce it rather than waiting"
        )

    blocks = np.array_split(returns_matrix, n_splits, axis=0)
    logits: list[float] = []

    for chosen in combinations(range(n_splits), n_splits // 2):
        chosen_set = set(chosen)
        in_sample = np.vstack([blocks[i] for i in range(n_splits) if i in chosen_set])
        out_sample = np.vstack([blocks[i] for i in range(n_splits) if i not in chosen_set])

        in_sharpes = _sharpe_columns(in_sample)
        if np.all(np.isnan(in_sharpes)):
            continue
        winner = int(np.nanargmax(in_sharpes))

        out_sharpes = _sharpe_columns(out_sample)
        if np.isnan(out_sharpes[winner]):
            continue

        # Relative rank of the in-sample winner among all strategies OOS.
        finite = out_sharpes[~np.isnan(out_sharpes)]
        rank = float(np.sum(finite <= out_sharpes[winner]))
        relative = rank / (len(finite) + 1.0)
        relative = min(max(relative, 1e-6), 1 - 1e-6)
        logits.append(math.log(relative / (1.0 - relative)))

    if not logits:
        raise ValueError("no usable combinations; the return matrix is degenerate")

    values = np.array(logits, dtype=np.float64)
    return PBOResult(
        probability_of_overfitting=float(np.mean(values <= 0.0)),
        n_splits=n_splits,
        n_combinations=len(logits),
        n_strategies=n_strategies,
        n_observations=n_observations,
        median_logit=float(np.median(values)),
    )
