"""Company exposure measured as abnormal reaction to market-wide events.

Implements ``docs/research/PREREG_DEVALUATION_EXPOSURE.md``: for each security
and event, a Dimson market model on t−250…t−31 and cumulative abnormal
returns over a reaction and a pre-event window; then three statistics —
cross-sectional dispersion against placebo dates (does exposure exist?),
rank persistence across disjoint event sets (does it *repeat*?), and the
pooled pre-event drift against placebo (did prices move first?).

Everything is index-based on one session calendar: element ``i`` of every
array is the same session. No I/O; the caller aligns the data.

**No look-ahead.** The estimation window ends 31 sessions before t = 0, and
the event dates come from a registry fixed before the study. Prices are
carried over non-trading sessions only up to ``max_stale`` sessions; beyond
that a return is missing, never filled.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import numpy.typing as npt
from scipy import stats

__all__ = [
    "EventCar",
    "WindowSpec",
    "carry_prices",
    "event_car",
    "fisher_combine",
    "log_returns",
    "placebo_p",
    "spearman_permutation",
]

Array = npt.NDArray[np.float64]


@dataclass(frozen=True)
class WindowSpec:
    estimation: tuple[int, int] = (-250, -31)
    reaction: tuple[int, int] = (0, 5)
    pre: tuple[int, int] = (-5, -1)
    lags: int = 1
    min_estimation: int = 100

    def __post_init__(self) -> None:
        if self.estimation[1] >= min(self.pre[0], self.reaction[0]):
            raise ValueError("estimation must end before both event windows")


@dataclass(frozen=True)
class EventCar:
    t0: int
    reaction: float | None
    pre: float | None
    beta: float | None
    n_estimation: int
    excluded: str | None = None


def carry_prices(calendar: Sequence[date], trades: Mapping[date, float],
                 max_stale: int = 3) -> Array:
    """A price per calendar session: the traded price, or the last one if it
    is at most ``max_stale`` sessions old; otherwise NaN."""
    out = np.full(len(calendar), np.nan)
    last: float | None = None
    age = 0
    for i, day in enumerate(calendar):
        if day in trades and trades[day] > 0:
            last, age = float(trades[day]), 0
        else:
            age += 1
        if last is not None and age <= max_stale:
            out[i] = last
    return out


def log_returns(prices: Array) -> Array:
    """``r[i] = log(p[i] / p[i-1])``; ``r[0]`` and any gap are NaN."""
    r = np.full(len(prices), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[1:] = np.log(prices[1:] / prices[:-1])
    return r


def _dimson(sec: Array, mkt: Array, idx: npt.NDArray[np.int64],
            lags: int) -> tuple[float, float, int] | None:
    """Dimson (1979) on the sessions ``idx``: regress r_i,t on r_m,t−L…t+L,
    sum the slopes; rows with any missing value are dropped (never padded).
    The intercept is re-centred on the summed beta, as in ``beta.py``."""
    cols = [mkt[idx + k] for k in range(-lags, lags + 1)]
    y = sec[idx]
    ok = np.isfinite(y)
    for c in cols:
        ok &= np.isfinite(c)
    n = int(ok.sum())
    if n <= 2 * lags + 2:
        return None
    design = np.column_stack([np.ones(n), *[c[ok] for c in cols]])
    coef, *_ = np.linalg.lstsq(design, y[ok], rcond=None)
    beta = float(np.sum(coef[1:]))
    alpha = float(np.mean(y[ok]) - beta * np.mean(mkt[idx][ok]))
    return alpha, beta, n


def event_car(sec: Array, mkt: Array, t0: int, spec: WindowSpec = WindowSpec(),
              blocked: frozenset[int] = frozenset()) -> EventCar:
    """Abnormal returns for one security around session index ``t0``.

    ``blocked`` holds session indices whose return is a corporate action or a
    data break (``warehouse`` quarantine). Such a return is dropped from the
    estimation window, and a reaction or pre-event window containing one is
    not computed -- the same rule on event and placebo dates.
    """
    if blocked:
        sec = sec.copy()
        for i in blocked:
            if 0 <= i < len(sec):
                sec[i] = np.nan
    lo = t0 + spec.estimation[0] - spec.lags
    hi = t0 + max(spec.reaction[1], spec.pre[1])
    if lo < 0 or hi >= len(sec):
        return EventCar(t0, None, None, None, 0, "event too close to the edge of the data")
    est = np.arange(t0 + spec.estimation[0], t0 + spec.estimation[1] + 1)
    fit = _dimson(sec, mkt, est, spec.lags)
    if fit is None or fit[2] < spec.min_estimation:
        n = fit[2] if fit else 0
        return EventCar(t0, None, None, None, n,
                        f"{n} estimation returns, below {spec.min_estimation}")
    alpha, beta, n = fit

    def car(window: tuple[int, int]) -> float | None:
        days = np.arange(t0 + window[0], t0 + window[1] + 1)
        ar = sec[days] - (alpha + beta * mkt[days])
        return float(ar.sum()) if np.all(np.isfinite(ar)) else None

    def hit(window: tuple[int, int]) -> bool:
        return any(t0 + window[0] <= i <= t0 + window[1] for i in blocked)

    reaction, pre = car(spec.reaction), car(spec.pre)
    if reaction is not None:
        reason = None
    elif hit(spec.reaction):
        reason = "corporate action or data break in the reaction window"
    else:
        reason = "missing price in the reaction window"
    return EventCar(t0, reaction, pre, beta, n, reason)


def placebo_p(observed: float, placebo: Sequence[float], *, two_sided: bool = False) -> float:
    """(1 + #placebo at least as extreme) / (1 + N): never zero."""
    values = np.asarray([v for v in placebo if math.isfinite(v)], dtype=float)
    if two_sided:
        extreme = int(np.sum(np.abs(values) >= abs(observed)))
    else:
        extreme = int(np.sum(values >= observed))
    return (1 + extreme) / (1 + len(values))


def fisher_combine(pvalues: Sequence[float]) -> float:
    """Fisher's method: −2 Σ ln p ~ χ²(2k) under the joint null."""
    if not pvalues:
        raise ValueError("no p-values")
    statistic = -2.0 * sum(math.log(p) for p in pvalues)
    return float(stats.chi2.sf(statistic, 2 * len(pvalues)))


def spearman_permutation(x: Sequence[float], y: Sequence[float], *, permutations: int = 10_000,
                         seed: int = 20261017) -> tuple[float, float, int]:
    """(ρ, one-sided p for ρ > 0, n) by permuting ``y``."""
    if len(x) != len(y):
        raise ValueError("x and y must align")
    n = len(x)
    if n < 4:
        raise ValueError("too few pairs for a rank correlation")
    rx = stats.rankdata(x)
    ry = stats.rankdata(y)
    rho = float(np.corrcoef(rx, ry)[0, 1])
    rng = np.random.default_rng(seed)
    beats = sum(1 for _ in range(permutations)
                if float(np.corrcoef(rx, rng.permutation(ry))[0, 1]) >= rho)
    return rho, (1 + beats) / (1 + permutations), n
