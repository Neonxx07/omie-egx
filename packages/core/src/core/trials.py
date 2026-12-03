"""Reading the experiment log to count trials.

``docs/BRIEF.md`` §1 required the experiment log from Phase 1 and warned
that retrofitting it later "means early experiments go uncounted, which
defeats its entire purpose (multiple-testing correction)". The log has been
written since then and, until now, never read. This is the reader.

**The governing rule: a trial count is derived, never supplied.**

Every public entry point here takes a store and a model identity and counts
what is in the log. None of them accepts a trial count as an argument, and
none of them should ever be given one. A researcher who can type the number
of trials into a correction will — not dishonestly, but optimistically —
type a small one. The correction is only worth having if the number is not
theirs to choose.

Two counts are exposed because they answer different questions:

- ``trials_for(model_id)`` — how many times *this* specification family has
  been run. This is the statistically relevant count for selection bias
  within a strategy search: 200 momentum variants means 200 chances for one
  to look good.
- ``research_trials()`` — every hypothesis test in the log, whatever the
  model. Reported alongside, because renaming a model to reset its own count
  is the obvious way to game the first number, and a reviewer seeing both
  can spot it.
"""

from dataclasses import dataclass
from datetime import datetime

from core.domain import ExperimentRun, RunKind
from core.store import BitemporalStore


@dataclass(frozen=True)
class TrialCount:
    """What the log says about how much searching produced a result.

    Attached to any output that carries a significance claim, beside
    ``n_observations``: sample size and search size are different questions,
    and a result is only interpretable with both.
    """

    model_id: str
    trials_for_model: int
    research_trials_total: int
    ingestion_runs: int
    distinct_research_models: int
    first_run: datetime | None
    latest_run: datetime | None

    @property
    def effective_trials(self) -> int:
        """The count used by corrections.

        The per-model count, floored at 1: a result being assessed is itself
        at least one trial, even the first time it is computed. Zero would
        make several corrections degenerate and would imply the result
        appeared without anyone looking for it.
        """
        return max(self.trials_for_model, 1)

    def summary(self) -> dict[str, object]:
        """JSON-safe, for embedding in ``Evidence.assumptions`` and the log."""
        return {
            "model_id": self.model_id,
            "trials_for_model": self.trials_for_model,
            "effective_trials": self.effective_trials,
            "research_trials_total": self.research_trials_total,
            "distinct_research_models": self.distinct_research_models,
            "ingestion_runs_excluded": self.ingestion_runs,
            "source": "derived from the immutable experiment log; not caller-supplied",
        }


class TrialLedger:
    """A read-only view over the experiment log.

    Deliberately offers no way to write, amend or filter out runs. The only
    inputs are the store and a model identity.
    """

    def __init__(self, store: BitemporalStore) -> None:
        self._runs: list[ExperimentRun] = store.experiment_runs()

    @property
    def research_runs(self) -> list[ExperimentRun]:
        return [run for run in self._runs if run.kind is RunKind.RESEARCH]

    @property
    def ingestion_runs(self) -> list[ExperimentRun]:
        return [run for run in self._runs if run.kind is RunKind.INGESTION]

    def trials_for(self, model_id: str) -> int:
        return sum(1 for run in self.research_runs if run.model_id == model_id)

    def research_trials(self) -> int:
        return len(self.research_runs)

    def count(self, model_id: str) -> TrialCount:
        """The full picture for ``model_id``."""
        research = self.research_runs
        matching = [run for run in research if run.model_id == model_id]
        timestamps = sorted(run.timestamp for run in research)

        return TrialCount(
            model_id=model_id,
            trials_for_model=len(matching),
            research_trials_total=len(research),
            ingestion_runs=len(self.ingestion_runs),
            distinct_research_models=len({run.model_id for run in research}),
            first_run=timestamps[0] if timestamps else None,
            latest_run=timestamps[-1] if timestamps else None,
        )


def trial_count(store: BitemporalStore, model_id: str) -> TrialCount:
    """Convenience: the trial count for ``model_id``, read from ``store``.

    This is the *only* supported way for an engine to learn how many trials
    stand behind its result. There is no variant that accepts a number.
    """
    return TrialLedger(store).count(model_id)
