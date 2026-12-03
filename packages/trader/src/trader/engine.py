"""Evidence for a setup on one security, and the plan for today's signal.

**No look-ahead.** A setup is evaluated at day *t* from data up to *t*. Its
outcome is the close *H* sessions later, signed in the setup's direction, so
only firings at least *H* sessions before the last day are scored. The
firing on the last day is the live signal; it is never part of its own
evidence.

**Independence.** Firings within *H* sessions of a scored firing are not
counted again (they share the same outcome window); this keeps the
occurrence count honest for the interval.

**Quarantine.** A firing whose window [t, t+H] contains a quarantined
session (corporate action or data break) is excluded and counted.

**Base rate.** The share of all eligible days (same security, same horizon,
quarantine-clean) whose *H*-session outcome had the same sign — what "any
day" would have given.

**Plan.** Entry = the signal day's close. Stop distance = 2 × the
20-session standard deviation of daily returns × √5 (a two-sigma week), the
same rule for every setup. Target = 2× the risk. No plan is produced when
the stop would risk more than ``MAX_RISK`` of the entry or the target would
not be a positive price.
"""

from __future__ import annotations

from datetime import date

import numpy as np

from trader.signals import (
    Array, Direction, Evidence, Plan, Setup, Signal, binomial_upper_tail, wilson_interval,
)

__all__ = ["DEFAULT_HORIZON", "evaluate", "plan_for", "signal_today"]

DEFAULT_HORIZON = 20
VOL_WINDOW = 20
REWARD_TO_RISK = 2.0
MAX_RISK = 0.10


def _clean(quarantined: set[int], start: int, end: int) -> bool:
    return not any(start <= q <= end for q in quarantined)


def evaluate(setup: Setup, dates: list[date], close: Array, volume: Array,
             quarantined: set[int], horizon: int = DEFAULT_HORIZON) -> Evidence:
    n = len(close)
    fired = setup.fires(close, volume)
    sign = setup.direction.sign
    outcome = np.full(n, np.nan)
    outcome[: n - horizon] = sign * (close[horizon:] / close[: n - horizon] - 1)

    eligible = [k for k in range(n - horizon) if np.isfinite(outcome[k]) and _clean(quarantined, k, k + horizon)]
    base = float(np.mean(outcome[eligible] > 0)) if eligible else None

    scored: list[int] = []
    excluded = 0
    last_scored = -10**9
    for k in range(n - horizon):
        if not fired[k] or k - last_scored < horizon:
            continue
        if not _clean(quarantined, k, k + horizon):
            # The window is consumed: scoring a later firing inside it instead
            # would substitute a different (later) entry and bias the record.
            excluded += 1
            last_scored = k
            continue
        scored.append(k)
        last_scored = k
    wins = int(np.sum(outcome[scored] > 0)) if scored else 0
    return Evidence(
        horizon=horizon, occurrences=len(scored), wins=wins,
        hit_rate=wins / len(scored) if scored else None,
        hit_rate_interval=wilson_interval(wins, len(scored)),
        base_rate=base,
        median_return=float(np.median(outcome[scored])) if scored else None,
        first_date=dates[scored[0]] if scored else None,
        last_date=dates[scored[-1]] if scored else None,
        excluded_quarantine=excluded,
        p_value=binomial_upper_tail(wins, len(scored), base) if scored and base is not None else 1.0,
        q_value=binomial_upper_tail(wins, len(scored), base) if scored and base is not None else 1.0)


def plan_for(direction: Direction, close: Array) -> tuple[Plan | None, str]:
    if len(close) <= VOL_WINDOW + 1:
        return None, "no plan: too little history for a volatility stop"
    entry = float(close[-1])
    returns = np.diff(np.log(close[-VOL_WINDOW - 1:]))
    distance = 2 * float(np.std(returns, ddof=1)) * np.sqrt(5)
    if not np.isfinite(distance) or distance <= 0:
        return None, "no plan: no price variation to set a stop from"
    if distance > MAX_RISK:
        return None, f"no plan: a two-sigma stop would risk {distance:.0%} of the entry (max {MAX_RISK:.0%})"
    risk = entry * distance
    stop = entry - direction.sign * risk
    target = entry + direction.sign * REWARD_TO_RISK * risk
    if target <= 0 or stop <= 0:
        return None, "no plan: the target or stop would not be a positive price"
    return Plan(entry=entry, stop=stop, target=target, risk_per_share=risk,
                reward_to_risk=REWARD_TO_RISK), ""


def signal_today(setup: Setup, isin: str, ticker: str, dates: list[date], close: Array,
                 volume: Array, quarantined: set[int], inputs: tuple[str, ...],
                 horizon: int = DEFAULT_HORIZON) -> Signal | None:
    """The live signal on the last day, with its evidence — or None if the
    setup did not fire today, or today's window is quarantined."""
    if len(close) < 2 * horizon or not bool(setup.fires(close, volume)[-1]):
        return None
    notes: list[str] = []
    if not _clean(quarantined, len(close) - horizon, len(close) - 1):
        return None
    evidence = evaluate(setup, dates, close, volume, quarantined, horizon)
    plan, why = plan_for(setup.direction, close)
    if plan is None:
        notes.append(why)
    return Signal(isin, ticker, setup.name, setup.direction, dates[-1], evidence, plan, inputs,
                  tuple(notes))
