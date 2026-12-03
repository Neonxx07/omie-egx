"""Gold's fixture loading.

The generic CSV loaders moved to ``core.fixtures`` when the Phase 5 page
needed to load COMI's prices as well — they were never gold-specific, only
gold-first. They are re-exported here so existing callers keep working.

What remains genuinely gold-specific is which fixtures the gold model needs.
"""

from core.fixtures import FIXTURES_DIR, load_bars, load_macro_observations
from core.store import BitemporalStore

__all__ = ["FIXTURES_DIR", "load_bars", "load_macro_observations", "load_gold_fixtures"]


def load_gold_fixtures(store: BitemporalStore) -> dict[str, int]:
    """Everything the gold macro-state model reads, in one call."""
    return {
        "bars": load_bars(store, tickers={"GOLD"}),
        "macro_observations": load_macro_observations(store),
    }
