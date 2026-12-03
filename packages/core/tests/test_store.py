from datetime import date, datetime

from core.domain import (
    Bar,
    CorporateAction,
    CorporateActionType,
    ExperimentRun,
    FinancialStatement,
    MacroObservation,
    UniverseMembership,
)
from core.store import BitemporalStore
from core.types import Currency, EntityRef

COMI = EntityRef(ticker="COMI", venue="EGX")


def make_store() -> BitemporalStore:
    return BitemporalStore()


def test_bars_asof_hides_facts_not_yet_known() -> None:
    store = make_store()
    store.seed_bars(
        [
            Bar(
                entity=COMI,
                effective_date=date(2025, 6, 1),
                knowledge_date=date(2025, 6, 1),
                open=45.0,
                high=45.5,
                low=44.8,
                close=45.2,
                volume=100_000,
                currency=Currency.EGP,
                halt_flag=False,
                limit_hit=False,
                source="TEST",
            ),
            Bar(
                entity=COMI,
                effective_date=date(2025, 6, 2),
                knowledge_date=date(2025, 6, 2),
                open=45.2,
                high=46.0,
                low=45.0,
                close=45.9,
                volume=120_000,
                currency=Currency.EGP,
                halt_flag=False,
                limit_hit=False,
                source="TEST",
            ),
        ]
    )

    as_of_day_one = store.bars_asof(COMI, asof=date(2025, 6, 1))
    as_of_day_two = store.bars_asof(COMI, asof=date(2025, 6, 2))

    assert [b.effective_date for b in as_of_day_one] == [date(2025, 6, 1)]
    assert [b.effective_date for b in as_of_day_two] == [date(2025, 6, 1), date(2025, 6, 2)]
    assert all(not b.halt_flag and not b.limit_hit for b in as_of_day_one)


def test_bars_asof_never_leaks_a_future_knowledge_date() -> None:
    store = make_store()
    store.seed_bars(
        [
            Bar(
                entity=COMI,
                effective_date=date(2025, 6, 1),
                knowledge_date=date(2025, 6, 1),
                open=45.0,
                high=45.5,
                low=44.8,
                close=45.2,
                volume=100_000,
                currency=Currency.EGP,
                halt_flag=True,
                limit_hit=False,
                source="TEST",
            ),
        ]
    )

    assert store.bars_asof(COMI, asof=date(2025, 5, 31)) == []


def test_universe_asof_reconstructs_membership_and_excludes_survivors_bias() -> None:
    store = make_store()
    delisted = EntityRef(ticker="OLDCO", venue="EGX")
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
                entity=delisted,
                listed_from=date(2000, 1, 1),
                knowledge_date=date(2000, 1, 1),
                delisted_at=None,
                delisting_reason=None,
                delisting_return=None,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
                # The delisting itself wasn't known until it happened.
            ),
        ]
    )
    # Amend OLDCO's membership: a new, full-state snapshot row recording the
    # delisting, known only from the delisting's own knowledge_date on.
    store.seed_universe(
        [
            UniverseMembership(
                entity=delisted,
                listed_from=date(2000, 1, 1),
                knowledge_date=date(2024, 1, 1),
                delisted_at=date(2024, 1, 1),
                delisting_reason="regulatory_delisting",
                delisting_return=-1.0,
                sector=None,
                suspended_at=None,
                suspension_reason=None,
            )
        ]
    )

    before = {m.entity.ticker for m in store.universe_asof("EGX", asof=date(2023, 6, 1))}
    after = {m.entity.ticker for m in store.universe_asof("EGX", asof=date(2024, 6, 1))}

    assert "OLDCO" in before
    assert "OLDCO" not in after
    assert "COMI" in before and "COMI" in after


def test_corporate_actions_asof_filters_on_knowledge_date() -> None:
    store = make_store()
    store.seed_corporate_actions(
        [
            CorporateAction(
                entity=COMI,
                action_type=CorporateActionType.REGULAR_DIVIDEND,
                effective_date=date(2025, 3, 1),
                knowledge_date=datetime(2025, 2, 15, 16, 30),
                source="MCDR",
                ratio_or_amount=0.5,
            )
        ]
    )

    assert store.corporate_actions_asof(COMI, asof=datetime(2025, 2, 15, 16, 0)) == []
    assert len(store.corporate_actions_asof(COMI, asof=datetime(2025, 2, 15, 16, 30))) == 1


def test_financials_restatement_is_a_new_row_not_an_overwrite() -> None:
    store = make_store()
    original = FinancialStatement(
        entity=COMI,
        fiscal_period="2024-Q4",
        effective_date=date(2024, 12, 31),
        knowledge_date=datetime(2025, 1, 20, 9, 0),
        currency=Currency.EGP,
        line_items={"net_income": 1_000_000.0},
    )
    restated = FinancialStatement(
        entity=COMI,
        fiscal_period="2024-Q4",
        effective_date=date(2024, 12, 31),
        knowledge_date=datetime(2025, 4, 1, 9, 0),
        currency=Currency.EGP,
        line_items={"net_income": 950_000.0},
    )
    store.seed_financials([original, restated])

    before_restatement = store.financials_asof(COMI, asof=datetime(2025, 2, 1, 0, 0))
    after_restatement = store.financials_asof(COMI, asof=datetime(2025, 5, 1, 0, 0))

    assert [s.line_items["net_income"] for s in before_restatement] == [1_000_000.0]
    assert [s.line_items["net_income"] for s in after_restatement] == [1_000_000.0, 950_000.0]


def test_macro_observations_asof_filters_on_knowledge_date() -> None:
    store = make_store()
    store.seed_macro_observations(
        [
            MacroObservation(
                series_id="DFII10",
                source="FRED",
                effective_date=date(2025, 1, 15),
                knowledge_date=datetime(2025, 1, 16, 13, 30),
                value=1.85,
                unit="percent",
            )
        ]
    )

    assert store.macro_observations_asof("DFII10", asof=datetime(2025, 1, 16, 13, 0)) == []
    assert len(store.macro_observations_asof("DFII10", asof=datetime(2025, 1, 16, 13, 30))) == 1


def test_macro_observations_revision_is_a_new_row_not_an_overwrite() -> None:
    """A FRED vintage revision: same series_id/effective_date, a later
    knowledge_date and a different value -- the same restatement pattern as
    FinancialStatement (docs/adr/0018)."""
    store = make_store()
    original = MacroObservation(
        series_id="CPIAUCSL",
        source="FRED",
        effective_date=date(2025, 1, 1),
        knowledge_date=datetime(2025, 2, 12, 13, 30),
        value=310.3,
        unit="index",
    )
    revised = MacroObservation(
        series_id="CPIAUCSL",
        source="FRED",
        effective_date=date(2025, 1, 1),
        knowledge_date=datetime(2025, 3, 12, 13, 30),
        value=310.1,
        unit="index",
    )
    store.seed_macro_observations([original, revised])

    before_revision = store.macro_observations_asof("CPIAUCSL", asof=datetime(2025, 3, 1, 0, 0))
    after_revision = store.macro_observations_asof("CPIAUCSL", asof=datetime(2025, 4, 1, 0, 0))

    assert [o.value for o in before_revision] == [310.3]
    assert [o.value for o in after_revision] == [310.3, 310.1]


def test_structural_breaks_are_seeded_from_docs_brief() -> None:
    store = make_store()

    breaks = store.structural_breaks_asof(asof=date(2025, 1, 1))

    descriptions = [b.description for b in breaks]
    assert any("uprising" in d for d in descriptions)
    assert any("EGP float" in d for d in descriptions)
    assert sum(1 for d in descriptions if d == "EGP devaluation") == 4
    uprising = next(b for b in breaks if "uprising" in b.description)
    assert uprising.starts == date(2011, 1, 27)
    assert uprising.ends == date(2011, 3, 23)


def test_experiment_log_is_append_only_and_nothing_reads_it_yet() -> None:
    store = make_store()
    run = ExperimentRun(
        run_id="run-0001",
        timestamp=datetime(2025, 6, 1, 12, 0, 0),
        model_id="market_model_v0",
        parameters={"estimation_window_days": 220},
        git_sha="deadbeef",
        result={"caar": 0.031},
    )

    store.log_run(run)
    logged = store.experiment_runs()

    assert len(logged) == 1
    assert logged[0].run_id == "run-0001"
    assert logged[0].result == {"caar": 0.031}


def test_store_exposes_no_raw_table_access() -> None:
    store = make_store()
    public_attrs = [name for name in vars(store) if not name.startswith("_")]
    assert public_attrs == []


def test_every_asof_method_returns_empty_not_an_exception_when_nothing_is_visible() -> None:
    store = make_store()
    far_past = date(1990, 1, 1)
    far_past_ts = datetime(1990, 1, 1)

    assert store.bars_asof(COMI, asof=far_past) == []
    assert store.universe_asof("EGX", asof=far_past) == []
    assert store.corporate_actions_asof(COMI, asof=far_past_ts) == []
    assert store.financials_asof(COMI, asof=far_past_ts) == []
    assert store.all_versions(COMI, "2024-Q4", asof=far_past_ts) == []
    assert store.as_first_reported(COMI, "2024-Q4", asof=far_past_ts) is None
    assert store.macro_observations_asof("DFII10", asof=far_past_ts) == []
    # structural_breaks_asof is the one exception: it's seeded at construction,
    # so "nothing visible" only happens before the earliest seeded break.
    assert store.structural_breaks_asof(asof=date(2000, 1, 1)) == []


def test_a_bar_may_not_claim_a_blank_source() -> None:
    """Found by review. `source` was required with no default so that every
    construction site had to say where its data came from -- but "" satisfied
    the requirement while saying nothing, and produced the error message
    "bars from 2 sources (, EODHD)"."""
    import pytest

    for blank in ("", "   "):
        with pytest.raises(ValueError, match="must name a vendor"):
            Bar(
                entity=COMI, effective_date=date(2025, 6, 1), knowledge_date=date(2025, 6, 1),
                open=1.0, high=1.0, low=1.0, close=1.0, volume=1,
                currency=Currency.EGP, halt_flag=False, limit_hit=False, source=blank,
            )


def test_experiment_run_timestamps_are_timezone_aware() -> None:
    """Found by review. utcnow() returns a naive datetime, which raises
    TypeError when compared with the aware timestamps the document
    components produce, and is deprecated from Python 3.12."""
    from datetime import timezone

    from core.domain import RunKind
    from core.runlog import _new_run

    run = _new_run("m", {}, {}, RunKind.INGESTION)

    assert run.timestamp.tzinfo is not None
    assert run.timestamp < datetime.now(timezone.utc).replace(year=2100)


def test_reopening_a_store_does_not_duplicate_structural_breaks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The seed runs on every open. It used to append each time, and a real
    store held six breaks twelve times over (2026-10-09)."""
    path = str(tmp_path / "store.duckdb")
    first = BitemporalStore(path)
    n = len(first.structural_breaks_asof(asof=date(2030, 1, 1)))
    del first
    for _ in range(3):
        again = BitemporalStore(path)
        assert len(again.structural_breaks_asof(asof=date(2030, 1, 1))) == n
        del again
