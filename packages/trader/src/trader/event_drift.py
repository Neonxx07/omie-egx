"""Event drift: did an earnings surprise predict a return, after costs? (pilot P1).

The plan (``docs/research/atlas/old_data_review_2026-11-14.md`` §P1) measures
post-announcement drift on EGX's held universe: enter the first session after
the announcement, hold a fixed number of sessions, and subtract the
equal-weighted universe over the same sessions and a round-trip cost. Only the
excess is read, and only after costs.

Everything here is pure: dates and closes come in as arguments, nothing is read
from disk or the network, and the entry is always strictly after the
announcement, so no row can use a close it would not have had at the time.
"""

from __future__ import annotations

import math
import random
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

__all__ = [
    "Event",
    "EventReturn",
    "block_bootstrap_mean",
    "event_returns",
    "quintile_portfolios",
    "surprise",
]


@dataclass(frozen=True)
class Event:
    """One announcement: whose, on which day, and how surprising the numbers were."""

    isin: str
    announced: date        # the announcement DAY (calendar date)
    score: float           # the surprise; higher = better news


@dataclass(frozen=True)
class EventReturn:
    """The realised excess return of one event, measured after the news."""

    isin: str
    announced: date
    entry: date            # first session strictly after `announced` for that stock
    exit: date             # `hold` sessions after entry (market sessions)
    stock: float           # close[exit] / close[entry] - 1
    benchmark: float       # equal-weighted mean of the same ratio over every OTHER stock
                           # with a close on both entry and exit
    net_excess: float      # stock - benchmark - cost


def surprise(net_profit: float | None, comparative: float | None, *,
             clip: float = 5.0) -> float | None:
    """(net - comp) / |comp|, clipped to [-clip, clip]; None if either is None or comp == 0."""
    if net_profit is None or comparative is None or comparative == 0:
        return None
    return max(-clip, min(clip, (net_profit - comparative) / abs(comparative)))


def _dated(series: Mapping[date, float]) -> tuple[list[date], list[float]]:
    """Sorted close dates and their values, so 'last on or before' is a bisect."""
    dates = sorted(series)
    return dates, [series[day] for day in dates]


def event_returns(closes: Mapping[str, Mapping[date, float]], events: Sequence[Event], *,
                  hold: int = 60, cost: float = 0.015,
                  min_history: int = 250) -> list[EventReturn]:
    """One row per usable event: the stock's move net of the universe and the cost."""
    sessions = sorted({day for series in closes.values() for day in series})
    session_index = {day: i for i, day in enumerate(sessions)}
    dated = {isin: _dated(series) for isin, series in closes.items()}

    rows: list[EventReturn] = []
    for event in events:
        prices = dated.get(event.isin)
        if prices is None:
            continue
        dates, values = prices

        # First close strictly after the announcement: never the announcement itself.
        entry_pos = bisect_right(dates, event.announced)
        if entry_pos >= len(dates):
            continue
        entry = dates[entry_pos]
        if entry_pos < min_history:
            continue

        exit_pos = session_index[entry] + hold
        if exit_pos >= len(sessions):
            continue
        exit_ = sessions[exit_pos]

        # The stock may not trade on the exit session; its last close stands.
        exit_close_pos = bisect_right(dates, exit_) - 1
        stock = values[exit_close_pos] / values[entry_pos] - 1

        ratios: list[float] = []
        for other, (other_dates, other_values) in dated.items():
            if other == event.isin:
                continue
            other_entry_pos = bisect_right(other_dates, entry) - 1
            if other_entry_pos < 0:
                continue
            other_exit_pos = bisect_right(other_dates, exit_) - 1
            ratios.append(other_values[other_exit_pos] / other_values[other_entry_pos] - 1)
        benchmark = sum(ratios) / len(ratios) if ratios else 0.0

        rows.append(EventReturn(
            isin=event.isin,
            announced=event.announced,
            entry=entry,
            exit=exit_,
            stock=stock,
            benchmark=benchmark,
            net_excess=stock - benchmark - cost,
        ))
    return rows


def quintile_portfolios(rows: Sequence[EventReturn],
                        scores: Mapping[tuple[str, date], float]
                        ) -> dict[str, list[EventReturn]]:
    """Top and bottom fifth of events within each calendar quarter (at least five rows)."""
    grouped: dict[tuple[int, int], list[EventReturn]] = {}
    for row in rows:
        quarter = (row.announced.year, (row.announced.month - 1) // 3 + 1)
        grouped.setdefault(quarter, []).append(row)

    top: list[EventReturn] = []
    bottom: list[EventReturn] = []
    for quarter in sorted(grouped):
        group = grouped[quarter]
        size = len(group)
        if size < 5:
            continue
        take = size // 5
        ordered = sorted(group, key=lambda row: (scores[(row.isin, row.announced)], row.isin))
        bottom.extend(ordered[:take])
        top.extend(ordered[size - take:])
    return {"top": top, "bottom": bottom}


def _percentile(ordered: list[float], fraction: float) -> float:
    """Linear interpolation between closest ranks, so bounds need no numpy."""
    position = fraction * (len(ordered) - 1)
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] + (ordered[high] - ordered[low]) * weight


def block_bootstrap_mean(values_by_month: Mapping[str, Sequence[float]], *,
                         resamples: int = 10_000, seed: int = 20261114,
                         level: float = 0.90) -> tuple[float, float, float]:
    """Point mean and a percentile interval from resampling whole calendar months."""
    pools = [list(values) for _, values in sorted(values_by_month.items()) if values]
    all_values = [value for pool in pools for value in pool]
    if not pools:
        raise ValueError("cannot bootstrap a mean of no values")

    point = sum(all_values) / len(all_values)
    rng = random.Random(seed)
    statistics: list[float] = []
    for _ in range(resamples):
        total = 0.0
        count = 0
        for _ in range(len(pools)):          # the same number of months each draw
            pool = pools[rng.randrange(len(pools))]
            total += sum(pool)
            count += len(pool)
        statistics.append(total / count)

    statistics.sort()
    tail = (1.0 - level) / 2.0
    return point, _percentile(statistics, tail), _percentile(statistics, 1.0 - tail)
