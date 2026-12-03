"""Market regime: the EGX 30 trend rule, with its own record recomputed on every call.

**The rule** (textbook, not fitted): hold EGX 30 while its close is above its
N-session average, otherwise hold cash at the risk-free rate; act at the next
session; pay ``cost`` on each switch. Tested 2005–2026 (2026-10-27): it beat
buy-and-hold and cash in both halves and for N in 100–250
(``docs/research/RESULTS_TREND_RULE.md``). It is a *regime* signal — whether to
be in the market at all — not a stock pick.

**Honest limits, carried in the output:** CASE30 is a price index (dividends
not included); the index itself is not directly tradable; costs and taxes are
approximations; results depend on the start date.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from trader.signals import Array

__all__ = ["RegimeRecord", "RegimeState", "backtest", "regime_state"]

WINDOWS = (100, 150, 200, 250)


def _average(close: Array, window: int) -> Array:
    out = np.full(len(close), np.nan)
    if len(close) >= window:
        csum = np.cumsum(np.insert(close, 0, 0.0))
        out[window - 1:] = (csum[window:] - csum[:-window]) / window
    return out


@dataclass(frozen=True)
class RegimeState:
    as_of: date
    close: float
    in_market: dict[int, bool]          # window -> close above its average?
    averages: dict[int, float]
    drawdown_from_high: float           # vs the highest close of the last 250 sessions
    change_5: float | None
    change_20: float | None
    since: dict[int, tuple[date, int]] = field(default_factory=dict)  # window -> (first session in this state, sessions)

    @property
    def consensus(self) -> str:
        on = sum(self.in_market.values())
        return "IN THE MARKET" if on == len(self.in_market) else (
            "IN CASH" if on == 0 else f"MIXED ({on} of {len(self.in_market)} rules in the market)")


def regime_state(dates: Sequence[date], close: Array) -> RegimeState:
    k = len(close) - 1
    in_market, averages, since = {}, {}, {}
    for w in WINDOWS:
        avg = _average(close, w)
        if np.isfinite(avg[k]):
            in_market[w], averages[w] = bool(close[k] > avg[k]), float(avg[k])
            j = k
            while j > 0 and np.isfinite(avg[j - 1]) and (close[j - 1] > avg[j - 1]) == in_market[w]:
                j -= 1
            since[w] = (dates[j], k - j + 1)
    high = float(np.max(close[max(0, k - 249):k + 1]))
    return RegimeState(dates[k], float(close[k]), in_market, averages, float(close[k] / high - 1),
                       float(close[k] / close[k - 5] - 1) if k >= 5 else None,
                       float(close[k] / close[k - 20] - 1) if k >= 20 else None, since)


@dataclass(frozen=True)
class RegimeRecord:
    start: date
    end: date
    window: int
    cost: float
    buy_hold_per_year: float
    trend_per_year: float
    cash_per_year: float
    trend_max_drawdown: float
    buy_hold_max_drawdown: float
    switches: int
    share_of_time_in_market: float


def backtest(dates: Sequence[date], close: Array, risk_free: Callable[[date], float], *,
             window: int = 200, cost: float = 0.003, start: date | None = None) -> RegimeRecord:
    """``risk_free(day)`` → the annual cash rate on that day (e.g. 0.19)."""
    avg = _average(close, window)
    first = next(k for k in range(len(close)) if np.isfinite(avg[k]) and (start is None or dates[k] >= start))
    bh = tr = ca = 1.0
    peak_bh = peak_tr = 1.0
    dd_bh = dd_tr = 0.0
    pos, switches, invested = 0, 0, 0
    for k in range(first, len(close) - 1):
        days = (dates[k + 1] - dates[k]).days
        rf = (1 + risk_free(dates[k])) ** (days / 365) - 1
        r = close[k + 1] / close[k] - 1
        want = int(close[k] > avg[k])
        if want != pos:
            tr *= 1 - cost
            switches += 1
            pos = want
        invested += pos
        bh *= 1 + r
        ca *= 1 + rf
        tr *= 1 + (r if pos else rf)
        peak_bh, peak_tr = max(peak_bh, bh), max(peak_tr, tr)
        dd_bh, dd_tr = min(dd_bh, bh / peak_bh - 1), min(dd_tr, tr / peak_tr - 1)
    years = (dates[-1] - dates[first]).days / 365.25
    steps = max(1, len(close) - 1 - first)
    return RegimeRecord(dates[first], dates[-1], window, cost, bh ** (1 / years) - 1,
                        tr ** (1 / years) - 1, ca ** (1 / years) - 1, dd_tr, dd_bh, switches,
                        invested / steps)
