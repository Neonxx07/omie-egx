"""Synthetic dataset with planted future information the store must not
surface (docs/BRIEF.md §2), covering all six tables at once — a narrative
complement to the abstract property tests in this directory.

Scenario: querying the store as of 2025-06-01 must behave exactly as if
none of 2025-06-02 onward had happened yet, even though all of it is
already sitting in the tables.
"""

from datetime import date, datetime

from core.domain import (
    Bar,
    CorporateAction,
    CorporateActionType,
    FinancialStatement,
    UniverseMembership,
)
from core.store import BitemporalStore
from core.types import Currency, EntityRef

ASOF = date(2025, 6, 1)
ASOF_TS = datetime(2025, 6, 1, 0, 0)
COMI = EntityRef(ticker="COMI", venue="EGX")
DOOMED = EntityRef(ticker="DOOMED", venue="EGX")


def build_planted_store() -> BitemporalStore:
    store = BitemporalStore()

    store.seed_bars(
        [
            # Known: yesterday's close.
            Bar(
                entity=COMI,
                effective_date=date(2025, 5, 30),
                knowledge_date=date(2025, 5, 30),
                open=45.0,
                high=45.6,
                low=44.7,
                close=45.4,
                volume=200_000,
                currency=Currency.EGP,
                halt_flag=False,
                limit_hit=False,
                source="TEST",
            ),
            # Planted: a bar from three weeks in the future.
            Bar(
                entity=COMI,
                effective_date=date(2025, 6, 20),
                knowledge_date=date(2025, 6, 20),
                open=52.0,
                high=53.0,
                low=51.5,
                close=52.8,
                volume=500_000,
                currency=Currency.EGP,
                halt_flag=False,
                limit_hit=False,
                source="TEST",
            ),
        ]
    )

    store.seed_universe(
        [
            UniverseMembership(
                entity=COMI,
                listed_from=date(2000, 1, 1),
                knowledge_date=date(2000, 1, 1),
                delisted_at=None,
                delisting_reason=None,
                delisting_return=None,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            ),
            UniverseMembership(
                entity=DOOMED,
                listed_from=date(2005, 1, 1),
                knowledge_date=date(2005, 1, 1),
                delisted_at=None,
                delisting_reason=None,
                delisting_return=None,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            ),
            # Planted: DOOMED's delisting hasn't been announced yet as of ASOF
            # — a full-state snapshot amendment row (ADR 0011), not a patch.
            UniverseMembership(
                entity=DOOMED,
                listed_from=date(2005, 1, 1),
                knowledge_date=date(2025, 9, 1),
                delisted_at=date(2025, 9, 1),
                delisting_reason="regulatory_delisting",
                delisting_return=-1.0,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            ),
        ]
    )

    store.seed_corporate_actions(
        [
            # Planted: a capital increase announced (and thus knowledge_date
            # set) after ASOF.
            CorporateAction(
                entity=COMI,
                action_type=CorporateActionType.CAPITAL_INCREASE,
                effective_date=date(2025, 8, 1),
                knowledge_date=datetime(2025, 7, 15, 10, 0),
                source="MCDR",
                ratio_or_amount=0.2,
            )
        ]
    )

    store.seed_financials(
        [
            FinancialStatement(
                entity=COMI,
                fiscal_period="2025-Q1",
                effective_date=date(2025, 3, 31),
                knowledge_date=datetime(2025, 4, 20, 9, 0),
                currency=Currency.EGP,
                line_items={"net_income": 2_000_000.0},
            ),
            # Planted: a restatement filed after ASOF.
            FinancialStatement(
                entity=COMI,
                fiscal_period="2025-Q1",
                effective_date=date(2025, 3, 31),
                knowledge_date=datetime(2025, 8, 1, 9, 0),
                currency=Currency.EGP,
                line_items={"net_income": 1_700_000.0},
            ),
        ]
    )

    return store


def test_planted_future_bar_does_not_surface() -> None:
    store = build_planted_store()
    bars = store.bars_asof(COMI, asof=ASOF)
    assert [b.effective_date for b in bars] == [date(2025, 5, 30)]


def test_planted_future_delisting_does_not_surface() -> None:
    store = build_planted_store()
    universe = {m.entity.ticker for m in store.universe_asof("EGX", asof=ASOF)}
    assert "DOOMED" in universe  # still listed, as far as ASOF knows
    assert "COMI" in universe


def test_planted_future_corporate_action_does_not_surface() -> None:
    store = build_planted_store()
    actions = store.corporate_actions_asof(COMI, asof=ASOF_TS)
    assert actions == []


def test_planted_future_restatement_does_not_surface() -> None:
    store = build_planted_store()
    versions = store.all_versions(COMI, "2025-Q1", asof=ASOF_TS)
    assert [v.line_items["net_income"] for v in versions] == [2_000_000.0]
    first = store.as_first_reported(COMI, "2025-Q1", asof=ASOF_TS)
    assert first is not None
    assert first.line_items["net_income"] == 2_000_000.0


def test_advancing_asof_past_every_plant_reveals_all_of_it() -> None:
    store = build_planted_store()
    far_future = date(2026, 1, 1)
    far_future_ts = datetime(2026, 1, 1, 0, 0)

    assert len(store.bars_asof(COMI, asof=far_future)) == 2
    assert "DOOMED" not in {m.entity.ticker for m in store.universe_asof("EGX", asof=far_future)}
    assert len(store.corporate_actions_asof(COMI, asof=far_future_ts)) == 1
    assert len(store.all_versions(COMI, "2025-Q1", asof=far_future_ts)) == 2
