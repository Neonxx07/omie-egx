"""OMIE event study engine (Phase 4b).

AR → CAR → CAAR against a market model with a thin-trading beta correction,
tested with non-parametric statistics as primary. Fixtures only so far — the
engine is correct and tested; its first real result waits on EGX history and
MCDR corporate actions (``docs/data-sources/eodhd.md``).
"""

from eventstudy.beta import InsufficientData, MarketModel, fit_market_model
from eventstudy.engine import EventResult, EventStudyResult, NoUsableEvents, run_event_study
from eventstudy.events import BetaMethod, Event, EventStudyConfig, ExcludedEvent
from eventstudy.study import study_events

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "BetaMethod",
    "Event",
    "EventResult",
    "EventStudyConfig",
    "EventStudyResult",
    "ExcludedEvent",
    "InsufficientData",
    "MarketModel",
    "NoUsableEvents",
    "fit_market_model",
    "run_event_study",
    "study_events",
]
