"""The public entry point for valuing gold.

Callers use ``value_gold`` rather than ``GoldMacroStateModel.value``
directly, because this is the path that logs an ``ExperimentRun``. The model
class stays importable for testing its mechanics in isolation, but anything
whose result is going to be *used* — a report, the Phase 3c UI, a future
divergence dashboard — must come through here.
"""

from datetime import datetime

from core.domain import ExperimentRun
from core.store import BitemporalStore
from core.valuation import ValuationResult
from gold.adapters.base import run_valuation
from gold.model import GoldMacroStateModel


def value_gold(
    store: BitemporalStore,
    asof: datetime,
    model: GoldMacroStateModel | None = None,
) -> tuple[ValuationResult, ExperimentRun]:
    """Value gold as of ``asof`` and log the run.

    Returns both the result and the ``ExperimentRun`` that was written, so a
    caller can cite the run id alongside any number it displays.
    """
    resolved = model or GoldMacroStateModel()
    return run_valuation(
        store,
        model_id=resolved.model_id,
        parameters={"asof": asof.isoformat(), "confidence_level": resolved.confidence_level},
        compute=lambda: resolved.value(store, asof),
    )
