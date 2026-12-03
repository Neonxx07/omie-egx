"""The event study engine: AR → CAR → CAAR, with tests and provenance.

Reads only through the store's asof API, so an estimation window can never
see a price that was not public by the study's ``asof``. The benchmark is a
parameter rather than a constant, so a market-wide event — which moves the
local index and would show a mechanically zero abnormal return against it —
can be studied against an external benchmark using this same engine
(``docs/design/v2-scope.md`` §3).
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime

import numpy as np
import numpy.typing as npt

from core.store import BitemporalStore
from core.trials import trial_count
from core.types import Currency, EntityRef, Evidence, Interval, SourceRef, UnitKind
from eventstudy.beta import InsufficientData, MarketModel, fit_market_model
from eventstudy.events import Event, EventStudyConfig, ExcludedEvent, resolve_event_day
from eventstudy.returns import build_returns, trading_grid, window_days, window_is_complete
from eventstudy.significance import (
    BootstrapInterval,
    TestResult,
    bootstrap_caar_interval,
    corrado_rank_test,
    generalized_sign_test,
    parametric_t_test,
)

ENGINE = "event_study"
MODEL_ID = "eventstudy.market_model_v0"


@dataclass(frozen=True)
class EventResult:
    """One event's contribution."""

    event_id: str
    entity: EntityRef
    event_day: date
    model: MarketModel
    abnormal_returns: dict[date, float]
    cumulative_abnormal_return: float
    estimation_abnormal_returns: npt.NDArray[np.float64]
    event_abnormal_returns: npt.NDArray[np.float64]


@dataclass(frozen=True)
class EventStudyResult:
    """The pooled result.

    ``n_events`` is carried on every output and on both ``Evidence``
    objects. A CAAR from 12 events must be structurally distinguishable
    from one built on 400 (``docs/BRIEF.md`` §1), so it is never optional
    and never merely a footnote.
    """

    event_type: str
    asof: date
    caar: float
    n_events: int
    interval: BootstrapInterval
    tests: list[TestResult]
    per_event: list[EventResult]
    excluded: list[ExcludedEvent]
    caar_path: dict[int, float]
    """Mean cumulative abnormal return at each offset in the event window,
    for plotting the CAAR curve."""

    config: EventStudyConfig
    evidence: list[Evidence] = field(default_factory=list)

    @property
    def primary_tests(self) -> list[TestResult]:
        return [t for t in self.tests if t.primary]


class NoUsableEvents(Exception):
    """Raised when no event survived. Carries the exclusion reasons, because
    "why is N zero" is the whole question at that point."""

    def __init__(self, message: str, excluded: list[ExcludedEvent]) -> None:
        super().__init__(message)
        self.excluded = excluded


def _aligned_arrays(
    days: list[date],
    security: dict[date, float],
    market: dict[date, float],
) -> tuple[list[date], npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """Days where *both* series have a return, in order.

    Dropping on both sides together is what keeps the lead/lag terms in
    Dimson honest: the retained rows are contiguous in the sequence actually
    used, and no fabricated value is inserted to fill a hole.
    """
    kept = [day for day in days if day in security and day in market]
    return (
        kept,
        np.array([security[d] for d in kept], dtype=np.float64),
        np.array([market[d] for d in kept], dtype=np.float64),
    )


def run_event_study(
    store: BitemporalStore,
    events: list[Event],
    benchmark: EntityRef,
    asof: date,
    config: EventStudyConfig | None = None,
    event_type: str | None = None,
) -> EventStudyResult:
    """Study ``events`` against ``benchmark``, as known at ``asof``.

    Every price read is asof-filtered, so no window can see a bar published
    later than the study claims to have been run.
    """
    resolved = config or EventStudyConfig()
    benchmark_bars = store.bars_asof(benchmark, asof=asof)
    grid = trading_grid(benchmark_bars)
    if not grid:
        raise NoUsableEvents(f"benchmark {benchmark.ticker} has no usable bars as of {asof}", [])

    market_returns = build_returns(benchmark_bars, grid).returns

    per_event: list[EventResult] = []
    excluded: list[ExcludedEvent] = []

    for event in events:
        outcome = _study_one(store, event, grid, market_returns, asof, resolved)
        if isinstance(outcome, ExcludedEvent):
            excluded.append(outcome)
        else:
            per_event.append(outcome)

    if not per_event:
        raise NoUsableEvents(
            f"no event survived: {len(excluded)} excluded of {len(events)} supplied", excluded
        )

    cars = np.array([r.cumulative_abnormal_return for r in per_event], dtype=np.float64)
    caar = float(np.mean(cars))

    combined = [
        np.concatenate([r.estimation_abnormal_returns, r.event_abnormal_returns]) for r in per_event
    ]
    estimation_length = len(per_event[0].estimation_abnormal_returns)
    event_slice = slice(estimation_length, None)

    tests = [
        corrado_rank_test(combined, event_slice),
        generalized_sign_test(cars, [r.estimation_abnormal_returns for r in per_event]),
        parametric_t_test(cars),
    ]
    interval = bootstrap_caar_interval(
        cars, resolved.bootstrap_samples, resolved.confidence_level, resolved.random_seed
    )

    resolved_type = event_type or (events[0].event_type if events else "unspecified")
    result = EventStudyResult(
        event_type=resolved_type,
        asof=asof,
        caar=caar,
        n_events=len(per_event),
        interval=interval,
        tests=tests,
        per_event=per_event,
        excluded=excluded,
        caar_path=_caar_path(per_event, resolved),
        config=resolved,
    )
    # Evidence needs the assembled result (exclusion counts, per-event
    # provenance), so it is attached in a second step rather than threaded
    # through every constructor argument.
    return replace(result, evidence=_build_evidence(result, store, benchmark))


def _study_one(
    store: BitemporalStore,
    event: Event,
    grid: list[date],
    market_returns: dict[date, float],
    asof: date,
    config: EventStudyConfig,
) -> EventResult | ExcludedEvent:
    if event.entity is None:
        return ExcludedEvent(
            event.event_id,
            "market-wide event: needs an external benchmark, which this call did not supply "
            "(the local index would be moved by the event itself)",
        )

    event_day = resolve_event_day(event.timestamp, grid, config.market_close)
    if event_day is None:
        return ExcludedEvent(event.event_id, "no trading day on or after the event within the data")

    if not window_is_complete(grid, event_day, config.estimation_start, config.estimation_end):
        return ExcludedEvent(
            event.event_id,
            f"estimation window t{config.estimation_start}..t{config.estimation_end} extends "
            "beyond the available history",
        )
    if not window_is_complete(grid, event_day, config.event_start, config.event_end):
        return ExcludedEvent(
            event.event_id,
            f"event window t{config.event_start}..t{config.event_end} is not fully observed "
            f"as of {asof} — reporting a truncated window would mix window lengths",
        )

    security_bars = store.bars_asof(event.entity, asof=asof)
    if not security_bars:
        return ExcludedEvent(event.event_id, f"no price history for {event.entity.ticker}")
    security_returns = build_returns(security_bars, grid).returns

    estimation_days = window_days(grid, event_day, config.estimation_start, config.estimation_end)
    _, security_estimation, market_estimation = _aligned_arrays(
        estimation_days, security_returns, market_returns
    )

    try:
        model = fit_market_model(
            security_estimation,
            market_estimation,
            method=config.beta_method,
            lags=config.dimson_lags,
            min_observations=config.min_estimation_observations,
        )
    except InsufficientData as exc:
        return ExcludedEvent(event.event_id, f"market model not estimable: {exc}")

    event_window = window_days(grid, event_day, config.event_start, config.event_end)
    abnormal: dict[date, float] = {}
    for day in event_window:
        security_return = security_returns.get(day)
        market_return = market_returns.get(day)
        if security_return is None or market_return is None:
            # Not filled: a day the security did not trade contributes no
            # abnormal return. The CAR is a sum over observed days.
            continue
        abnormal[day] = security_return - model.normal_return(market_return)

    if not abnormal:
        return ExcludedEvent(event.event_id, "no usable trading days inside the event window")

    estimation_abnormal = np.array(
        [
            security_estimation[i] - model.normal_return(market_estimation[i])
            for i in range(len(security_estimation))
        ],
        dtype=np.float64,
    )

    return EventResult(
        event_id=event.event_id,
        entity=event.entity,
        event_day=event_day,
        model=model,
        abnormal_returns=abnormal,
        cumulative_abnormal_return=float(sum(abnormal.values())),
        estimation_abnormal_returns=estimation_abnormal,
        event_abnormal_returns=np.array(list(abnormal.values()), dtype=np.float64),
    )


def _caar_path(results: list[EventResult], config: EventStudyConfig) -> dict[int, float]:
    """Mean cumulative abnormal return by event-window offset."""
    path: dict[int, float] = {}
    running: dict[str, float] = {r.event_id: 0.0 for r in results}
    for offset in range(config.event_start, config.event_end + 1):
        values: list[float] = []
        for result in results:
            days = sorted(result.abnormal_returns)
            index = offset - config.event_start
            if index < len(days):
                running[result.event_id] += result.abnormal_returns[days[index]]
            values.append(running[result.event_id])
        path[offset] = float(np.mean(values)) if values else 0.0
    return path


def _build_evidence(
    result: EventStudyResult, store: BitemporalStore, benchmark: EntityRef
) -> list[Evidence]:
    """One Evidence per pooled output, with full provenance.

    The numeraire is taken from the securities' own bars rather than
    assumed: an abnormal return computed from EGP prices is an EGP return
    (``docs/BRIEF.md`` §1, ADR 0009).
    """
    currency = _infer_currency(store, result, benchmark)
    entity = result.per_event[0].entity

    provenance = [
        SourceRef(description=f"benchmark {benchmark.ticker}.{benchmark.venue}, bars visible asof {result.asof}"),
        *[
            SourceRef(
                description=(
                    f"event {r.event_id}: {r.entity.ticker} t0={r.event_day.isoformat()}, "
                    f"beta={r.model.beta:.4f} ({r.model.method.value}, "
                    f"n={r.model.n_observations})"
                )
            )
            for r in result.per_event[:25]
        ],
    ]
    if len(result.per_event) > 25:
        provenance.append(
            SourceRef(description=f"... and {len(result.per_event) - 25} further events")
        )

    # Every output here carries a p-value, so every output must also carry
    # the search that produced it. Read from the log (core.trials), never
    # supplied -- see ADR 0028.
    trials = trial_count(store, MODEL_ID)

    assumptions: dict[str, object] = {
        "trials": trials.summary(),
        "estimation_window": f"t{result.config.estimation_start}..t{result.config.estimation_end} (trading days)",
        "event_window": f"t{result.config.event_start}..t{result.config.event_end} (trading days)",
        "beta_method": result.config.beta_method.value,
        "thin_trading": (
            "days the security did not trade are EXCLUDED, never forward-filled; "
            "a fabricated flat price would inject a false zero return and bias beta toward zero"
        ),
        "primary_inference": (
            "non-parametric (rank and generalized sign) tests are primary; the t-test assumes a "
            "normality that thin trading breaks and is reported for comparison only"
        ),
        "interval_basis": f"percentile bootstrap over events, {result.interval.samples} resamples, seeded",
        "events_excluded": len(result.excluded),
        "exclusion_reasons": sorted({e.reason for e in result.excluded})[:10],
        "not_causal": (
            "an abnormal return is a co-movement measured against a fitted market model; it is not "
            "evidence that the event caused the move"
        ),
    }

    caar_evidence = Evidence(
        asof=result.asof,
        entity=entity,
        engine=ENGINE,
        model_id=MODEL_ID,
        value=result.caar,
        uncertainty=Interval(
            lower=result.interval.lower,
            upper=result.interval.upper,
            level=result.interval.level,
        ),
        unit_kind=UnitKind.RETURN,
        numeraire=currency,
        provenance=provenance,
        assumptions={**assumptions, "quantity": f"CAAR over t{result.config.event_start}..t{result.config.event_end}"},
        n_observations=result.n_events,
    )

    test_evidence = [
        Evidence(
            asof=result.asof,
            entity=entity,
            engine=ENGINE,
            model_id=MODEL_ID,
            value=test.statistic,
            # A test statistic has no meaningful interval of its own; the
            # p-value carries the inference, and the CAAR above carries the
            # bootstrap band. Recorded as a degenerate interval rather than
            # inventing one.
            uncertainty=Interval(lower=test.statistic, upper=test.statistic),
            unit_kind=UnitKind.DIMENSIONLESS,
            numeraire=None,
            provenance=provenance[:1],
            assumptions={
                "test": test.name,
                "p_value": test.p_value,
                "primary": test.primary,
                "note": test.note,
                # A p-value without the trial count behind it is not
                # interpretable; they travel together or not at all.
                "trials": trials.summary(),
            },
            n_observations=test.n_observations,
        )
        for test in result.tests
    ]

    return [caar_evidence, *test_evidence]


def _infer_currency(
    store: BitemporalStore, result: EventStudyResult, benchmark: EntityRef
) -> Currency:
    bars = store.bars_asof(result.per_event[0].entity, asof=result.asof)
    if bars:
        return bars[-1].currency
    benchmark_bars = store.bars_asof(benchmark, asof=result.asof)
    return benchmark_bars[-1].currency if benchmark_bars else Currency.EGP
