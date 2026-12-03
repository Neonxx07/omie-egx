"""The asset-class extensibility seam (docs/BRIEF.md §6b): a
``ValuationModel`` protocol with per-class implementations.

"Equity ≠ gold ≠ crypto. Never force a DCF onto an asset that has no cash
flows." Nothing here presumes cash flows, discount rates, or terminal
values — a model is just something that, given a store and an ``asof``,
produces a fair-value estimate, a divergence from observed price, and an
account of which inputs drove the answer.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from core.types import Evidence


@dataclass(frozen=True)
class DriverAttribution:
    """One input's contribution to a fair-value estimate — the "which input
    moves the answer, and by how much" the brief requires (§2 Phase 3).

    ``contribution_log`` is in the model's native (log-price) units;
    ``contribution_pct`` is the same quantity expressed as a percentage
    effect on fair value, which is what a human actually reads.

    The staleness fields are not decoration. A quarterly, manually-supplied
    series (WGC central-bank purchases) and a daily one (FRED real yields)
    can both appear here, and a reader must be able to tell that one of them
    was last genuinely updated months ago.
    """

    driver: str
    value: float
    unit: str
    coefficient: float
    contribution_log: float
    contribution_pct: float
    observation_date: date
    knowledge_date: datetime
    staleness_days: int


@dataclass(frozen=True)
class EstimationSample:
    """What the estimate was actually fitted on.

    Exists so a reader — and a test — can check the attribution against the
    reference point it claims to be measured from, rather than taking the
    decomposition on faith. ``mean_log_price`` and ``driver_means`` are the
    "average conditions" each ``DriverAttribution.contribution_log`` is
    relative to.

    Also the honest answer to "which history supports this number": a
    regime-restricted sample can be short and non-contiguous, and stating
    its span alongside its size makes that visible.
    """

    n_observations: int
    start: date
    end: date
    mean_log_price: float
    driver_means: dict[str, float]


@dataclass(frozen=True)
class ValuationResult:
    """What every ``ValuationModel`` returns: an Evidence bundle plus the
    driver attribution behind it.

    ``fair_value`` and ``divergence`` are both ``Evidence``, so both carry a
    required uncertainty interval and a required ``n_observations`` — a
    result built on 60 observations is structurally distinguishable from one
    built on 400, per docs/BRIEF.md §1.
    """

    fair_value: Evidence
    divergence: Evidence
    observed_price: float
    regime: str
    attributions: list[DriverAttribution]
    sample: EstimationSample

    def evidence_bundle(self) -> list[Evidence]:
        return [self.fair_value, self.divergence]


class ValuationModel(Protocol):
    """Implemented per asset class. Gold's implementation is a macro-state
    model; an equity implementation would be something else entirely, and
    neither is obliged to resemble the other."""

    model_id: str

    def value(self, store: object, asof: datetime) -> ValuationResult: ...
