"""The gold research view: everything the Phase 3c page displays, computed
entirely in ``packages/``.

docs/BRIEF.md §6 requires the Streamlit app to be "a thin rendering layer
that only calls those packages. No business logic in UI files." Taken
seriously, that means the UI should not decide what the risks are, whether
the evidence is inconclusive, or which numbers belong on the page — only
how to lay out what it is handed. So this module hands it a finished view
and the UI does nothing but render fields.

The practical test of whether that boundary holds: replacing Streamlit with
a FastAPI + React frontend should require no research code to move. Nothing
here imports or knows about Streamlit.
"""

from dataclasses import dataclass
from datetime import date, datetime

from core.interpretation import DivergenceReading, read_divergence
from core.research import ProvenanceItem
from core.store import BitemporalStore
from core.types import Evidence
from core.valuation import DriverAttribution, EstimationSample
from gold.fixtures import load_gold_fixtures
from gold.model import GOLD
from gold.valuation import value_gold


@dataclass(frozen=True)
class GoldResearchView:
    """A complete, render-ready research page for gold."""

    asof: date
    data_asof_note: str
    observed_price: float
    numeraire: str

    fair_value: Evidence
    divergence: Evidence
    reading: DivergenceReading

    regime: str
    regime_plain: str
    n_observations: int
    sample: EstimationSample
    attributions: list[DriverAttribution]

    risks: list[str]
    invalidations: list[str]
    provenance: list[ProvenanceItem]
    run_id: str


# Regime enum values are precise but not self-explanatory to a
# non-technical reader; the page shows both.
_REGIME_PLAIN_LANGUAGE = {
    "negative_real_yields": (
        "Real yields are below zero — holding a non-yielding asset costs little, "
        "which has historically been supportive for gold."
    ),
    "rising_real_yields": (
        "Real yields are rising sharply — the opportunity cost of holding gold is "
        "increasing, which has historically been a headwind."
    ),
    "positive_stable_real_yields": (
        "Real yields are positive and broadly flat — no strong directional pressure "
        "from the dominant driver."
    ),
}

_DRIVER_PLAIN_LANGUAGE = {
    "real_yield": "Inflation-adjusted interest rate on 10-year US government debt",
    "usd_index": "Broad trade-weighted value of the US dollar",
    "cpi": "US consumer price index (inflation level)",
    "central_bank_purchases": "Net gold buying by central banks",
}


def latest_data_asof(store: BitemporalStore) -> datetime:
    """The most recent date for which gold price data exists.

    Lives here rather than in the UI so the page needs no date arithmetic of
    its own — the UI should not be deciding what "current" means.
    """
    bars = store.bars_asof(GOLD, asof=date.max)
    if not bars:
        raise ValueError("no gold price history is loaded")
    return datetime.combine(bars[-1].effective_date, datetime.min.time())


def _build_risks(view_regime: str, sample: EstimationSample, fair_value: Evidence) -> list[str]:
    """Risks stated from the model's own recorded limitations.

    Deterministic, not generated. docs/BRIEF.md §7 envisages an adversarial
    analyst populating this from an LLM reading the Evidence bundle; that is
    explicitly a later phase, and until it exists these come from what the
    model already knows about itself rather than from nothing.
    """
    assumptions = fair_value.assumptions
    risks = [
        "This is research, not advice. It is an estimate of what a macro relationship implies — "
        "not a forecast, and not a suggestion to take any action.",
        f"The estimate rests on only {sample.n_observations} observations. They are the days "
        f"between {sample.start:%d %b %Y} and {sample.end:%d %b %Y} that matched the current "
        "regime — not every day in that span, and not necessarily consecutive ones. A short, "
        "gappy history can be misleading.",
        str(assumptions.get("interval_caveat", "")),
        str(assumptions.get("known_limitation_unit_root", "")),
        str(assumptions.get("coefficient_interpretation", "")),
    ]
    omitted = assumptions.get("omitted_drivers")
    if isinstance(omitted, dict) and omitted:
        for driver, reason in omitted.items():
            risks.append(f"The {driver.replace('_', ' ')} input was left out of this estimate: {reason}")
    risks.append(
        "The regime label comes from a fixed rule on real yields, not a fitted model. If that rule "
        "misclassifies the current environment, the comparison history is the wrong history."
    )
    return [r for r in risks if r]


def _build_invalidations(regime: str, attributions: list[DriverAttribution]) -> list[str]:
    """Concrete, observable things that would overturn the reading —
    docs/BRIEF.md §5 requires the page to state what would prove it wrong."""
    invalidations = [
        "The macro regime changes. This estimate compares today only against history in the same "
        f"regime ({regime.replace('_', ' ')}); if the regime turns, the comparison set changes and "
        "so does the answer.",
        "The gap closes without any driver moving. That would suggest the divergence was noise or "
        "a missing variable rather than mispricing.",
        "The gap persists while the drivers move against it — evidence the relationship this model "
        "assumes has broken down.",
    ]
    if attributions:
        largest = max(attributions, key=lambda a: abs(a.contribution_log))
        invalidations.append(
            f"The estimate leans most on {largest.driver.replace('_', ' ')}. A revision to that "
            "series, or a break in its historical relationship with gold, would move the answer most."
        )
    invalidations.append(
        "A statistical test finds no cointegration between gold and these drivers — which the "
        "current levels regression does not test for, and which is deferred to v0.2."
    )
    return invalidations


def _build_provenance(
    fair_value: Evidence, attributions: list[DriverAttribution], run_id: str
) -> list[ProvenanceItem]:
    items = [
        ProvenanceItem(
            "Gold price",
            "Committed synthetic fixture (fixtures/eod_prices.csv). Not real market data — see "
            "fixtures/README.md.",
        )
    ]
    for attribution in attributions:
        items.append(
            ProvenanceItem(
                attribution.driver.replace("_", " ").title(),
                f"Value {attribution.value:,.4g} {attribution.unit}, for period "
                f"{attribution.observation_date:%d %b %Y}, published "
                f"{attribution.knowledge_date:%d %b %Y} "
                f"({attribution.staleness_days} days old at valuation).",
            )
        )
    items.append(
        ProvenanceItem(
            "Method",
            f"{fair_value.model_id}, {fair_value.assumptions.get('standard_errors', 'n/a')}, "
            f"{int(float(str(fair_value.assumptions.get('confidence_level', 0.95))) * 100)}% interval.",
        )
    )
    items.append(ProvenanceItem("Run id", f"{run_id} (logged to the immutable experiment log)"))
    return items


def build_research_view(store: BitemporalStore | None = None, asof: datetime | None = None) -> GoldResearchView:
    """Compute the full gold research page.

    With no arguments, loads the committed fixtures and values gold at the
    most recent date they cover — which is what the UI does. Passing a store
    or an ``asof`` is for tests and for a future live-data caller.
    """
    resolved_store = store
    if resolved_store is None:
        resolved_store = BitemporalStore()
        load_gold_fixtures(resolved_store)

    resolved_asof = asof or latest_data_asof(resolved_store)
    result, run = value_gold(resolved_store, resolved_asof)

    n_observations = result.fair_value.n_observations
    assert n_observations is not None  # Evidence requires it; the model always sets it.

    return GoldResearchView(
        asof=result.fair_value.asof,
        data_asof_note=(
            "All figures are computed as of this date using only information that was public on or "
            "before it. Later revisions to any input are excluded by construction."
        ),
        observed_price=result.observed_price,
        numeraire=result.fair_value.numeraire.value if result.fair_value.numeraire else "",
        fair_value=result.fair_value,
        divergence=result.divergence,
        reading=read_divergence(result.divergence),
        regime=result.regime,
        regime_plain=_REGIME_PLAIN_LANGUAGE.get(result.regime, ""),
        n_observations=n_observations,
        sample=result.sample,
        attributions=result.attributions,
        risks=_build_risks(result.regime, result.sample, result.fair_value),
        invalidations=_build_invalidations(result.regime, result.attributions),
        provenance=_build_provenance(result.fair_value, result.attributions, run.run_id),
        run_id=run.run_id,
    )


def driver_plain_language(driver: str) -> str:
    """Human-readable gloss for a driver name, for the UI to display beside
    the machine name."""
    return _DRIVER_PLAIN_LANGUAGE.get(driver, "")
