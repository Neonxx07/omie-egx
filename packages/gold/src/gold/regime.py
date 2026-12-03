"""Macro regime classification for gold (docs/BRIEF.md §2 Phase 3).

The brief names real yields as "dominant in most regimes", so the regime
label is derived from the real-yield *level* and *direction* rather than
from a fitted latent-state model. That is a deliberate choice: with the
amount of history available here, an HMM or clustering approach would be
fitting noise and would produce a regime label nobody could explain. A
rule stated in two lines is auditable; a latent state is not.

Classification is strictly point-in-time — it reads only observations the
store makes visible as of the query instant, and never looks forward.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from core.store import BitemporalStore

REAL_YIELD_SERIES = "DFII10"

# Trailing lookback used to measure direction, in observations (~3 months of
# business days). Long enough not to be whipsawed by a week of noise, short
# enough to turn within a single fixture window.
_DIRECTION_LOOKBACK = 60

# A move of at least this many percentage points over the lookback counts as
# a genuine hiking/easing impulse rather than drift.
_RISING_THRESHOLD_PP = 0.50


class MacroRegime(Enum):
    """Deliberately coarse. Three labels the fixture can actually populate
    and a reader can actually interpret, not a taxonomy with empty cells."""

    NEGATIVE_REAL_YIELDS = "negative_real_yields"
    RISING_REAL_YIELDS = "rising_real_yields"
    POSITIVE_STABLE_REAL_YIELDS = "positive_stable_real_yields"


@dataclass(frozen=True)
class RegimeAssessment:
    regime: MacroRegime
    real_yield_level: float
    real_yield_change: float
    observation_date: date
    n_observations_considered: int


def latest_visible_by_effective_date(
    store: BitemporalStore, series_id: str, asof: datetime
) -> list[tuple[date, float, datetime]]:
    """Collapse a series to one value per ``effective_date``: the latest
    vintage published on or before ``asof``.

    **This is the correct default for macro research, including
    backtesting** — not a live-only convenience with a different rule
    needed later.

    The reasoning: ``macro_observations_asof`` has already filtered to
    ``knowledge_date <= asof``, so every vintage still in hand was genuinely
    public at ``asof``. Among those, the latest is precisely what a
    researcher standing at ``asof`` would have had in front of them. A
    future revision cannot leak in, because the store's filter removed it
    before this function ever sees it.

    Taking the *first* vintage instead would be actively wrong here: it
    would hand back a number that had already been superseded by ``asof``,
    which is not what anyone knew at that moment.

    ``BitemporalStore.as_first_reported`` answers a genuinely different
    question — "what did the market see at the instant of the original
    announcement?" — which is what an announcement-reaction event study
    needs. That is a question about the initial print's surprise value, not
    about point-in-time correctness. Point-in-time correctness here is
    supplied by the ``knowledge_date`` filter, not by vintage choice. See
    ADR 0022.
    """
    observations = store.macro_observations_asof(series_id, asof=asof)
    latest: dict[date, tuple[date, float, datetime]] = {}
    for obs in observations:
        # macro_observations_asof orders by (effective_date, knowledge_date,
        # ingest_seq), so a later row for the same effective_date is always
        # the newer vintage.
        latest[obs.effective_date] = (obs.effective_date, obs.value, obs.knowledge_date)
    return [latest[d] for d in sorted(latest)]


def classify_regime(store: BitemporalStore, asof: datetime) -> RegimeAssessment:
    """Classify the macro regime in force as of ``asof``.

    Raises ``ValueError`` if no real-yield history is visible — the dominant
    driver being absent is not something to paper over with a default label.
    """
    series = latest_visible_by_effective_date(store, REAL_YIELD_SERIES, asof)
    if not series:
        raise ValueError(
            f"no {REAL_YIELD_SERIES} observations visible as of {asof:%Y-%m-%d}; "
            "cannot classify a macro regime without the dominant driver"
        )

    observation_date, level, _ = series[-1]
    lookback_index = max(0, len(series) - 1 - _DIRECTION_LOOKBACK)
    change = level - series[lookback_index][1]

    if level < 0.0:
        regime = MacroRegime.NEGATIVE_REAL_YIELDS
    elif change >= _RISING_THRESHOLD_PP:
        regime = MacroRegime.RISING_REAL_YIELDS
    else:
        regime = MacroRegime.POSITIVE_STABLE_REAL_YIELDS

    return RegimeAssessment(
        regime=regime,
        real_yield_level=level,
        real_yield_change=change,
        observation_date=observation_date,
        n_observations_considered=len(series),
    )


def classify_regime_at(series: list[tuple[date, float, datetime]], upto: date) -> MacroRegime | None:
    """Regime label for a historical date, using only the slice of an
    already-fetched (and already asof-filtered) series up to that date.

    Used to partition the estimation sample by regime. Takes a pre-fetched
    series rather than hitting the store per row, so that one asof filter
    applies uniformly across the whole sample.
    """
    upto_series = [s for s in series if s[0] <= upto]
    if not upto_series:
        return None

    level = upto_series[-1][1]
    lookback_index = max(0, len(upto_series) - 1 - _DIRECTION_LOOKBACK)
    change = level - upto_series[lookback_index][1]

    if level < 0.0:
        return MacroRegime.NEGATIVE_REAL_YIELDS
    if change >= _RISING_THRESHOLD_PP:
        return MacroRegime.RISING_REAL_YIELDS
    return MacroRegime.POSITIVE_STABLE_REAL_YIELDS
