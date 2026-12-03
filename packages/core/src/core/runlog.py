"""Chokepoints that guarantee ``log_run`` is never skipped.

`docs/BRIEF.md` §1 requires *every* research or acquisition run to append to
the immutable experiment log, and warns that retrofitting it later "means
early experiments go uncounted, which defeats its entire purpose
(multiple-testing correction)".

Routing every run through here is what makes that structural rather than a
convention each call site has to remember: the functions below are the only
places that both write data and log, so a run cannot do one without the
other.

These began in ``gold.adapters.base`` and moved here when the EGX price
adapter needed them too — they were never gold-specific, only gold-first.
``gold.adapters.base`` re-exports them, so existing callers are unaffected.
"""

import subprocess
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from core.domain import Bar, ExperimentRun, MacroObservation, RunKind
from core.store import BitemporalStore
from core.valuation import ValuationResult


def current_git_sha() -> str:
    """Best-effort git SHA for the audit trail. Falls back to "unknown"
    rather than raising — a missing checkout must never stop a run, only
    make its provenance less precise."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return result.stdout.strip()
    except Exception:
        return "unknown"


def _new_run(
    model_id: str,
    parameters: dict[str, Any],
    result: dict[str, Any],
    kind: RunKind,
) -> ExperimentRun:
    """``kind`` is supplied by the chokepoint, not by the caller.

    Each chokepoint knows what it is: fetching data or testing a hypothesis.
    Leaving that to the caller would let a researcher mark a hypothesis test
    as ingestion and disappear from their own trial count.
    """
    return ExperimentRun(
        run_id=str(uuid.uuid4()),
        # Timezone-aware. utcnow() returns a naive datetime, which cannot be
        # compared with the aware timestamps the document components produce
        # (TypeError), and is deprecated from Python 3.12.
        timestamp=datetime.now(timezone.utc),
        model_id=model_id,
        parameters=parameters,
        git_sha=current_git_sha(),
        result=result,
        kind=kind,
    )


def run_macro_ingestion(
    store: BitemporalStore,
    model_id: str,
    parameters: dict[str, Any],
    fetch: Callable[[], list[MacroObservation]],
) -> ExperimentRun:
    """Fetch macro observations, seed, and log — the one path every macro
    adapter run takes."""
    observations = fetch()
    store.seed_macro_observations(observations)
    run = _new_run(model_id, parameters, {"observations_written": len(observations)}, RunKind.INGESTION)
    store.log_run(run)
    return run


def run_bar_ingestion(
    store: BitemporalStore,
    model_id: str,
    parameters: dict[str, Any],
    fetch: Callable[[], list[Bar]],
    findings: Callable[[], dict[str, Any]] | None = None,
) -> ExperimentRun:
    """Fetch price bars, seed, and log.

    ``parameters`` is written verbatim into the immutable log, so callers
    must never place a credential in it.

    ``findings`` is a **callable**, deliberately: it is evaluated *after*
    ``fetch``, so it can report on what the fetch actually found. Passing a
    plain dict here would be evaluated at the call site before the fetch had
    run, and would silently always be empty — a bug this signature exists to
    make impossible.

    Findings carry per-run data-quality results (calendar violations, for
    example), which matter more than usual here: with only one licensed
    price source, automated cross-source reconciliation is unavailable (see
    ``docs/data-sources/eodhd.md`` §5).
    """
    bars = fetch()
    store.seed_bars(bars)
    result: dict[str, Any] = {"bars_written": len(bars)}
    if findings is not None:
        result.update(findings())
    run = _new_run(model_id, parameters, result, RunKind.INGESTION)
    store.log_run(run)
    return run


def run_computation(
    store: BitemporalStore,
    model_id: str,
    parameters: dict[str, Any],
    compute: Callable[[], Any],
    summarise: Callable[[Any], dict[str, Any]],
) -> tuple[Any, ExperimentRun]:
    """Generic compute-then-log chokepoint.

    Used by engines whose result shape is not a ``ValuationResult`` — the
    event study, for one. ``summarise`` turns the result into the JSON-safe
    record written to the log, and is called only on success.

    A run that raises is deliberately not logged: the log records
    computations that produced a result, and inflating it with exceptions
    would corrupt the multiple-testing count it exists to support.
    """
    result = compute()
    run = _new_run(model_id, parameters, summarise(result), RunKind.RESEARCH)
    store.log_run(run)
    return result, run


def run_valuation(
    store: BitemporalStore,
    model_id: str,
    parameters: dict[str, Any],
    compute: Callable[[], ValuationResult],
) -> tuple[ValuationResult, ExperimentRun]:
    """Compute, then log, always — never one without the other.

    A run that raises is deliberately *not* logged: the log records
    computations that produced a result, and inflating it with exceptions
    would corrupt the multiple-testing count it exists to support.
    """
    result = compute()
    run = _new_run(
        model_id,
        parameters,
        {
            "regime": result.regime,
            "fair_value": result.fair_value.value,
            "fair_value_lower": result.fair_value.uncertainty.lower,
            "fair_value_upper": result.fair_value.uncertainty.upper,
            "observed_price": result.observed_price,
            "divergence": result.divergence.value,
            "divergence_lower": result.divergence.uncertainty.lower,
            "divergence_upper": result.divergence.uncertainty.upper,
            "n_observations": result.fair_value.n_observations,
            "drivers": {a.driver: a.contribution_pct for a in result.attributions},
        },
        RunKind.RESEARCH,
    )
    store.log_run(run)
    return result, run
