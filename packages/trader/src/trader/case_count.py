"""Count the registered card cases: episodes, outcomes after costs, chances, verdicts.

Why this exists: C2 (``trader.situations``) says which situations held on which session;
C3 turns that into counted chances exactly as pre-registered in
``docs/research/atlas/cards_prereg.md`` §4–§6 and roadmap §11a rules 3, 5, 6, 9, 10, 12,
13, 14. It is pure: the caller passes the situation frame and the Mubasher daily table in,
nothing is read, and no network request is made. Tests use made-up data only.

No look-ahead: an episode's outcome starts at the next session's close, and the cost uses
only the 20 sessions ending at the signal.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import numpy as np
import polars as pl

from trader.costs import BROKER_2026_LAW153, order_cost
from trader.situations import TYPES
from trader.value_quality import corwin_schultz

__all__ = [
    "CAP",
    "CHECK_DRIFT",
    "CHECK_EDGE",
    "COUNT_SCHEMA",
    "COST_SESSIONS",
    "Case",
    "MIN_EPISODES",
    "MIN_MONTHS",
    "MIN_STOCKS",
    "MOVE",
    "PERIODS",
    "QUALIFY_EDGE",
    "QUIET_SESSIONS",
    "REPS",
    "SEED",
    "SHRINK",
    "TICKET_EGP",
    "VERDICT_SCHEMA",
    "WINDOWS",
    "cases",
    "count_table",
    "episodes",
    "outcome",
    "round_trip_cost",
    "summarize",
    "usual_rates",
    "verdicts",
]

WINDOWS = (20, 60)               # sessions: 4 and 12 weeks
QUIET_SESSIONS = 20              # sessions outside the situation before a new episode
MOVE = 0.10
TICKET_EGP = 1_000.0
COST_SESSIONS = 20
MIN_EPISODES, MIN_MONTHS, MIN_STOCKS = 30, 12, 10
QUALIFY_EDGE = 0.10              # build: chance − usual ≥ 10 points
CHECK_DRIFT = 0.10               # check chance within 10 points of build
CHECK_EDGE = 0.05                # check: ≥ 5 points above usual
SHRINK = 0.5
CAP = 0.80
REPS = 10_000
SEED = 20261114
PERIODS = {"build": (date(2019, 1, 1), date(2022, 12, 31)),
           "check": (date(2023, 1, 1), date(2024, 12, 31)),
           "final": (date(2025, 1, 1), date(9999, 12, 31))}


@dataclass(frozen=True)
class Case:
    type_id: str
    isin: str
    signal: date
    entry: date
    entry_close: float
    cost: float
    hit: bool
    end_return: float
    peak: float


_SUMMARY_DTYPES: dict[str, Any] = {
    "type": pl.Utf8,
    "expects": pl.Utf8,
    "window": pl.Int64,
    "period": pl.Utf8,
    "episodes": pl.Int64,
    "months": pl.Int64,
    "stocks": pl.Int64,
    "hits": pl.Int64,
    "chance": pl.Float64,
    "usual": pl.Float64,
    "edge": pl.Float64,
    "lo90": pl.Float64,
    "hi90": pl.Float64,
    "median_end": pl.Float64,
    "q25_end": pl.Float64,
    "q75_end": pl.Float64,
    "median_peak_hits": pl.Float64,
    "enough": pl.Boolean,
}
COUNT_SCHEMA = pl.Schema(_SUMMARY_DTYPES)

_VERDICT_DTYPES: dict[str, Any] = {
    "type": pl.Utf8,
    "expects": pl.Utf8,
    "window": pl.Int64,
    "status": pl.Utf8,
    "qualifies": pl.Boolean,
    "passes": pl.Boolean,
    "build_chance": pl.Float64,
    "build_usual": pl.Float64,
    "check_chance": pl.Float64,
    "check_usual": pl.Float64,
    "check_lo90": pl.Float64,
    "shown": pl.Float64,
}
VERDICT_SCHEMA = pl.Schema(_VERDICT_DTYPES)


# ---------------------------------------------------------------- helpers


def _day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _float(value: object) -> float:
    """A number as float; a missing one is NaN so a window never uses a fake price."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return math.nan
    return float(value)


def _month(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


@dataclass(frozen=True)
class _Series:
    """One stock's sessions and prices, in its own order (gaps differ between stocks)."""

    days: list[date]
    closes: list[float]
    highs: list[float]
    lows: list[float]


def _series(daily: pl.DataFrame) -> dict[str, _Series]:
    days: dict[str, list[date]] = {}
    closes: dict[str, list[float]] = {}
    highs: dict[str, list[float]] = {}
    lows: dict[str, list[float]] = {}
    for row in daily.sort(["isin", "trade_date"]).iter_rows(named=True):
        isin = str(row["isin"])
        day = _day(row.get("trade_date"))
        if day is None:
            continue
        days.setdefault(isin, []).append(day)
        closes.setdefault(isin, []).append(_float(row.get("close")))
        highs.setdefault(isin, []).append(_float(row.get("high")))
        lows.setdefault(isin, []).append(_float(row.get("low")))
    return {isin: _Series(days[isin], closes[isin], highs[isin], lows[isin]) for isin in days}


def _inside(frame: pl.DataFrame, type_id: str) -> dict[str, set[date]]:
    """The sessions on which each stock satisfies ``type_id``; a missing row is out."""
    inside: dict[str, set[date]] = {}
    for row in frame.iter_rows(named=True):
        types = row.get("types")
        if not isinstance(types, list) or type_id not in types:
            continue
        day = _day(row.get("trade_date"))
        if day is not None:
            inside.setdefault(str(row["isin"]), set()).add(day)
    return inside


def _present(frame: pl.DataFrame) -> set[tuple[str, date]]:
    present: set[tuple[str, date]] = set()
    for row in frame.iter_rows(named=True):
        day = _day(row.get("trade_date"))
        if day is not None:
            present.add((str(row["isin"]), day))
    return present


def _first_sessions(daily: pl.DataFrame) -> dict[str, date]:
    """The first session of each month across the market, which rule 9 uses."""
    first: dict[str, date] = {}
    for row in daily.select("trade_date").iter_rows(named=True):
        day = _day(row.get("trade_date"))
        if day is None:
            continue
        month = _month(day)
        if month not in first or day < first[month]:
            first[month] = day
    return first


def _cost_at(series: _Series, index: int) -> float:
    start = max(0, index - COST_SESSIONS + 1)
    return round_trip_cost(series.highs[start:index + 1], series.lows[start:index + 1])


# ---------------------------------------------------------------- counting


def round_trip_cost(highs: Sequence[float], lows: Sequence[float]) -> float:
    """Buying and later selling EGP 1,000: the Law-153 fees plus both halves of the spread."""
    half_spread = corwin_schultz(highs, lows)
    spread = 0.0 if half_spread is None else half_spread
    return 2.0 * (order_cost(TICKET_EGP, BROKER_2026_LAW153) / TICKET_EGP + spread)


def _marked(series_by_isin: Mapping[str, _Series],
            inside: Mapping[str, set[date]]) -> list[tuple[str, date]]:
    """Rule 5: the first session of each episode, quiet for 20 sessions and windows apart."""
    gap = max(WINDOWS)
    found: list[tuple[str, date]] = []
    for isin, series in series_by_isin.items():
        marks = inside.get(isin, set())
        flags = [day in marks for day in series.days]
        last_entry: int | None = None
        for index, flag in enumerate(flags):
            if not flag or index < QUIET_SESSIONS:
                continue
            if any(flags[index - QUIET_SESSIONS:index]):
                continue
            if last_entry is not None and index < last_entry + gap:
                continue
            found.append((isin, series.days[index]))
            last_entry = index + 1          # the entry is the next session
    return sorted(found)


def episodes(frame: pl.DataFrame, daily: pl.DataFrame, type_id: str) -> list[tuple[str, date]]:
    """Rule 5: the first session of each episode, quiet for 20 sessions and windows apart."""
    return _marked(_series(daily), _inside(frame, type_id))


def outcome(
    closes: Sequence[float],
    entry_index: int,
    window: int,
    expects: str,
    cost: float,
) -> tuple[bool, float, float] | None:
    """Rule 13: did the expected move happen in the window, and by how much did it go?

    ``None`` when the window has not finished: an unfinished case is never counted.
    """
    if entry_index < 0 or entry_index + window >= len(closes):
        return None
    entry = closes[entry_index]
    if not math.isfinite(entry) or entry <= 0:
        return None
    ahead = closes[entry_index + 1:entry_index + window + 1]
    if expects == "rise":
        hit = any(value >= entry * (1.0 + MOVE) * (1.0 + cost) for value in ahead)
        peak = max(ahead) / entry - 1.0
    elif expects == "fall":
        hit = any(value <= entry * (1.0 - MOVE) / (1.0 + cost) for value in ahead)
        peak = min(ahead) / entry - 1.0
    else:
        raise ValueError(f"expects must be 'rise' or 'fall', not {expects!r}")
    return hit, ahead[-1] / entry - 1.0, peak


def cases(frame: pl.DataFrame, daily: pl.DataFrame, type_id: str, window: int) -> list[Case]:
    """Every episode of ``type_id`` with its next-close entry, cost and finished outcome."""
    expects = TYPES[type_id][0]
    series_by_isin = _series(daily)
    counted: list[Case] = []
    for isin, signal in _marked(series_by_isin, _inside(frame, type_id)):
        series = series_by_isin[isin]
        index = bisect_left(series.days, signal)
        entry_index = index + 1                       # rule 7: the next close
        if entry_index >= len(series.days):
            continue
        cost = _cost_at(series, index)
        result = outcome(series.closes, entry_index, window, expects, cost)
        if result is None:
            continue
        hit, end_return, peak = result
        counted.append(Case(
            type_id=type_id,
            isin=isin,
            signal=signal,
            entry=series.days[entry_index],
            entry_close=series.closes[entry_index],
            cost=cost,
            hit=hit,
            end_return=end_return,
            peak=peak,
        ))
    return counted


def usual_rates(
    frame: pl.DataFrame,
    daily: pl.DataFrame,
    months: Sequence[str],
    window: int,
    expects: str,
) -> dict[str, float]:
    """Rule 9: the same event for every pool stock on each month's first session."""
    series_by_isin = _series(daily)
    first = _first_sessions(daily)
    present = _present(frame)
    rates: dict[str, float] = {}
    for month in dict.fromkeys(months):
        start = first.get(month)
        if start is None:
            continue
        hits = counted = 0
        for isin, series in series_by_isin.items():
            if (isin, start) not in present:
                continue
            index = bisect_left(series.days, start)
            if index >= len(series.days) or series.days[index] != start:
                continue
            result = outcome(series.closes, index + 1, window, expects,
                             _cost_at(series, index))
            if result is None:
                continue
            counted += 1
            hits += 1 if result[0] else 0
        if counted:
            rates[month] = hits / counted
    return rates


def summarize(type_cases: Sequence[Case], usual: Mapping[str, float]) -> dict[str, Any]:
    """Rule 6: months are the unit, so the chance is the mean of the monthly hit rates."""
    by_month: dict[str, list[Case]] = {}
    for case in type_cases:
        by_month.setdefault(_month(case.entry), []).append(case)
    months = sorted(by_month)
    kept = [month for month in months if month in usual]

    chance = usual_mean = edge = lo90 = hi90 = None
    if kept:
        monthly = [sum(1 for case in by_month[month] if case.hit) / len(by_month[month])
                   for month in kept]
        uppers = [usual[month] for month in kept]
        chance = sum(monthly) / len(monthly)
        usual_mean = sum(uppers) / len(uppers)
        edge = chance - usual_mean
        generator = np.random.default_rng(SEED)
        drawn = generator.integers(0, len(kept), size=(REPS, len(kept)))
        hit_rates = np.array(monthly, dtype=float)
        usual_rates_drawn = np.array(uppers, dtype=float)
        edges = hit_rates[drawn].mean(axis=1) - usual_rates_drawn[drawn].mean(axis=1)
        lo90 = float(np.percentile(edges, 5.0))
        hi90 = float(np.percentile(edges, 95.0))

    ends = [case.end_return for case in type_cases]
    peaks = [case.peak for case in type_cases if case.hit]
    stocks = len({case.isin for case in type_cases})
    enough = (len(type_cases) >= MIN_EPISODES and len(months) >= MIN_MONTHS
              and stocks >= MIN_STOCKS)
    return {
        "episodes": len(type_cases),
        "months": len(months),
        "stocks": stocks,
        "hits": sum(1 for case in type_cases if case.hit),
        "chance": chance,
        "usual": usual_mean,
        "edge": edge,
        "lo90": lo90,
        "hi90": hi90,
        "median_end": float(np.percentile(ends, 50.0)) if ends else None,
        "q25_end": float(np.percentile(ends, 25.0)) if ends else None,
        "q75_end": float(np.percentile(ends, 75.0)) if ends else None,
        "median_peak_hits": float(np.median(peaks)) if peaks else None,
        "enough": enough,
    }


def count_table(frame: pl.DataFrame, daily: pl.DataFrame, *, include_final: bool = False) -> pl.DataFrame:
    """One row per type × window × period, each with its summary."""
    rows: list[dict[str, Any]] = []
    cache: dict[tuple[int, str, tuple[str, ...]], dict[str, float]] = {}
    for type_id, (expects, _) in TYPES.items():
        for window in WINDOWS:
            counted = cases(frame, daily, type_id, window)
            for period, (first, last) in PERIODS.items():
                if period == "final" and not include_final:
                    continue
                part = [case for case in counted if first <= case.entry <= last]
                months = tuple(sorted({_month(case.entry) for case in part}))
                key = (window, expects, months)
                if key not in cache:
                    cache[key] = usual_rates(frame, daily, list(months), window, expects)
                rows.append({
                    "type": type_id,
                    "expects": expects,
                    "window": window,
                    "period": period,
                    **summarize(part, cache[key]),
                })
    return pl.DataFrame(rows, schema=COUNT_SCHEMA)


# ---------------------------------------------------------------- verdicts


def _row(table: pl.DataFrame, type_id: str, window: int, period: str) -> dict[str, Any] | None:
    part = table.filter(
        (pl.col("type") == type_id)
        & (pl.col("window") == window)
        & (pl.col("period") == period)
    )
    rows = part.rows(named=True)
    return rows[0] if rows else None


def _num(row: Mapping[str, Any] | None, key: str) -> float | None:
    if row is None:
        return None
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _chosen_window(table: pl.DataFrame, type_id: str) -> int | None:
    """Rule 14: the larger build edge among the windows that have enough evidence."""
    chosen: int | None = None
    best = -math.inf
    for window in WINDOWS:
        build = _row(table, type_id, window, "build")
        if build is None or not build.get("enough"):
            continue
        edge = _num(build, "edge")
        if edge is not None and edge > best:      # a tie keeps the shorter window
            chosen, best = window, edge
    return chosen


def _passes(
    qualifies: bool,
    build: Mapping[str, Any] | None,
    check: Mapping[str, Any] | None,
) -> bool:
    if not qualifies or check is None or not check.get("enough"):
        return False
    build_chance = _num(build, "chance")
    check_chance = _num(check, "chance")
    check_edge = _num(check, "edge")
    check_lo90 = _num(check, "lo90")
    if build_chance is None or check_chance is None or check_edge is None or check_lo90 is None:
        return False
    return (abs(check_chance - build_chance) <= CHECK_DRIFT
            and check_edge >= CHECK_EDGE
            and check_lo90 > 0.0)


def verdicts(table: pl.DataFrame) -> pl.DataFrame:
    """Rules 10, 12 and 14: choose the window, then say whether a type qualifies and passes."""
    rows: list[dict[str, Any]] = []
    for type_id, (expects, _) in TYPES.items():
        window = _chosen_window(table, type_id)
        build = _row(table, type_id, window, "build") if window is not None else None
        check = _row(table, type_id, window, "check") if window is not None else None
        final = _row(table, type_id, window, "final") if window is not None else None

        build_edge = _num(build, "edge")
        qualifies = window is not None and build_edge is not None and build_edge >= QUALIFY_EDGE
        passes = _passes(qualifies, build, check)

        shown_from = final if final is not None else check
        shown_chance = _num(shown_from, "chance")
        shown_usual = _num(shown_from, "usual")
        shown = None if shown_chance is None or shown_usual is None else min(
            CAP, shown_usual + SHRINK * (shown_chance - shown_usual))

        if window is None:
            status = "not enough evidence"
        elif not qualifies:
            status = "does not qualify"
        elif passes:
            status = "passes"
        else:
            status = "fails check"

        rows.append({
            "type": type_id,
            "expects": expects,
            "window": window,
            "status": status,
            "qualifies": qualifies,
            "passes": passes,
            "build_chance": _num(build, "chance"),
            "build_usual": _num(build, "usual"),
            "check_chance": _num(check, "chance"),
            "check_usual": _num(check, "usual"),
            "check_lo90": _num(check, "lo90"),
            "shown": shown,
        })
    return pl.DataFrame(rows, schema=VERDICT_SCHEMA)
