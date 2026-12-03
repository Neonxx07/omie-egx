"""Cash-or-market switch engine for pilot P2 (pure functions, no data access).

Why: pilot P2 asks whether a simple rule can beat holding the EGX index by moving
between the index and T-bills.  The planner runs this engine on real monthly series;
this module only defines the arithmetic, so the same code can be reviewed and tested
with made-up data.

No look-ahead: every signal reads only values dated at or before the decision month,
and the published-data lags (CPI, reserves) are explicit parameters.  A decision made
from month ``m`` is applied to month ``m + 1``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

__all__ = [
    "SwitchResult",
    "annualised",
    "lagged",
    "max_drawdown",
    "months_between",
    "run_switch",
    "signal_fx",
    "signal_realrate",
    "signal_reserves",
    "signal_trend",
    "to_usd",
    "worst_window",
]


def _shift(month: str, delta: int) -> str:
    """Return the "YYYY-MM" month ``delta`` months from ``month``."""
    year_text, month_text = month.split("-")
    total = int(year_text) * 12 + int(month_text) - 1 + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def months_between(first: str, last: str) -> list[str]:
    """Every "YYYY-MM" month from ``first`` to ``last`` inclusive."""
    months: list[str] = []
    current = first
    while current <= last:
        months.append(current)
        current = _shift(current, 1)
    return months


def lagged(series: Mapping[str, float], month: str, lag: int) -> float | None:
    """Value at ``month`` minus ``lag`` months, or None when that month is absent."""
    return series.get(_shift(month, -lag))


def signal_trend(index: Mapping[str, float], month: str, window: int = 10) -> bool | None:
    """True when the index sits below its own trailing mean.

    None when any month in the window is missing, because a partial mean would
    silently change the rule.
    """
    values: list[float] = []
    for offset in range(window - 1, -1, -1):
        value = index.get(_shift(month, -offset))
        if value is None:
            return None
        values.append(value)
    return index[month] < sum(values) / window


def signal_reserves(
    reserves: Mapping[str, float], month: str, lag: int = 2, span: int = 6
) -> bool | None:
    """True when reserves fell over ``span`` months, using the published lag."""
    latest = lagged(reserves, month, lag)
    earlier = lagged(reserves, month, lag + span)
    if latest is None or earlier is None:
        return None
    return latest < earlier


def signal_realrate(
    tbill_pct: Mapping[str, float],
    cpi: Mapping[str, float],
    month: str,
    lag: int = 2,
    threshold: float = 5.0,
) -> bool | None:
    """True when the T-bill yield beats realised CPI inflation by ``threshold`` points.

    Inflation is measured over the year ending at ``month - lag``, so the decision
    uses only CPI published by ``month``.
    """
    latest_cpi = lagged(cpi, month, lag)
    year_ago_cpi = lagged(cpi, month, lag + 12)
    yield_pct = tbill_pct.get(month)
    if latest_cpi is None or year_ago_cpi is None or yield_pct is None:
        return None
    if year_ago_cpi == 0:
        return None
    inflation = (latest_cpi / year_ago_cpi - 1) * 100
    return yield_pct - inflation > threshold


def signal_fx(
    egp_per_usd: Mapping[str, float],
    month: str,
    span: int = 3,
    threshold: float = 0.05,
) -> bool | None:
    """True when the pound depreciated by more than ``threshold`` over ``span`` months."""
    latest = egp_per_usd.get(month)
    earlier = lagged(egp_per_usd, month, span)
    if latest is None or earlier is None or earlier == 0:
        return None
    return latest / earlier - 1 > threshold


@dataclass(frozen=True)
class SwitchResult:
    """One switched path plus the two always-in benchmarks, all month-aligned."""

    months: tuple[str, ...]
    in_cash: tuple[bool, ...]
    monthly: tuple[float, ...]
    always_index: tuple[float, ...]
    always_cash: tuple[float, ...]
    switches: int


def run_switch(
    index: Mapping[str, float],
    tbill_pct: Mapping[str, float],
    signal: Callable[[str], bool | None],
    first: str,
    last: str,
    *,
    cost: float = 0.005,
) -> SwitchResult:
    """Run a monthly switch rule from ``first`` to ``last``.

    The position is decided at month ``m`` and held through ``m + 1``.  A None
    signal keeps the previous position, and the path starts invested.  Months with
    a missing index level or T-bill yield are skipped, leaving the position as it was.
    """
    held_months: list[str] = []
    in_cash: list[bool] = []
    monthly: list[float] = []
    always_index: list[float] = []
    always_cash: list[float] = []
    switches = 0
    position_in_cash = False

    decision_months = months_between(first, last)
    for decision in decision_months[:-1]:
        held = _shift(decision, 1)
        start_value = index.get(decision)
        end_value = index.get(held)
        yield_pct = tbill_pct.get(decision)
        if start_value is None or end_value is None or yield_pct is None:
            continue
        if start_value == 0:
            continue

        index_return = end_value / start_value - 1
        cash_return = yield_pct / 100 / 12

        wanted = signal(decision)
        next_in_cash = position_in_cash if wanted is None else wanted
        result = cash_return if next_in_cash else index_return
        if next_in_cash != position_in_cash:
            result -= cost
            switches += 1
        position_in_cash = next_in_cash

        held_months.append(held)
        in_cash.append(next_in_cash)
        monthly.append(result)
        always_index.append(index_return)
        always_cash.append(cash_return)

    return SwitchResult(
        months=tuple(held_months),
        in_cash=tuple(in_cash),
        monthly=tuple(monthly),
        always_index=tuple(always_index),
        always_cash=tuple(always_cash),
        switches=switches,
    )


def annualised(monthly: Sequence[float]) -> float:
    """Compound a monthly return series to a yearly rate; 0 for an empty series."""
    count = len(monthly)
    if count == 0:
        return 0.0
    growth = 1.0
    for value in monthly:
        growth *= 1 + value
    if growth <= 0:
        return -1.0
    return math.pow(growth, 12 / count) - 1


def worst_window(monthly: Sequence[float], months: int = 12) -> float | None:
    """Lowest compounded return over any run of ``months``; None when too short."""
    if months <= 0 or len(monthly) < months:
        return None
    worst: float | None = None
    for start in range(len(monthly) - months + 1):
        growth = 1.0
        for value in monthly[start : start + months]:
            growth *= 1 + value
        result = growth - 1
        if worst is None or result < worst:
            worst = result
    return worst


def max_drawdown(monthly: Sequence[float]) -> float:
    """Deepest peak-to-trough fall of the compounded path; 0 or negative."""
    peak = 1.0
    wealth = 1.0
    worst = 0.0
    for value in monthly:
        wealth *= 1 + value
        if wealth > peak:
            peak = wealth
        drawdown = wealth / peak - 1
        if drawdown < worst:
            worst = drawdown
    return worst


def to_usd(
    monthly_egp: Sequence[float],
    months: Sequence[str],
    egp_per_usd: Mapping[str, float],
) -> tuple[float, ...]:
    """Convert EGP monthly returns to USD using month-end rates.

    The first month's rate is taken from the month before it, so the series keeps
    the same length.  A missing rate is an error rather than a silent gap.
    """
    if len(monthly_egp) != len(months):
        raise ValueError("monthly returns and months must have the same length")
    converted: list[float] = []
    for result, month in zip(monthly_egp, months):
        previous = _shift(month, -1)
        start_rate = egp_per_usd.get(previous)
        end_rate = egp_per_usd.get(month)
        if start_rate is None or end_rate is None or end_rate == 0:
            raise ValueError(f"missing EGP/USD rate for {previous} or {month}")
        converted.append((1 + result) * start_rate / end_rate - 1)
    return tuple(converted)
