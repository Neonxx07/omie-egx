"""Market-driver discovery: the move catalogue and pre-registered signal tests.

Research, not trading: nothing here produces a signal for the scanner. It
answers three questions over OMIE's own series, each with rules fixed before
the results were seen (``docs/research/RESULTS_MARKET_DRIVERS_2026.md``):

* **What moved?** :func:`find_moves` lists the largest non-overlapping moves
  per security and horizon, by a transparent threshold, and
  :func:`classify_move` says whether the market, the sector or the company
  carried each one.
* **Was there a warning?** :func:`forward_excess` and :func:`sample_firings`
  measure what followed each firing of a candidate signal, one independent
  occurrence per outcome window, against every eligible session of the same
  stocks in the same period (the base rate a signal has to beat).
* **Is it more than luck?** :func:`cluster_bootstrap` resamples whole
  calendar months, since EGX stocks move together on the same days and a
  per-occurrence test would overstate the evidence.

Arrays are aligned on one session grid (the EGX 30's). A security's close is
carried over sessions it did not trade (``traded`` says which were real), and
a quarantined session -- an unexplained or documented discontinuity -- makes
every window containing it ineligible rather than looking like a move.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import numpy.typing as npt

from trader.signals import Array

__all__ = [
    "HORIZON_THRESHOLDS",
    "Aligned",
    "BootstrapResult",
    "Move",
    "align",
    "classify_move",
    "cluster_bootstrap",
    "find_moves",
    "forward_excess",
    "sample_firings",
]

#: Horizon in sessions -> the smallest simple return that counts as a move.
#: EGX's daily price limit is ±10% for most stocks, so a 5-session move of
#: 15% is at least two limit-sized days; 25% in a month and 40% in a quarter
#: are of the same order. A move must also exceed ``SIGMA_MULTIPLE`` of the
#: stock's own trailing volatility over the horizon, so a stock that always
#: swings wildly does not fill the catalogue with ordinary weeks.
HORIZON_THRESHOLDS = {5: 0.15, 20: 0.25, 60: 0.40}
SIGMA_MULTIPLE = 2.0
VOL_LOOKBACK = 250
MIN_TRADED_SHARE = 0.5      # a window mostly of carried-over closes is not a move
MARKET_SHARE = 0.5          # beta x market return carries at least half the move
SECTOR_SHARE = 0.5
OWN_SHARE = 2 / 3           # the abnormal return carries at least two thirds


@dataclass(frozen=True)
class Aligned:
    """One security on the common session grid."""

    close: Array             # carried forward over sessions without a trade; NaN before the first
    volume: Array            # 0 on sessions without a trade
    traded: npt.NDArray[np.bool_]
    blocked: npt.NDArray[np.bool_]   # quarantined sessions


def align(grid: Sequence[date], dates: Sequence[date], close: Sequence[float], volume: Sequence[float],
          quarantined: Sequence[date] = ()) -> Aligned:
    """Put one security's own sessions onto ``grid``. Sessions off the grid are dropped."""
    pos = {d: i for i, d in enumerate(grid)}
    n = len(grid)
    c = np.full(n, np.nan)
    v = np.zeros(n)
    traded = np.zeros(n, dtype=bool)
    for d, p, q in zip(dates, close, volume, strict=True):
        i = pos.get(d)
        if i is None or not (p > 0):
            continue
        c[i], v[i], traded[i] = p, q, True
    for i in range(1, n):
        if not traded[i] and math.isnan(c[i]):
            c[i] = c[i - 1]
    blocked = np.zeros(n, dtype=bool)
    for d in quarantined:
        # A quarantined session the grid does not hold (the index has no close
        # that day) still sits inside the step to the next grid session.
        k = bisect.bisect_left(grid, d)
        if k < n:
            blocked[k] = True
    return Aligned(c, v, traded, blocked)


def _window_ok(a: Aligned, start: int, end: int) -> bool:
    """Prices at both ends, no quarantined session in (start, end], mostly real trades."""
    if start < 0 or end >= len(a.close) or not (np.isfinite(a.close[start]) and a.close[start] > 0):
        return False
    if a.blocked[start + 1: end + 1].any():
        return False
    return float(a.traded[start + 1: end + 1].mean()) >= MIN_TRADED_SHARE


@dataclass(frozen=True)
class Move:
    horizon: int
    start: int               # index of the last close before the move
    end: int                 # index of the close that completes it
    ret: float               # simple return start -> end
    sigma: float             # trailing daily log volatility at the start


def find_moves(a: Aligned, horizon: int, threshold: float | None = None) -> list[Move]:
    """The largest non-overlapping ``horizon``-session moves of one security.

    Greedy by size: the biggest qualifying window is taken first, and no
    later window may overlap it, so one episode is counted once per horizon.
    The trailing volatility uses only sessions before the window starts.
    """
    floor = HORIZON_THRESHOLDS[horizon] if threshold is None else threshold
    logc = np.log(a.close)
    daily = np.diff(logc, prepend=np.nan)
    daily[a.blocked | ~a.traded] = np.nan
    candidates: list[Move] = []
    for end in range(horizon, len(logc)):
        start = end - horizon
        if not _window_ok(a, start, end):
            continue
        ret = float(a.close[end] / a.close[start] - 1)
        if abs(ret) < floor:
            continue
        past = daily[max(0, start - VOL_LOOKBACK): start + 1]
        past = past[np.isfinite(past)]
        if len(past) < 60:
            continue
        sigma = float(np.std(past, ddof=1))
        if sigma <= 0 or abs(math.log1p(ret)) < SIGMA_MULTIPLE * sigma * math.sqrt(horizon):
            continue
        candidates.append(Move(horizon, start, end, ret, sigma))
    taken: list[Move] = []
    for m in sorted(candidates, key=lambda x: -abs(math.log1p(x.ret))):
        if all(m.end <= t.start or m.start >= t.end for t in taken):
            taken.append(m)
    return sorted(taken, key=lambda x: x.start)


def classify_move(ret: float, beta_market: float, sector: float | None, broad: float | None = None) -> str:
    """Who carried the move: ``market``, ``broad``, ``sector``, ``company`` or ``mixed``.

    ``beta_market`` is beta x the EGX 30's log return over the window;
    ``broad`` the equal-weighted simple return of every other covered security
    and ``sector`` that of its covered sector peers (``None`` with too few).
    The EGX 30 is thirty large caps: a sell-off confined to smaller stocks
    (October 2021) leaves it flat, so without ``broad`` such a move reads as
    each company's own. Shares are of the move's log size, same sign only.
    """
    total = math.log1p(ret)
    if total == 0:
        return "mixed"

    def share(part: float) -> float:
        return part / total if part * total > 0 else 0.0

    market = share(beta_market)
    if market >= MARKET_SHARE:
        return "market"
    if broad is not None and share(math.log1p(broad)) >= MARKET_SHARE:
        return "broad"
    if sector is not None and share(math.log1p(sector)) >= SECTOR_SHARE:
        return "sector"
    if share(total - beta_market) >= OWN_SHARE:
        return "company"
    return "mixed"


def forward_excess(stock: Aligned, market: Array, horizon: int, cost: float) -> Array:
    """Log return of the stock less the market's, from the close *after* the
    signal day to ``horizon`` sessions later, less a round-trip ``cost``.

    Entering at the next close is the one-day execution lag a person acting on
    an end-of-day signal actually faces. NaN where the window is ineligible.
    """
    n = len(stock.close)
    out = np.full(n, np.nan)
    for t in range(n - horizon - 1):
        entry, exit_ = t + 1, t + 1 + horizon
        if not stock.traded[t] or not _window_ok(stock, entry, exit_):
            continue
        if not (np.isfinite(market[entry]) and np.isfinite(market[exit_])):
            continue
        out[t] = (math.log(stock.close[exit_] / stock.close[entry])
                  - math.log(market[exit_] / market[entry]) + math.log1p(-cost))
    return out


def sample_firings(fired: npt.NDArray[np.bool_], outcome: Array, horizon: int) -> list[int]:
    """Independent occurrences: a firing is scored, then the next ``horizon``
    sessions are skipped. A firing whose window is ineligible still consumes
    it, so a later entry is never substituted for an excluded one."""
    taken: list[int] = []
    last = -(10**9)
    for t in np.flatnonzero(fired):
        if t - last < horizon:
            continue
        last = int(t)
        if np.isfinite(outcome[t]):
            taken.append(int(t))
    return taken


@dataclass(frozen=True)
class BootstrapResult:
    estimate: float
    low: float               # 90% interval
    high: float
    p_value: float           # two-sided, H0: no difference


def cluster_bootstrap(values: Array, clusters: Sequence[int], baseline: float, *, draws: int = 2000,
                      seed: int = 20261029) -> BootstrapResult:
    """Mean of ``values`` less ``baseline``, resampling whole clusters.

    Clusters are calendar months: firings in the same month share the same
    market and are not independent. The p-value is the share of re-centred
    draws at least as far from zero as the estimate.
    """
    vals = np.asarray(values, dtype=float)
    keys = np.asarray(clusters)
    estimate = float(vals.mean() - baseline) if len(vals) else float("nan")
    groups = [vals[keys == k] for k in np.unique(keys)]
    if len(groups) < 2:
        return BootstrapResult(estimate, float("nan"), float("nan"), 1.0)
    rng = np.random.default_rng(seed)
    sums = np.array([g.sum() for g in groups])
    sizes = np.array([len(g) for g in groups])
    picks = rng.integers(0, len(groups), size=(draws, len(groups)))
    means = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1) - baseline
    centred = means - means.mean()
    p = float((np.abs(centred) >= abs(estimate)).mean())
    low, high = np.quantile(means, [0.05, 0.95])
    return BootstrapResult(estimate, float(low), float(high), max(p, 1 / draws))
