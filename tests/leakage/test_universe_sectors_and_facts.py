"""Leakage coverage for the axes added with the production data layer.

Four channels the earlier suites did not reach:

* **Sector reclassification.** Sectors are revised. A study that groups by
  *today's* sector silently regroups history — and unlike a delisting, the
  regrouping leaves the universe the right size, so nothing looks wrong.
* **Benchmark bars.** Every abnormal return is measured against these, so a
  benchmark that leaks contaminates every result at once rather than one.
* **Source revisions.** A second vendor ingested later must not change what a
  query positioned before that ingestion would have returned.
* **Government facts.** A revised statistic must not reach a study positioned
  before the revision was published.
"""

from datetime import date, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from core.domain import Bar, ExtractedFact, UniverseMembership
from core.store import BitemporalStore
from core.types import Currency, EntityRef

COMI = EntityRef(ticker="COMI", venue="EGX")
BENCHMARK = EntityRef(ticker="EGX30", venue="EGX")


def membership(
    entity: EntityRef,
    knowledge: date,
    sector: str | None,
    listed_from: date = date(2000, 1, 1),
    delisted_at: date | None = None,
    suspended_at: date | None = None,
) -> UniverseMembership:
    return UniverseMembership(
        entity=entity,
        listed_from=listed_from,
        knowledge_date=knowledge,
        delisted_at=delisted_at,
        delisting_reason="regulatory_delisting" if delisted_at else None,
        delisting_return=-1.0 if delisted_at else None,
        sector=sector,
        suspended_at=suspended_at,
        suspension_reason="pending disclosure" if suspended_at else None,
    )


def bar(entity: EntityRef, day: date, close: float, knowledge: date | None = None) -> Bar:
    return Bar(
        entity=entity,
        effective_date=day,
        knowledge_date=knowledge or day,
        open=close, high=close, low=close, close=close,
        volume=1_000, currency=Currency.EGP,
        halt_flag=False, limit_hit=False, source="TEST",
    )


def fact(value: float, effective: date, knowledge: datetime, label: str = "CPI") -> ExtractedFact:
    return ExtractedFact(
        source="CAPMAS",
        document_url="file://bulletin.pdf",
        document_sha256="a" * 64,
        page=4,
        label=label,
        value=value,
        unit="index",
        entity=None,
        effective_date=effective,
        knowledge_date=knowledge,
        retrieval_date=datetime(2026, 8, 26, 12, 0),
        extraction_method="table",
        confidence=1.0,
    )


# ---- sector history ----------------------------------------------------


def test_a_sector_reclassification_is_invisible_before_it_was_known() -> None:
    """The channel that makes sectors different from prices: a
    reclassification is retroactive in every vendor's current file, so a study
    grouping by today's sector puts a company in a sector it was not in."""
    store = BitemporalStore()
    store.seed_universe([membership(COMI, date(2010, 1, 1), "Industrial Goods")])
    store.seed_universe([membership(COMI, date(2022, 6, 1), "Banks")])

    before = store.universe_asof("EGX", asof=date(2022, 5, 31))[0]
    after = store.universe_asof("EGX", asof=date(2022, 6, 1))[0]

    assert before.sector == "Industrial Goods"
    assert after.sector == "Banks"


def test_a_sector_reclassification_does_not_change_the_universe_size() -> None:
    """Why this channel needs its own test: the count is identical either
    way, so a leak here does not show up as a missing or extra name."""
    store = BitemporalStore()
    store.seed_universe([membership(COMI, date(2010, 1, 1), "Industrial Goods")])
    store.seed_universe([membership(COMI, date(2022, 6, 1), "Banks")])

    assert len(store.universe_asof("EGX", asof=date(2021, 1, 1))) == 1
    assert len(store.universe_asof("EGX", asof=date(2023, 1, 1))) == 1


def test_an_amendment_that_omits_the_sector_loses_it_by_design() -> None:
    """ADR 0011's full-state-snapshot rule, extended to the new fields. An
    amendment restates everything; a field left None is None, not inherited.
    Recorded as a test because the alternative -- silent inheritance -- would
    make it impossible to ever clear a sector."""
    store = BitemporalStore()
    store.seed_universe([membership(COMI, date(2010, 1, 1), "Banks")])
    store.seed_universe([membership(COMI, date(2020, 1, 1), None)])

    assert store.universe_asof("EGX", asof=date(2021, 1, 1))[0].sector is None


# ---- suspension --------------------------------------------------------


def test_a_suspended_security_stays_in_the_universe() -> None:
    """Suspension is not delisting. A suspended security is still listed and
    still has price history either side of the gap; dropping it would remove
    it from a universe it belonged to."""
    store = BitemporalStore()
    store.seed_universe(
        [membership(COMI, date(2024, 3, 1), "Banks", suspended_at=date(2024, 3, 1))]
    )

    universe = store.universe_asof("EGX", asof=date(2024, 6, 1))

    assert [m.entity.ticker for m in universe] == ["COMI"]
    assert universe[0].suspended_at == date(2024, 3, 1)
    assert universe[0].delisted_at is None


def test_a_suspension_is_invisible_before_it_was_announced() -> None:
    store = BitemporalStore()
    store.seed_universe([membership(COMI, date(2010, 1, 1), "Banks")])
    store.seed_universe(
        [membership(COMI, date(2024, 3, 6), "Banks", suspended_at=date(2024, 3, 6))]
    )

    assert store.universe_asof("EGX", asof=date(2024, 3, 5))[0].suspended_at is None
    assert store.universe_asof("EGX", asof=date(2024, 3, 6))[0].suspended_at == date(2024, 3, 6)


# ---- benchmark ---------------------------------------------------------


@given(offset=st.integers(min_value=-400, max_value=400))
@settings(max_examples=120)
def test_benchmark_bars_obey_asof_like_any_other_series(offset: int) -> None:
    """The benchmark is the one series every abnormal return is measured
    against, so a leak here contaminates every result at once."""
    known = date(2026, 3, 2)
    store = BitemporalStore()
    store.seed_bars([bar(BENCHMARK, date(2026, 3, 2), 55_000.0, knowledge=known)])

    asof = known + timedelta(days=offset)
    visible = store.bars_asof(BENCHMARK, asof=asof)

    assert (len(visible) == 1) == (known <= asof)
    assert all(b.knowledge_date <= asof for b in visible)


def test_a_benchmark_backfill_does_not_move_an_earlier_answer() -> None:
    """Ingesting more index history later must not change what a query
    positioned before that ingestion returned."""
    store = BitemporalStore()
    store.seed_bars([bar(BENCHMARK, date(2026, 3, 2), 55_000.0)])
    baseline = store.bars_asof(BENCHMARK, asof=date(2026, 3, 31))

    store.seed_bars(
        [bar(BENCHMARK, date(2020, 1, 6), 11_000.0, knowledge=date(2026, 8, 26))]
    )

    assert store.bars_asof(BENCHMARK, asof=date(2026, 3, 31)) == baseline
    assert len(store.bars_asof(BENCHMARK, asof=date(2026, 8, 26))) == 2


# ---- source revisions --------------------------------------------------


def test_a_second_source_ingested_later_cannot_move_an_earlier_query() -> None:
    """A store holding two vendors must still answer as of a past date the way
    it would have then -- otherwise its history depends on when somebody
    happened to run an adapter."""
    store = BitemporalStore()
    store.seed_bars(
        [
            Bar(
                entity=COMI, effective_date=date(2026, 3, 2), knowledge_date=date(2026, 3, 2),
                open=100.0, high=100.0, low=100.0, close=100.0, volume=1,
                currency=Currency.EGP, halt_flag=False, limit_hit=False, source="EODHD",
            )
        ]
    )
    baseline = store.bars_asof(COMI, asof=date(2026, 3, 31), source="EODHD")

    store.seed_bars(
        [
            Bar(
                entity=COMI, effective_date=date(2026, 3, 2), knowledge_date=date(2026, 8, 26),
                open=101.0, high=101.0, low=101.0, close=101.0, volume=1,
                currency=Currency.EGP, halt_flag=False, limit_hit=False, source="YAHOO",
            )
        ]
    )

    assert store.bars_asof(COMI, asof=date(2026, 3, 31), source="EODHD") == baseline
    assert store.bars_asof(COMI, asof=date(2026, 3, 31), source="YAHOO") == []
    assert len(store.bars_asof(COMI, asof=date(2026, 8, 26), source="YAHOO")) == 1


def test_two_sources_disagreeing_never_silently_merge() -> None:
    """The guard from ADR 0032, restated here as a leakage concern: an
    unqualified query over a two-source store would hand back two bars per
    session, and every return computed downstream would be wrong."""
    import pytest

    store = BitemporalStore()
    for source, close in (("EODHD", 100.0), ("YAHOO", 101.0)):
        store.seed_bars(
            [
                Bar(
                    entity=COMI, effective_date=date(2026, 3, 2),
                    knowledge_date=date(2026, 3, 2),
                    open=close, high=close, low=close, close=close, volume=1,
                    currency=Currency.EGP, halt_flag=False, limit_hit=False, source=source,
                )
            ]
        )

    with pytest.raises(ValueError, match="pass source="):
        store.bars_asof(COMI, asof=date(2026, 3, 31))


# ---- government facts --------------------------------------------------


def test_a_fact_is_invisible_before_its_document_was_issued() -> None:
    store = BitemporalStore()
    store.seed_facts([fact(310.3, date(2026, 1, 1), datetime(2026, 2, 12, 13, 30))])

    assert store.facts_asof(asof=datetime(2026, 2, 12, 13, 29)) == []
    assert len(store.facts_asof(asof=datetime(2026, 2, 12, 13, 30))) == 1


def test_a_revised_statistic_is_a_new_fact_not_an_overwrite() -> None:
    """CAPMAS revises CPI. A study positioned before the revision must see the
    original print -- the same rule financials follow (ADR 0018)."""
    store = BitemporalStore()
    store.seed_facts(
        [
            fact(310.3, date(2026, 1, 1), datetime(2026, 2, 12, 13, 30)),
            fact(310.1, date(2026, 1, 1), datetime(2026, 3, 12, 13, 30)),
        ]
    )

    before = store.facts_asof(asof=datetime(2026, 3, 1))
    after = store.facts_asof(asof=datetime(2026, 4, 1))

    assert [f.value for f in before] == [310.3]
    assert [f.value for f in after] == [310.3, 310.1], (
        "both vintages are returned; which to use is the study's decision"
    )


@given(offset_days=st.integers(min_value=-800, max_value=800))
@settings(max_examples=150)
def test_no_fact_visible_at_asof_has_a_later_knowledge_date(offset_days: int) -> None:
    known = datetime(2026, 2, 12, 13, 30)
    store = BitemporalStore()
    store.seed_facts([fact(310.3, date(2026, 1, 1), known)])

    asof = known + timedelta(days=offset_days)

    for visible in store.facts_asof(asof=asof):
        assert visible.knowledge_date <= asof


def test_a_fact_never_loses_the_page_it_came_from() -> None:
    """The traceability requirement, asserted at the store boundary: a value
    that survives a round trip without its page cannot be cited."""
    store = BitemporalStore()
    store.seed_facts([fact(310.3, date(2026, 1, 1), datetime(2026, 2, 12, 13, 30))])

    retrieved = store.facts_asof(asof=datetime(2026, 12, 31))[0]

    assert retrieved.page == 4
    assert retrieved.document_sha256 == "a" * 64
    assert "p.4" in retrieved.citation()
    assert "sha256:" in retrieved.citation()


def test_retrieval_date_is_not_confused_with_knowledge_date() -> None:
    """Three distinct dates. The gap between publication and retrieval is our
    own coverage lag, and it is the only thing that reveals a backfill."""
    store = BitemporalStore()
    store.seed_facts([fact(310.3, date(2026, 1, 1), datetime(2026, 2, 12, 13, 30))])

    retrieved = store.facts_asof(asof=datetime(2026, 12, 31))[0]

    assert retrieved.effective_date == date(2026, 1, 1)
    assert retrieved.knowledge_date == datetime(2026, 2, 12, 13, 30)
    assert retrieved.retrieval_date == datetime(2026, 8, 26, 12, 0)
    assert retrieved.retrieval_date > retrieved.knowledge_date
