"""Building return series without ever forward-filling a stale price.

``docs/BRIEF.md`` §4 is emphatic: "Never forward-fill stale prices into a
market model — it silently invalidates everything. Exclude non-trading days
from the estimation window rather than filling."

Two distinct situations must not be confused:

- **The market was closed.** Nobody traded. No return exists for anyone;
  the day simply is not in the grid.
- **The market was open and this security did not trade.** The market has a
  return, the security does not. Carrying the last close forward would
  manufacture a 0% return that never happened — and a run of manufactured
  zeros biases beta toward zero, which is precisely the thin-trading
  pathology Dimson's correction exists to address.

Here the second case yields **no observation at all**. The day is dropped
from the security's return series and counted, so ``n_observations`` tells
the truth about how much data actually supported the estimate.

The trading-day grid is derived from the **benchmark's own observed bars**
rather than from a weekday rule. The benchmark trades on every session the
market is open, so it defines the grid exactly — including holidays a
Sunday–Thursday rule would miss. That is not hypothetical: a real 12-month
EGX pull contained 18 Sunday–Thursday dates with no trading
(``docs/data-sources/eodhd.md`` §4a).
"""

from dataclasses import dataclass
from datetime import date

from core.domain import Bar


@dataclass(frozen=True)
class ReturnSeries:
    """Simple returns indexed by trading day, with gaps left as gaps."""

    returns: dict[date, float]
    excluded_days: dict[date, str]
    """Grid days with no usable return, and why — censored, missing, or
    without a usable predecessor."""

    def value_at(self, day: date) -> float | None:
        return self.returns.get(day)


def trading_grid(benchmark_bars: list[Bar]) -> list[date]:
    """The market's trading days, ascending, taken from the benchmark.

    Censored benchmark bars are excluded: if the index itself is halted or
    limit-locked, that session cannot serve as a reference point.
    """
    days = {bar.effective_date for bar in benchmark_bars if _is_tradeable(bar)}
    return sorted(days)


def _is_tradeable(bar: Bar) -> bool:
    """A halted or limit-locked bar is a censored observation, not a price
    (``docs/BRIEF.md`` §1). It cannot produce a return, and it cannot serve
    as the base for the next day's return either."""
    return not bar.halt_flag and not bar.limit_hit


def build_returns(bars: list[Bar], grid: list[date]) -> ReturnSeries:
    """Simple returns on ``grid``, defined only across *adjacent grid days*.

    A return exists for grid day ``t`` only when the security has a usable
    price at ``t`` **and** at ``t-1`` (the immediately preceding grid day).
    Anything else is an exclusion, never an imputation.

    This is the strict reading of the no-fill rule. It is deliberately
    lossy for thin names: a security that trades every third day yields
    almost no observations, and that shows up as a small
    ``n_observations`` rather than as a confident estimate built on
    invented zeros.
    """
    usable: dict[date, float] = {
        bar.effective_date: bar.close for bar in bars if _is_tradeable(bar) and bar.close > 0
    }
    censored = {
        bar.effective_date for bar in bars if not _is_tradeable(bar)
    }

    returns: dict[date, float] = {}
    excluded: dict[date, str] = {}

    for position, day in enumerate(grid):
        if position == 0:
            excluded[day] = "no preceding grid day"
            continue
        previous = grid[position - 1]

        if day not in usable:
            excluded[day] = "censored (halt or limit)" if day in censored else "no trade"
            continue
        if previous not in usable:
            # The security traded today but not on the previous session, so
            # the move spans a gap. Pairing a multi-session move with a
            # one-session market return would misstate beta; the honest
            # answer is no observation.
            excluded[day] = "previous session has no usable price"
            continue

        returns[day] = usable[day] / usable[previous] - 1.0

    return ReturnSeries(returns=returns, excluded_days=excluded)


def window_days(grid: list[date], event_day: date, start_offset: int, end_offset: int) -> list[date]:
    """Grid days from ``start_offset`` to ``end_offset`` **trading days**
    relative to ``event_day``, inclusive.

    Returns only days that exist in the grid; a window running off either
    end is truncated, and the caller decides whether that is acceptable.
    """
    try:
        anchor = grid.index(event_day)
    except ValueError:
        return []
    low = max(anchor + start_offset, 0)
    high = min(anchor + end_offset, len(grid) - 1)
    if low > high:
        return []
    return grid[low : high + 1]


def window_is_complete(grid: list[date], event_day: date, start_offset: int, end_offset: int) -> bool:
    """Whether the full requested window fits inside the grid.

    Used to reject events whose windows are truncated, rather than reporting
    a CAAR over inconsistent window lengths.
    """
    try:
        anchor = grid.index(event_day)
    except ValueError:
        return False
    return anchor + start_offset >= 0 and anchor + end_offset <= len(grid) - 1
