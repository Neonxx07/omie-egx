"""Tests for the asset catalogue and the empty state (Phase 5).

The empty state is the substance of these tests, not an afterthought. COMI
has price fixtures and no research engine, so most of its page is
``Unavailable`` — and the requirement is that every one of those carries a
usable reason rather than a blank or a zero.
"""

from datetime import date

import pytest

from core.research import (
    AssetResearchView,
    PriceSummary,
    Unavailable,
    UnavailableReason,
    ValuationSection,
)
from core.interpretation import find_verdict_language
from research import build_asset_view, find_asset, list_assets

SECTION_FIELDS = (
    "price",
    "valuation",
    "fundamental_evidence",
    "event_evidence",
    "historical_event_reactions",
    "invalidations",
)


@pytest.fixture(scope="module")
def gold() -> AssetResearchView:
    return build_asset_view("GOLD")


@pytest.fixture(scope="module")
def comi() -> AssetResearchView:
    return build_asset_view("COMI")


# ---- the catalogue -----------------------------------------------------


def test_catalogue_lists_both_assets() -> None:
    symbols = [a.symbol for a in list_assets()]
    assert symbols == ["GOLD", "COMI"]


def test_catalogue_says_which_assets_have_an_engine() -> None:
    """The select list should not promise analysis that does not exist."""
    by_symbol = {a.symbol: a for a in list_assets()}

    assert by_symbol["GOLD"].has_research_engine is True
    assert by_symbol["COMI"].has_research_engine is False


def test_unknown_symbol_raises_rather_than_returning_an_empty_page() -> None:
    """"This asset does not exist" and "this asset has no engines" are
    different answers and must not be conflated."""
    with pytest.raises(KeyError, match="unknown asset"):
        build_asset_view("NOTREAL")

    assert find_asset("NOTREAL") is None


# ---- the shared page shape --------------------------------------------


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_every_asset_renders_the_same_page_structure(symbol: str) -> None:
    view = build_asset_view(symbol)

    for field in SECTION_FIELDS:
        assert hasattr(view, field), f"{symbol} view is missing section {field}"
    assert view.risks, "every asset must state its risks"
    assert view.provenance, "every asset must state where its numbers come from"


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_no_section_is_ever_blank_or_zero_without_a_reason(symbol: str) -> None:
    """The core empty-state guarantee: a section is either a value or an
    Unavailable carrying an explanation. There is no third state."""
    view = build_asset_view(symbol)

    for field in SECTION_FIELDS:
        section = getattr(view, field)
        assert section is not None, f"{symbol}.{field} is None instead of Unavailable"
        if isinstance(section, Unavailable):
            assert section.explanation.strip(), f"{symbol}.{field} is Unavailable with no explanation"
            assert isinstance(section.reason, UnavailableReason)


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_unavailable_sections_name_what_would_unblock_them(symbol: str) -> None:
    """Anything not-yet-built should say what it is waiting on. Only
    NOT_APPLICABLE is exempt -- nothing would unblock it, because it is an
    answer rather than a gap."""
    view = build_asset_view(symbol)

    for field in SECTION_FIELDS:
        section = getattr(view, field)
        if isinstance(section, Unavailable) and section.reason is not UnavailableReason.NOT_APPLICABLE:
            assert section.blocked_by, f"{symbol}.{field} does not say what would unblock it"


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_no_page_contains_recommendation_language(symbol: str) -> None:
    view = build_asset_view(symbol)
    text = " ".join(
        [
            view.display_name,
            view.data_source.label,
            view.data_source.detail,
            *view.risks,
            *[item.detail for item in view.provenance],
            *[
                getattr(view, field).explanation
                for field in SECTION_FIELDS
                if isinstance(getattr(view, field), Unavailable)
            ],
        ]
    )

    assert not find_verdict_language(text)


# ---- fixture-vs-real labelling ----------------------------------------


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_every_asset_declares_that_its_data_is_synthetic(symbol: str) -> None:
    """No real data exists anywhere in this repository. A page that does not
    say so invites a reader to mistake a seeded random walk for a market."""
    view = build_asset_view(symbol)

    assert view.data_source.is_real is False
    assert "synthetic" in view.data_source.label.lower()
    assert view.data_source.detail.strip()


def test_comi_page_says_no_real_egx_data_is_used(comi: AssetResearchView) -> None:
    """Checks the label and detail together: the requirement is that the page
    makes the claim, not that it uses one particular phrasing."""
    stated = f"{comi.data_source.label} {comi.data_source.detail}".lower()

    assert "egx" in stated
    assert "no real egx data" in stated or "not real egx" in stated
    assert "synthetic" in stated


# ---- GOLD: engine present ---------------------------------------------


def test_gold_has_a_valuation_with_interval_and_observation_count(gold: AssetResearchView) -> None:
    assert isinstance(gold.valuation, ValuationSection)
    fair_value = gold.valuation.result.fair_value

    assert fair_value.n_observations is not None and fair_value.n_observations > 0
    assert fair_value.uncertainty.lower < fair_value.uncertainty.upper
    assert isinstance(gold.invalidations, list) and gold.invalidations


def test_gold_fundamentals_are_not_applicable_rather_than_missing(gold: AssetResearchView) -> None:
    """The distinction that makes the empty state informative: gold has no
    cash flows, so this is an answer, not a gap. Marking it ENGINE_NOT_BUILT
    would imply someone should go and build it."""
    assert isinstance(gold.fundamental_evidence, Unavailable)
    assert gold.fundamental_evidence.reason is UnavailableReason.NOT_APPLICABLE
    assert gold.fundamental_evidence.blocked_by is None
    assert "no cash flows" in gold.fundamental_evidence.explanation.lower()


def test_gold_event_study_needs_a_macro_variant_that_is_not_built(gold: AssetResearchView) -> None:
    """Gold has no issuer, so the disclosure-based engine that exists does
    not apply; the macro-event variant that would is still unbuilt."""
    assert isinstance(gold.event_evidence, Unavailable)
    assert gold.event_evidence.reason is UnavailableReason.ENGINE_NOT_BUILT
    assert "macro-event" in gold.event_evidence.explanation


def test_comi_event_study_is_blocked_on_data_not_on_code_or_method(
    comi: AssetResearchView,
) -> None:
    """The reason answers exactly one question: what would unblock this?

    ENGINE_NOT_BUILT would be a lie -- the engine is built and tested.
    METHODOLOGICALLY_BLOCKED was the previous answer and was also wrong: the
    benchmark symbol resolves and a paid tier supplies the missing sessions,
    so the blocker is data. It had been chosen in order to make the page
    mention the rejected substitutions, which is a real requirement now served
    by a real field instead of by bending the reason (ADR 0034).
    """
    assert isinstance(comi.event_evidence, Unavailable)
    assert comi.event_evidence.reason is UnavailableReason.DATA_UNAVAILABLE
    assert "exists and is tested" in comi.event_evidence.explanation
    assert comi.event_evidence.blocked_by is not None
    assert "paid EODHD tier" in comi.event_evidence.blocked_by


def test_comi_page_states_every_event_study_blocker(comi: AssetResearchView) -> None:
    """Each blocker named with its own number, so a reader knows what would
    change the answer rather than only that something is missing."""
    assert isinstance(comi.event_evidence, Unavailable)
    explanation = comi.event_evidence.explanation

    assert "250 trading days" in explanation
    from research.catalog import REAL_SOURCE_TRADING_DAYS_AVAILABLE

    assert str(REAL_SOURCE_TRADING_DAYS_AVAILABLE) in explanation, (
        "the real-source ceiling must be stated, not just the fixture's"
    )
    assert REAL_SOURCE_TRADING_DAYS_AVAILABLE < 250, (
        "the ceiling drifts with the rolling window; what must not drift is "
        "that a rolling year cannot cover a 250-session estimation window"
    )
    assert "market benchmark" in explanation
    assert "MCDR" in explanation
    assert "double-digit one-day 'return'" in explanation
    # The figure on the page is the factor's own mechanical move, derived
    # from the corporate-action factor rather than from vendor prices.
    assert "-9.09%" in explanation


def test_the_benchmark_blocker_states_the_requirement(
    comi: AssetResearchView,
) -> None:
    """A bare "no index available" invites a contributor to construct one.
    The explanation has to state what is actually required and what is held."""
    assert isinstance(comi.event_evidence, Unavailable)
    explanation = comi.event_evidence.explanation

    assert "return beyond what the market did" in explanation
    assert "EGX30.INDX" in explanation
    assert "243" in explanation
    assert "250" in explanation


def test_the_rejected_substitutions_are_a_field_not_prose(
    comi: AssetResearchView,
) -> None:
    """Both closed doors are carried structurally, each with its evidence.

    Structured rather than prose because the parts are used differently: the
    name lets a reader recognise the idea they were about to have, and the
    evidence lets them check the claim instead of trusting it.
    """
    assert isinstance(comi.event_evidence, Unavailable)
    alternatives = comi.event_evidence.rejected_alternatives

    assert len(alternatives) == 2
    by_name = {a.name: a for a in alternatives}

    synthetic = next(a for n, a in by_name.items() if "constituent" in n.lower())
    assert "survivorship" in synthetic.why_rejected
    assert "active" in synthetic.why_rejected.lower()
    assert "Active EGX equities" in synthetic.evidence

    mean_adjusted = next(a for n, a in by_name.items() if "mean-adjusted" in n.lower())
    assert "+26%" in mean_adjusted.evidence
    assert "excluding zero" in mean_adjusted.evidence
    assert "beta times the market return" in mean_adjusted.why_rejected
    assert "calendar dependency" in mean_adjusted.why_rejected

    for alternative in alternatives:
        assert alternative.evidence.strip(), (
            "a rejection without evidence is an opinion, and will not survive "
            "somebody deciding to try it anyway"
        )


def test_the_benchmark_blocker_disappears_when_the_history_is_long_enough() -> None:
    """The page must not carry a hardcoded limitation. Seed a benchmark long
    enough for the estimation window and the blocker stops being stated."""
    from datetime import timedelta

    from core.domain import Bar
    from core.store import BitemporalStore
    from core.types import Currency, EntityRef
    from research.catalog import _benchmark_blocker, _event_study_unavailable

    empty = BitemporalStore()
    assert _benchmark_blocker(empty, required=250) is not None

    # 243 sessions -- our real tier -- is still short, and must still block.
    egx30 = EntityRef(ticker="EGX30", venue="EGX")

    def seed(n: int) -> BitemporalStore:
        store = BitemporalStore()
        start = date(2020, 1, 1)
        store.seed_bars(
            [
                Bar(
                    entity=egx30,
                    effective_date=start + timedelta(days=i),
                    knowledge_date=start + timedelta(days=i),
                    open=1000.0, high=1000.0, low=1000.0, close=1000.0,
                    volume=1_000_000, currency=Currency.EGP,
                    halt_flag=False, limit_hit=False, source="EODHD",
                )
                for i in range(n)
            ]
        )
        return store

    assert _benchmark_blocker(seed(243), required=250) is not None, (
        "243 sessions is the real shortfall and must not clear the blocker"
    )
    assert _benchmark_blocker(seed(250), required=250) is None
    assert (
        _event_study_unavailable(["a data blocker"], None).reason
        is UnavailableReason.DATA_UNAVAILABLE
    )


def test_the_price_history_blocker_is_measured_not_hardcoded() -> None:
    """The count comes from the dataset and the engine's own configuration,
    so the page cannot drift out of step with either."""
    from eventstudy.events import EventStudyConfig
    from research.catalog import _event_study_blockers, COMI_SYMBOL
    from core.fixtures import load_bars
    from core.store import BitemporalStore
    from core.types import EntityRef

    store = BitemporalStore()
    load_bars(store, tickers={COMI_SYMBOL})
    entity = EntityRef(ticker=COMI_SYMBOL, venue="EGX")
    actual_days = len({b.effective_date for b in store.bars_asof(entity, asof=date.max)})

    blockers = _event_study_blockers(store, entity, EventStudyConfig())

    assert any(f"holds {actual_days}" in b for b in blockers)


def test_a_cleared_blocker_stops_being_listed() -> None:
    """When data arrives the page must stop claiming it is missing --
    otherwise the blockers are prose, not a check."""
    from datetime import datetime as _dt

    from core.domain import CorporateAction, CorporateActionType
    from core.fixtures import load_bars
    from core.store import BitemporalStore
    from core.types import EntityRef
    from eventstudy.events import EventStudyConfig
    from research.catalog import _event_study_blockers, COMI_SYMBOL

    store = BitemporalStore()
    load_bars(store, tickers={COMI_SYMBOL})
    entity = EntityRef(ticker=COMI_SYMBOL, venue="EGX")

    before = _event_study_blockers(store, entity, EventStudyConfig())
    assert any("MCDR" in b for b in before)

    store.seed_corporate_actions(
        [
            CorporateAction(
                entity=entity,
                action_type=CorporateActionType.STOCK_SPLIT,
                effective_date=date(2025, 3, 1),
                knowledge_date=_dt(2025, 2, 20, 10, 0),
                source="MCDR",
                ratio_or_amount=1.1,
            )
        ]
    )
    after = _event_study_blockers(store, entity, EventStudyConfig())

    assert not any("MCDR" in b for b in after)
    assert len(after) == len(before) - 1


# ---- COMI: honest empty state -----------------------------------------


def test_comi_shows_price_data(comi: AssetResearchView) -> None:
    """The one thing COMI does have."""
    assert isinstance(comi.price, PriceSummary)
    assert comi.price.n_observations > 0
    assert comi.price.latest_close > 0
    assert comi.price.currency == "EGP"


def test_comi_has_no_valuation_no_divergence_and_no_quality_score(comi: AssetResearchView) -> None:
    """Nothing may compute a fair value, divergence or quality score for an
    equity: no such engine exists, and inventing one to fill the page is the
    specific failure this test guards."""
    assert isinstance(comi.valuation, Unavailable)
    assert comi.valuation.reason is UnavailableReason.ENGINE_NOT_BUILT
    assert isinstance(comi.fundamental_evidence, Unavailable)


def test_comi_valuation_explains_why_the_gold_model_is_not_reused(comi: AssetResearchView) -> None:
    """The reason matters: it is not that nobody got round to it, but that
    applying a macro-state model for a non-yielding asset to a bank would
    produce a meaningless number."""
    assert isinstance(comi.valuation, Unavailable)
    explanation = comi.valuation.explanation.lower()

    assert "gold model" in explanation
    assert "cash flow" in explanation or "balance sheet" in explanation


def test_comi_has_nothing_to_invalidate_and_says_so(comi: AssetResearchView) -> None:
    """"What would invalidate this" needs a thesis to invalidate. With no
    valuation there is none, and the page says that rather than showing an
    empty list."""
    assert isinstance(comi.invalidations, Unavailable)
    assert "no thesis" in comi.invalidations.explanation.lower()


def test_comi_still_states_risks(comi: AssetResearchView) -> None:
    """Absence of analysis does not mean absence of caveats -- the data
    provenance warnings still apply, and matter more when there is no model
    to contextualise them."""
    assert len(comi.risks) >= 2
    joined = " ".join(comi.risks).lower()
    assert "synthetic" in joined or "not real" in joined
    assert "no research engine" in joined


def test_comi_price_history_is_flagged_as_discontinuous(comi: AssetResearchView) -> None:
    """The COMI fixture stitches a 2011 block onto a 2025 block. Presenting
    that as one continuous series would be misleading."""
    assert isinstance(comi.price, PriceSummary)
    assert comi.price.is_continuous is False
    assert comi.price.largest_gap_days > 365


def test_comi_logs_no_experiment_run(comi: AssetResearchView) -> None:
    """No computation happened, so nothing should be recorded as if one had.
    Logging an empty run would corrupt the multiple-testing count."""
    assert comi.run_id is None


def test_the_benchmark_blocker_states_the_symbol_is_resolved(
    comi: AssetResearchView,
) -> None:
    """ADR 0030 concluded no EGX index existed. It does — under a virtual
    index exchange the vendor's own search endpoint denies. The page must not
    keep repeating the old conclusion, because "no index exists" and "the
    index exists but our tier is short" lead to different next actions."""
    assert isinstance(comi.event_evidence, Unavailable)
    explanation = comi.event_evidence.explanation

    assert "EGX30.INDX" in explanation
    assert "243" in explanation, "the sessions actually served"
    assert "250" in explanation, "against the estimation minimum"
    assert "undiscoverable" in explanation


def test_the_reason_never_encodes_the_rejected_alternatives(
    comi: AssetResearchView,
) -> None:
    """The rule, asserted directly. Whatever the reason is, it must be
    derivable from what would unblock the section -- never from the fact that
    alternatives were tried. If a future edit moves the rejections back into
    the reason, this fails."""
    assert isinstance(comi.event_evidence, Unavailable)

    assert comi.event_evidence.rejected_alternatives, "the doors must still be stated"
    assert comi.event_evidence.reason is not UnavailableReason.METHODOLOGICALLY_BLOCKED


def test_the_page_does_not_claim_the_free_tier_limit_was_worked_around(
    comi: AssetResearchView,
) -> None:
    assert isinstance(comi.event_evidence, Unavailable)
    assert "not worked around" in comi.event_evidence.explanation


# ---- both numeraires (docs/BRIEF.md §1) --------------------------------


def _store_with_fx(closes: list[tuple[str, float]], rates: list[tuple[str, float]]):  # type: ignore[no-untyped-def]
    from datetime import datetime

    from core.domain import Bar, MacroObservation
    from core.numeraire import EGP_PER_USD
    from core.store import BitemporalStore
    from core.types import Currency, EntityRef

    store = BitemporalStore()
    entity = EntityRef(ticker="COMI", venue="EGX")
    store.seed_bars(
        [
            Bar(
                entity=entity, effective_date=date.fromisoformat(d),
                knowledge_date=date.fromisoformat(d),
                open=c, high=c, low=c, close=c, volume=1_000,
                currency=Currency.EGP, halt_flag=False, limit_hit=False, source="EODHD",
            )
            for d, c in closes
        ]
    )
    store.seed_macro_observations(
        [
            MacroObservation(
                series_id=EGP_PER_USD, source="YAHOO",
                effective_date=date.fromisoformat(d),
                knowledge_date=datetime.combine(date.fromisoformat(d), datetime.max.time()),
                value=v, unit="egp_per_usd",
            )
            for d, v in rates
        ]
    )
    return store, entity


def test_a_gain_in_pounds_across_a_devaluation_is_shown_as_a_loss_in_dollars() -> None:
    """The reason the brief demands both numeraires. A +20% EGP move across
    a large devaluation is a loss in USD, and reporting only the first is not an
    omission -- it is the wrong sign.

    The rates are SYNTHETIC (20.000 -> 30.000 EGP per USD); the real vendor
    rates are not reproduced in the repository."""
    from research.catalog import _price_summary

    store, entity = _store_with_fx(
        closes=[("2024-03-06", 100.0), ("2024-03-07", 120.0)],
        rates=[("2024-03-06", 20.000), ("2024-03-07", 30.000)],
    )

    price = _price_summary(store, entity, asof=date(2024, 3, 7))

    assert isinstance(price, PriceSummary)
    assert price.period_return_egp == pytest.approx(0.20)
    assert price.period_return_usd is not None and price.period_return_usd < -0.19
    assert price.period_return_usd == pytest.approx(1.20 * 20.000 / 30.000 - 1.0)
    assert price.fx_effect is not None and price.fx_effect < -0.33
    assert price.latest_close_usd == pytest.approx(120.0 / 30.000)
    assert price.fx_source == "YAHOO"


def test_no_fx_series_means_no_usd_figure_and_a_stated_reason() -> None:
    """Never approximated. The brief asks for both numeraires or neither."""
    from research.catalog import _price_summary

    store, entity = _store_with_fx(
        closes=[("2024-03-06", 100.0), ("2024-03-07", 120.0)], rates=[]
    )

    price = _price_summary(store, entity, asof=date(2024, 3, 7))

    assert isinstance(price, PriceSummary)
    assert price.latest_close_usd is None
    assert price.period_return_usd is None
    assert price.numeraire_note is not None
    assert "no EGP/USD series" in price.numeraire_note


def test_a_missing_rate_on_the_latest_session_is_not_filled_from_a_neighbour() -> None:
    """The days without a rate are disproportionately the days around a
    disruption, which is exactly when a carried rate does most damage."""
    from research.catalog import _price_summary

    store, entity = _store_with_fx(
        closes=[("2024-03-06", 100.0), ("2024-03-07", 120.0)],
        rates=[("2024-03-06", 20.000)],  # SYNTHETIC rate
    )

    price = _price_summary(store, entity, asof=date(2024, 3, 7))

    assert isinstance(price, PriceSummary)
    assert price.latest_close_usd is None
    assert price.numeraire_note is not None
    assert "refusing to carry" in price.numeraire_note


def test_the_fx_series_obeys_asof() -> None:
    from research.catalog import _price_summary

    store, entity = _store_with_fx(
        closes=[("2024-03-06", 100.0), ("2024-03-07", 120.0)],
        rates=[("2024-03-06", 20.000), ("2024-03-07", 30.000)],  # SYNTHETIC rates
    )

    earlier = _price_summary(store, entity, asof=date(2024, 3, 6))

    assert isinstance(earlier, PriceSummary)
    assert earlier.latest_close_usd == pytest.approx(100.0 / 20.000)
    assert earlier.period_return_egp is None, "one session is not a window"
    assert earlier.period_return_usd is None


def test_the_licensed_source_states_the_display_prohibition() -> None:
    """EODHD prohibits 'displaying' by name, so a page showing these prices
    must not be deployed publicly (ADR 0026)."""
    from research.catalog import LICENSED_SOURCE_COMI

    assert LICENSED_SOURCE_COMI.is_real is True
    assert "not for public display" in LICENSED_SOURCE_COMI.label
    assert "displaying" in LICENSED_SOURCE_COMI.detail
    assert "one month" in LICENSED_SOURCE_COMI.detail


def test_the_fixture_page_no_longer_claims_no_real_egx_data_exists() -> None:
    """It did, and it stopped being true the day EODHD data was ingested."""
    from research.catalog import _FIXTURE_SOURCE_COMI

    assert "No real EGX data is used anywhere" not in _FIXTURE_SOURCE_COMI.detail
    assert _FIXTURE_SOURCE_COMI.is_real is False
