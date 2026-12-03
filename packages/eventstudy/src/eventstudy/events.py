"""The abstract event, and the study's configuration.

``Event`` is deliberately **not** "a corporate disclosure". Per
``docs/design/v2-scope.md`` §3, a macro release must be able to use this
engine later without a rewrite, and the two differ in ways the type has to
accommodate from the start:

- a disclosure targets one issuer; a macro release targets the whole market,
  so ``entity`` is optional;
- macro events are studied against a *surprise* (actual minus expected),
  not against the event's occurrence, so ``metadata`` carries numeric
  covariates;
- a market-wide event moves the benchmark itself, which is why the
  benchmark is a parameter of the study rather than a constant.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import Enum
from typing import Any

from core.types import EntityRef


class BetaMethod(Enum):
    """Which normal-return specification the abnormal return is measured
    against.

    Three of the four estimate a market-model beta; ``MEAN_ADJUSTED`` does
    not, which is why the name is now slightly narrower than the contents.
    Kept rather than renamed because it is referenced across the package and
    in committed ADRs.

    ``docs/BRIEF.md`` §4 requires a thin-trading correction: "EGX has many
    names that don't trade daily; naive OLS betas on non-synchronous data
    are severely biased."
    """

    OLS = "ols"
    """Naive contemporaneous regression. Included for comparison and to make
    the bias visible in tests — not appropriate for thin names."""

    DIMSON = "dimson"
    """Dimson (1979) aggregated coefficients: regress on lagged, current and
    leading market returns, then sum the slopes."""

    SCHOLES_WILLIAMS = "scholes_williams"
    """Scholes-Williams (1977): combine lag/current/lead univariate betas,
    scaled by the market's own first-order autocorrelation."""

    MEAN_ADJUSTED = "mean_adjusted"
    """No market term at all: the normal return is the estimation-window
    mean, so ``AR = R_it - mean(R_i)``.

    Attractive because it needs no benchmark — which is exactly why it is
    dangerous here. **It removes no market movement.** When events cluster
    in calendar time, the market component is *common* across them, so it
    accumulates in the CAAR instead of averaging out, and the study reports
    a significant abnormal return where the true stock-specific effect is
    zero. See ADR 0031; the failure is demonstrated in
    ``test_event_clustering.py`` and is the headline limitation of this
    specification, not a caveat."""


@dataclass(frozen=True)
class Event:
    """One event, of any kind.

    ``timestamp`` is when the event became *public*, not when it took
    effect — the distinction that decides which trading day is t=0. A
    disclosure published after the close is only actionable from the next
    session (ADR 0013).
    """

    event_id: str
    event_type: str
    timestamp: datetime
    scheduled: bool
    entity: EntityRef | None = None
    """``None`` for a market-wide event (a rate decision, a CPI release)."""

    metadata: dict[str, Any] = field(default_factory=dict)
    """Numeric covariates such as a policy surprise. Unused by the current
    engine; carried so macro studies need no schema change."""


@dataclass(frozen=True)
class EventStudyConfig:
    """Windows are in **trading days relative to t=0**, never calendar days.

    Defaults are ``docs/BRIEF.md`` §4's: estimation t−250..t−31, event
    window t−10..t+30.
    """

    estimation_start: int = -250
    estimation_end: int = -31
    event_start: int = -10
    event_end: int = 30

    beta_method: BetaMethod = BetaMethod.DIMSON
    dimson_lags: int = 1
    """Leads and lags each side. 1 is the usual choice for daily data."""

    market_close: time = time(14, 15)
    """EGX closes 14:15 EET (``docs/BRIEF.md`` §3). An event published at or
    after this time has t=0 on the following trading day."""

    min_estimation_observations: int = 30
    """Below this, a per-event regression is describing noise. The event is
    excluded and the reason recorded, rather than contributing a meaningless
    beta to the pooled result."""

    bootstrap_samples: int = 2000
    confidence_level: float = 0.95
    random_seed: int = 20260416
    """Bootstrap resampling is seeded so a published interval is
    reproducible. An unseeded interval that moves between runs cannot be
    cited."""

    def __post_init__(self) -> None:
        if self.estimation_start >= self.estimation_end:
            raise ValueError("estimation_start must precede estimation_end")
        if self.event_start > self.event_end:
            raise ValueError("event_start must not exceed event_end")
        if self.estimation_end >= self.event_start:
            raise ValueError(
                "the estimation window must end before the event window begins, "
                f"got estimation_end={self.estimation_end} and event_start={self.event_start}; "
                "overlapping them would fit the model on the event it is meant to measure"
            )
        if not 0.0 < self.confidence_level < 1.0:
            raise ValueError("confidence_level must be strictly between 0 and 1")

    @property
    def event_window_length(self) -> int:
        return self.event_end - self.event_start + 1


@dataclass(frozen=True)
class ExcludedEvent:
    """An event that could not be studied, and why.

    Exclusions are reported, never silently dropped: an engine that quietly
    discards the events it cannot handle reports a CAAR over a
    self-selected sample.
    """

    event_id: str
    reason: str


def resolve_event_day(
    timestamp: datetime, trading_days: list[date], market_close: time
) -> date | None:
    """Map an event timestamp to its t=0 trading day.

    Published before the close on a trading day → that day. Published at or
    after the close, or on a non-trading day → the next trading day. Returns
    ``None`` if no trading day on or after the event exists in the grid.

    ``trading_days`` must be sorted ascending.
    """
    earliest = timestamp.date()
    if timestamp.time() >= market_close:
        # After the close: the market's first chance to react is the next
        # session, whatever the calendar says the next day is.
        earliest = date.fromordinal(earliest.toordinal() + 1)

    for day in trading_days:
        if day >= earliest:
            return day
    return None
