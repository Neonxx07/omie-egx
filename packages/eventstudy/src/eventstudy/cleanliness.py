"""Market cleanliness: did a stock move before its announcement — unusually
for itself, *and* unusually for the market at the same moment?

This is the UK regulator's published measure of information leakage, adapted
to daily EGX data. Sources, in ``docs/research/OPEN_SOURCE_SURVEY.md``:

* Dubow & Monteiro (FSA Occasional Paper 23, 2006) — the **own-history
  test**. An event shows an *abnormal pre-announcement price movement*
  (APPM) when its pre-event CAR exceeds the 90th percentile of the same-length
  CARs over a clean estimation window. The **market cleanliness statistic**
  is the share of events with an APPM.
* FCA research note, 19 November 2024 — the **market comparison test**,
  after Comerton-Forde & Putniņš. The own-history test confuses a volatile
  *market* with a leak: on a day everything moves, every stock looks
  unusual. So each stock's percentile *P* is ranked again against every other
  stock's *P* on the same day, giving *S*; an APPM counts only if both exceed
  the threshold. A percentile of percentiles.

**What this module refuses to do.**

* Guess. A window with missing data, too little trading, or a single-day
  move too large to be ordinary trading is *excluded with a reason*, never
  scored. The jump guard is a **backstop** for unadjusted corporate actions,
  not a substitute for applying them: a 10% bonus issue fits under any
  sensible guard and must be removed upstream (ADR 0045).
* Choose the direction afterwards. ``Side`` is fixed in the config before a
  run; the FCA test is one-sided (takeovers, rises), and testing both sides
  after seeing which one "worked" is the hindsight this project exists to
  avoid.
* Report a rate without its count, or without its baseline. Every result
  carries ``n_usable`` and the rate a placebo of non-event days produces.

Pure numpy. No I/O, no knowledge of where prices come from.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

import numpy as np
import numpy.typing as npt
from scipy import stats

Array = npt.NDArray[np.float64]

__all__ = [
    "CleanlinessConfig",
    "CleanlinessResult",
    "EventCleanliness",
    "Side",
    "log_returns_from_prices",
    "measure_cleanliness",
]


class Side(Enum):
    """Which pre-event moves count. Declared before the run, never after."""

    UP = "up"        # good-news events: the FCA's takeover case
    DOWN = "down"    # bad-news events: falls before the announcement
    BOTH = "both"    # magnitude only; weaker, and says so


@dataclass(frozen=True)
class CleanlinessConfig:
    """Windows are session offsets from the announcement session (day 0)."""

    estimation: tuple[int, int] = (-70, -11)
    event: tuple[int, int] = (-2, -1)
    threshold: float = 0.90
    side: Side = Side.UP
    min_traded_share: float = 0.60
    max_abs_daily_log_return: float = 0.25
    min_peers: int = 20
    min_estimation_windows: int = 20

    def __post_init__(self) -> None:
        e0, e1 = self.estimation
        v0, v1 = self.event
        if not (e0 < e1 < v0 <= v1 < 0):
            raise ValueError(
                "windows must be ordered estimation < event < day 0, and the "
                "event window must end before the announcement"
            )
        if not 0.5 < self.threshold < 1.0:
            raise ValueError("threshold is a percentile in (0.5, 1)")

    @property
    def event_length(self) -> int:
        return self.event[1] - self.event[0] + 1


@dataclass(frozen=True)
class EventCleanliness:
    event_id: str
    security: str
    event_day: date
    car: float | None = None
    own_percentile: float | None = None
    cross_percentile: float | None = None
    n_peers: int = 0
    appm_own: bool = False
    appm_market: bool = False
    excluded: str | None = None
    market_test_excluded: str | None = None


@dataclass(frozen=True)
class CleanlinessResult:
    config: CleanlinessConfig
    events: tuple[EventCleanliness, ...]
    placebo_own: float | None = None
    placebo_market: float | None = None
    placebo_draws: int = 0
    notes: tuple[str, ...] = field(default=())

    @property
    def usable(self) -> list[EventCleanliness]:
        return [e for e in self.events if e.excluded is None]

    @property
    def n_usable(self) -> int:
        return len(self.usable)

    @property
    def mcs_own(self) -> float | None:
        usable = self.usable
        return sum(e.appm_own for e in usable) / len(usable) if usable else None

    @property
    def market_usable(self) -> list[EventCleanliness]:
        return [e for e in self.usable if e.market_test_excluded is None]

    @property
    def mcs_market(self) -> float | None:
        usable = self.market_usable
        return sum(e.appm_market for e in usable) / len(usable) if usable else None

    def p_value_own(self) -> float | None:
        """One-sided binomial: more APPMs than the placebo rate predicts?"""
        return _binomial(sum(e.appm_own for e in self.usable), self.n_usable, self.placebo_own)

    def p_value_market(self) -> float | None:
        usable = self.market_usable
        return _binomial(sum(e.appm_market for e in usable), len(usable), self.placebo_market)

    def summary(self) -> dict[str, object]:
        return {
            "side": self.config.side.value,
            "estimation": list(self.config.estimation),
            "event_window": list(self.config.event),
            "threshold": self.config.threshold,
            "n_events": len(self.events),
            "n_usable": self.n_usable,
            "n_market_usable": len(self.market_usable),
            "mcs_own": self.mcs_own,
            "mcs_market": self.mcs_market,
            "placebo_own": self.placebo_own,
            "placebo_market": self.placebo_market,
            "placebo_draws": self.placebo_draws,
            "p_value_own": self.p_value_own(),
            "p_value_market": self.p_value_market(),
            "excluded": _count_reasons(self.events),
            "notes": list(self.notes),
        }


def _binomial(hits: int, n: int, rate: float | None) -> float | None:
    if not n or rate is None or not 0.0 < rate < 1.0:
        return None
    return float(stats.binomtest(hits, n, rate, alternative="greater").pvalue)


def _count_reasons(events: Sequence[EventCleanliness]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for e in events:
        if e.excluded:
            key = e.excluded.split(":")[0]
            counts[key] = counts.get(key, 0) + 1
    return counts


# ------------------------------------------------------------------ inputs


def log_returns_from_prices(
    grid: Sequence[date], prices: Mapping[date, float]
) -> tuple[Array, npt.NDArray[np.bool_]]:
    """Session-aligned log returns and a traded flag.

    A session with no trade carries a zero return after the security's first
    trade and NaN before it; the next traded session carries the whole move
    since the last trade. The traded flag lets the caller refuse windows where
    "no change" is really "no trading".
    """
    returns = np.full(len(grid), np.nan)
    traded = np.zeros(len(grid), dtype=bool)
    last: float | None = None
    for i, day in enumerate(grid):
        price = prices.get(day)
        if price is not None and price > 0:
            traded[i] = True
            if last is not None:
                returns[i] = math.log(price / last)
            last = price
        elif last is not None:
            returns[i] = 0.0
    return returns, traded


# ---------------------------------------------------------------- the test


def _abnormal(
    r: Array, market: Array | None, est: npt.NDArray[np.intp]
) -> Array | None:
    """Market-model abnormal returns, fitted on the clean estimation sessions.

    Falls back to mean-adjusted when there is no market series. Returns None
    when the estimation window cannot support a fit.
    """
    y = r[est]
    if market is None:
        return r - float(np.mean(y))
    x = market[est]
    if np.isnan(x).any() or float(np.var(x)) == 0.0:
        return None
    beta = float(np.cov(x, y, ddof=1)[0, 1] / np.var(x, ddof=1))
    alpha = float(np.mean(y) - beta * np.mean(x))
    return r - (alpha + beta * market)


def _directed(values: Array, side: Side) -> Array:
    if side is Side.UP:
        return values
    if side is Side.DOWN:
        return -values
    return np.abs(values)


def _percentile(sample: Array, value: float) -> float:
    """Mid-rank percentile: ties count half, so a flat series is not extreme."""
    below = float(np.sum(sample < value))
    ties = float(np.sum(sample == value))
    return (below + 0.5 * ties) / len(sample)


def _own_score(
    r: Array, traded: npt.NDArray[np.bool_], market: Array | None,
    t: int, config: CleanlinessConfig, masked: frozenset[int] = frozenset(),
) -> tuple[float, float] | str:
    """``(car, own_percentile)`` for day-0 index ``t``, or an exclusion reason.

    ``masked`` holds sessions belonging to the security's *other* events. They
    are kept out of the estimation window — both the fit and the distribution
    of "normal" CARs — because a leak before last quarter's announcement is
    not what an ordinary fortnight looks like. Without this, every repeated
    event makes the next one harder to detect (FCA: a *clean* estimation
    window).
    """
    e0, e1 = config.estimation
    v0, v1 = config.event
    if t + e0 < 1:
        return "history: not enough sessions before the event"
    est_range = range(t + e0, t + e1 + 1)
    clean = np.array([i for i in est_range if i not in masked], dtype=np.intp)
    evt = slice(t + v0, t + v1 + 1)
    span = r[t + e0 : t + v1 + 1]
    if np.isnan(span).any():
        return "missing: no price for part of the window"
    if float(np.mean(traded[t + e0 : t + e1 + 1])) < config.min_traded_share:
        return "thin: traded on too few estimation sessions"
    if float(np.max(np.abs(span))) > config.max_abs_daily_log_return:
        return "jump: a one-day move too large for ordinary trading (unadjusted action?)"
    if market is not None and np.isnan(market[t + e0 : t + v1 + 1]).any():
        return "missing: no market return for part of the window"

    ar = _abnormal(r, market, clean)
    if ar is None:
        return "fit: estimation window cannot support a market model"
    n = config.event_length
    starts = [s for s in range(t + e0, t + e1 - n + 2)
              if not any((s + k) in masked for k in range(n))]
    if len(starts) < config.min_estimation_windows:
        return "contaminated: too little clean estimation window left after masking other events"
    rolling = np.array([float(np.sum(ar[s : s + n])) for s in starts])
    car = float(np.sum(ar[evt]))
    directed = _directed(rolling, config.side)
    return car, _percentile(directed, float(_directed(np.array([car]), config.side)[0]))


def _session_index(grid: Sequence[date], day: date) -> int | None:
    """Day 0 is the first session on or after the announcement date."""
    for i, session in enumerate(grid):
        if session >= day:
            return i
    return None


def _masks(
    grid: Sequence[date], events: Sequence[tuple[str, str, date]], config: CleanlinessConfig
) -> dict[str, dict[int, frozenset[int]]]:
    """For each security, each event's day-0 index -> sessions of its other events.

    An event's own neighbourhood is its event window through day +1, the span
    in which announcement-related moves are expected.
    """
    by_security: dict[str, list[int]] = {}
    for _eid, sec, day in events:
        t = _session_index(grid, day)
        if t is not None:
            by_security.setdefault(sec, []).append(t)
    v0 = config.event[0]
    out: dict[str, dict[int, frozenset[int]]] = {}
    for sec, days in by_security.items():
        spans = {t: set(range(t + v0, t + 2)) for t in days}
        out[sec] = {
            t: frozenset(i for other, span in spans.items() if other != t for i in span)
            for t in days
        }
    return out


def _mask_for(masks: Mapping[str, Mapping[int, frozenset[int]]], sec: str, t: int,
              config: CleanlinessConfig) -> frozenset[int]:
    """Every event span of ``sec`` except one centred on ``t`` itself."""
    known = masks.get(sec, {})
    if t in known:
        return known[t]
    v0 = config.event[0]
    spans = [set(range(e + v0, e + 2)) for e in known]
    return frozenset(i for span in spans for i in span)


def _score_event(
    event_id: str, security: str, day: date, grid: Sequence[date],
    returns: Mapping[str, Array], traded: Mapping[str, npt.NDArray[np.bool_]],
    market: Array | None, config: CleanlinessConfig,
    masks: Mapping[str, Mapping[int, frozenset[int]]] | None = None,
) -> EventCleanliness:
    if security not in returns:
        return EventCleanliness(event_id, security, day, excluded="missing: no prices for security")
    t = _session_index(grid, day)
    if t is None:
        return EventCleanliness(event_id, security, day, excluded="history: event after the data ends")
    masks = masks or {}
    own = _own_score(returns[security], traded[security], market, t, config,
                     _mask_for(masks, security, t, config))
    if isinstance(own, str):
        return EventCleanliness(event_id, security, day, excluded=own)
    car, p_target = own

    peers: list[float] = []
    for other, r in returns.items():
        if other == security:
            continue
        scored = _own_score(r, traded[other], market, t, config,
                            _mask_for(masks, other, t, config))
        if not isinstance(scored, str):
            peers.append(scored[1])
    appm_own = p_target > config.threshold
    if len(peers) < config.min_peers:
        return EventCleanliness(
            event_id, security, day, car, p_target, None, len(peers), appm_own, False,
            market_test_excluded=f"peers: {len(peers)} scoreable, {config.min_peers} required",
        )
    s = _percentile(np.array(peers + [p_target]), p_target)
    return EventCleanliness(
        event_id, security, day, car, p_target, s, len(peers),
        appm_own, appm_own and s > config.threshold,
    )


def measure_cleanliness(
    grid: Sequence[date],
    returns: Mapping[str, Array],
    traded: Mapping[str, npt.NDArray[np.bool_]],
    events: Sequence[tuple[str, str, date]],
    *,
    market: Array | None = None,
    config: CleanlinessConfig | None = None,
    placebo_draws: int = 0,
    seed: int = 0,
    placebo_buffer: int = 20,
) -> CleanlinessResult:
    """Score every ``(event_id, security, announcement_date)``.

    ``placebo_draws`` > 0 scores that many random (security, session) pairs
    at least ``placebo_buffer`` sessions from any event of the same security,
    giving the APPM rate the method produces when nothing is announced. That
    rate — not the nominal 10% — is what an event rate is compared with,
    because thin trading and ties move the real baseline.
    """
    config = config or CleanlinessConfig()
    masks = _masks(grid, events, config)
    scored = tuple(
        _score_event(eid, sec, day, grid, returns, traded, market, config, masks)
        for eid, sec, day in events
    )

    placebo_own = placebo_market = None
    drawn = 0
    if placebo_draws:
        event_index: dict[str, list[int]] = {}
        for _eid, sec, day in events:
            t = _session_index(grid, day)
            if t is not None:
                event_index.setdefault(sec, []).append(t)
        rng = np.random.default_rng(seed)
        securities = sorted(returns)
        own_hits = market_hits = own_n = market_n = 0
        attempts = 0
        while drawn < placebo_draws and attempts < placebo_draws * 20:
            attempts += 1
            sec = securities[int(rng.integers(len(securities)))]
            t = int(rng.integers(len(grid)))
            if any(abs(t - e) <= placebo_buffer for e in event_index.get(sec, [])):
                continue
            result = _score_event("placebo", sec, grid[t], grid, returns, traded,
                                  market, config, masks)
            if result.excluded:
                continue
            drawn += 1
            own_n += 1
            own_hits += result.appm_own
            if result.market_test_excluded is None:
                market_n += 1
                market_hits += result.appm_market
        placebo_own = own_hits / own_n if own_n else None
        placebo_market = market_hits / market_n if market_n else None

    notes = (
        "Indirect measure: an APPM is consistent with leakage, not proof of it. "
        "Anticipation, rumour and public analysis also move prices.",
        f"Side fixed in advance: {config.side.value}.",
    )
    return CleanlinessResult(config, scored, placebo_own, placebo_market, drawn, notes)
