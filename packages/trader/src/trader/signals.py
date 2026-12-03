"""Setups, evidence and signals — a signal never travels without its record.

ADR 0048: OMIE may say BUY or SELL, but only as a :class:`Signal` that
carries its :class:`Evidence` — how often the same setup fired and worked on
this security before, the base rate it has to beat over the same horizon,
the data date and the inputs. The :attr:`Signal.status` is decided here, by
rule, never by the caller:

* ``actionable`` — enough independent past occurrences (``MIN_OCCURRENCES``),
  a hit rate above the base rate, **and** a false-discovery-controlled
  q-value ≤ ``FDR`` (Benjamini–Hochberg across every security × setup the
  scan evaluated). Scanning many pairs makes some look good by luck; the
  correction is what keeps those out.
* ``no_edge`` — enough history, but not better than the base rate.
* ``insufficient_evidence`` — too few past occurrences to say.

**The live record overrules the backtest** (ADR 0049, ``trader.journal``):
when the prediction journal has scored enough of this setup's own live
predictions, a verdict of ``live edge`` makes the signal actionable and
``contradicted`` makes it ``no_edge``, whatever the history says.

Only ``actionable`` signals are presented as recommendations; the others are
shown as what they are. ESTHMR data may never be an input (its terms forbid
turning it into trading advice), and a signal naming it is refused.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

import numpy as np
import numpy.typing as npt

__all__ = [
    "FDR",
    "FORBIDDEN_INPUTS",
    "MIN_OCCURRENCES",
    "SETUPS",
    "Direction",
    "Evidence",
    "Plan",
    "Setup",
    "Signal",
    "SignalStatus",
    "benjamini_hochberg",
    "binomial_upper_tail",
    "rsi",
    "wilson_interval",
]

Array = npt.NDArray[np.float64]
MIN_OCCURRENCES = 30
FDR = 0.10
FORBIDDEN_INPUTS = ("esthmr",)


class Direction(Enum):
    BUY = "BUY"
    SELL = "SELL"

    @property
    def sign(self) -> int:
        return 1 if self is Direction.BUY else -1


class SignalStatus(Enum):
    ACTIONABLE = "actionable"
    NO_EDGE = "no_edge"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


# ---------------------------------------------------------------- setups (point-in-time)

def _rolling(values: Array, window: int, fn: Callable[[Array], float]) -> Array:
    out = np.full(len(values), np.nan)
    for k in range(window, len(values)):
        out[k] = fn(values[k - window:k])          # strictly the *previous* window
    return out


def rsi(close: Array, period: int = 14) -> Array:
    """Wilder's RSI, computed with information up to each day only."""
    out = np.full(len(close), np.nan)
    if len(close) <= period:
        return out
    delta = np.diff(close)
    gain, loss = np.clip(delta, 0, None), np.clip(-delta, 0, None)
    avg_g, avg_l = gain[:period].mean(), loss[:period].mean()
    for k in range(period, len(close)):
        if k > period:
            avg_g = (avg_g * (period - 1) + gain[k - 1]) / period
            avg_l = (avg_l * (period - 1) + loss[k - 1]) / period
        out[k] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
    return out


@dataclass(frozen=True)
class Setup:
    name: str
    direction: Direction
    description: str
    fires: Callable[[Array, Array], npt.NDArray[np.bool_]]


def _breakout(close: Array, volume: Array) -> npt.NDArray[np.bool_]:
    return np.asarray(close > _rolling(close, 20, np.max), dtype=bool)


def _breakdown(close: Array, volume: Array) -> npt.NDArray[np.bool_]:
    return np.asarray(close < _rolling(close, 20, np.min), dtype=bool)


def _oversold(close: Array, volume: Array) -> npt.NDArray[np.bool_]:
    return np.asarray(rsi(close) < 30, dtype=bool)


def _overbought(close: Array, volume: Array) -> npt.NDArray[np.bool_]:
    return np.asarray(rsi(close) > 70, dtype=bool)


SETUPS: tuple[Setup, ...] = (
    Setup("breakout_20d", Direction.BUY, "close above the highest close of the previous 20 sessions", _breakout),
    Setup("breakdown_20d", Direction.SELL, "close below the lowest close of the previous 20 sessions", _breakdown),
    Setup("rsi_oversold", Direction.BUY, "14-session RSI below 30", _oversold),
    Setup("rsi_overbought", Direction.SELL, "14-session RSI above 70", _overbought),
)


# ---------------------------------------------------------------- evidence and signal

def wilson_interval(wins: int, n: int, z: float = 1.645) -> tuple[float, float]:
    """90% Wilson score interval for a hit rate."""
    if n == 0:
        return 0.0, 1.0
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def binomial_upper_tail(wins: int, n: int, p: float) -> float:
    """P(X ≥ wins) for X ~ Binomial(n, p): how surprising the record is if the
    setup were no better than the base rate."""
    if n == 0:
        return 1.0
    p = min(max(p, 1e-12), 1 - 1e-12)
    return min(1.0, sum(math.comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(wins, n + 1)))


def benjamini_hochberg(pvalues: list[float]) -> list[float]:
    """q-values, in the input order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    q = [1.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, pvalues[i] * m / rank)
        q[i] = running
    return q


@dataclass(frozen=True)
class Evidence:
    horizon: int                 # sessions ahead the outcome is judged
    occurrences: int             # independent past firings (not within `horizon` of each other)
    wins: int                    # outcome in the signal's direction
    hit_rate: float | None
    hit_rate_interval: tuple[float, float]
    base_rate: float | None      # share of all eligible days with the same outcome
    median_return: float | None  # signed in the signal's direction
    first_date: date | None
    last_date: date | None
    excluded_quarantine: int     # past firings dropped: a quarantined session in the window
    p_value: float = 1.0         # binomial, wins vs the base rate
    q_value: float = 1.0         # after Benjamini–Hochberg over the scan's family (= p alone)
    family_size: int = 1
    live_scored: int = 0         # this setup's predictions scored live by the journal
    live_wins: int = 0
    live_verdict: str = ""       # "" | learning | live edge | no live edge | contradicted


@dataclass(frozen=True)
class Plan:
    entry: float                 # the signal day's close
    stop: float
    target: float
    risk_per_share: float
    reward_to_risk: float


@dataclass(frozen=True)
class Signal:
    isin: str
    ticker: str
    setup: str
    direction: Direction
    as_of: date
    evidence: Evidence
    plan: Plan | None
    inputs: tuple[str, ...]
    notes: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        bad = [i for i in self.inputs if any(f in i.lower() for f in FORBIDDEN_INPUTS)]
        if bad:
            raise ValueError(f"forbidden signal input(s) {bad}: ESTHMR data may not drive signals")

    @property
    def status(self) -> SignalStatus:
        e = self.evidence
        if e.live_verdict == "contradicted":
            return SignalStatus.NO_EDGE
        if e.live_verdict == "live edge":
            return SignalStatus.ACTIONABLE
        if e.occurrences < MIN_OCCURRENCES or e.hit_rate is None or e.base_rate is None:
            return SignalStatus.INSUFFICIENT_EVIDENCE
        edge = e.hit_rate > e.base_rate and e.q_value <= FDR
        return SignalStatus.ACTIONABLE if edge else SignalStatus.NO_EDGE

    @property
    def headline(self) -> str:
        e = self.evidence
        if self.status is SignalStatus.INSUFFICIENT_EVIDENCE:
            return f"{self.ticker}: {self.setup} fired — insufficient evidence ({e.occurrences} past occurrences)"
        verdict = self.direction.value if self.status is SignalStatus.ACTIONABLE else "no edge"
        return (f"{self.ticker}: {verdict} — {self.setup}; worked {e.wins}/{e.occurrences} "
                f"({e.hit_rate:.0%}, 90% CI {e.hit_rate_interval[0]:.0%}–{e.hit_rate_interval[1]:.0%}) "
                f"vs base rate {e.base_rate:.0%} over {e.horizon} sessions; "
                f"q={e.q_value:.2f} of {e.family_size} tested"
                + (f"; live {e.live_wins}/{e.live_scored} ({e.live_verdict})" if e.live_scored else ""))
