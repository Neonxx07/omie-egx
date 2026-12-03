"""The public entry point for running an event study.

Callers use ``study_events`` rather than ``engine.run_event_study``
directly, because this is the path that logs an ``ExperimentRun``. The
engine stays importable for testing its mechanics in isolation, but
anything whose result is going to be *used* must come through here
(``docs/BRIEF.md`` §1).
"""

from datetime import date
from typing import Any

from core.domain import ExperimentRun
from core.runlog import run_computation
from core.store import BitemporalStore
from core.types import EntityRef
from eventstudy.engine import MODEL_ID, EventStudyResult, run_event_study
from eventstudy.events import Event, EventStudyConfig


def _summarise(result: EventStudyResult) -> dict[str, Any]:
    """The record written to the immutable log.

    ``n_events`` and the exclusion count sit beside the CAAR deliberately: a
    logged result that cannot be re-read with its sample size is not
    auditable, and multiple-testing correction needs to know how many looks
    were taken and how large each was.
    """
    return {
        "event_type": result.event_type,
        "caar": result.caar,
        "caar_lower": result.interval.lower,
        "caar_upper": result.interval.upper,
        "confidence_level": result.interval.level,
        "n_events": result.n_events,
        "n_excluded": len(result.excluded),
        "estimation_window": [result.config.estimation_start, result.config.estimation_end],
        "event_window": [result.config.event_start, result.config.event_end],
        "beta_method": result.config.beta_method.value,
        "tests": {
            test.name: {
                "statistic": test.statistic,
                "p_value": test.p_value,
                "primary": test.primary,
            }
            for test in result.tests
        },
    }


def study_events(
    store: BitemporalStore,
    events: list[Event],
    benchmark: EntityRef,
    asof: date,
    config: EventStudyConfig | None = None,
    event_type: str | None = None,
) -> tuple[EventStudyResult, ExperimentRun]:
    """Run an event study and log the run.

    Returns the result and the ``ExperimentRun`` written, so a caller can
    cite the run id beside any number it displays.
    """
    resolved = config or EventStudyConfig()
    result, run = run_computation(
        store,
        model_id=MODEL_ID,
        parameters={
            "asof": asof.isoformat(),
            "benchmark": f"{benchmark.ticker}.{benchmark.venue}",
            "n_events_supplied": len(events),
            "event_type": event_type or (events[0].event_type if events else "unspecified"),
            "estimation_window": [resolved.estimation_start, resolved.estimation_end],
            "event_window": [resolved.event_start, resolved.event_end],
            "beta_method": resolved.beta_method.value,
        },
        compute=lambda: run_event_study(store, events, benchmark, asof, resolved, event_type),
        summarise=_summarise,
    )
    return result, run
