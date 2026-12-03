"""Yahoo adapter, corporate actions, reconciliation and adjustment checks.

**No network.** The ticker factory is injected, so the suite runs without
Yahoo, without a key, and without depending on a third party's uptime.

The fixtures encode what live testing actually found (ADR 0029), including
two real defects in Yahoo's data — so a future change that papers over
either of them fails here.

Every price, volume and dividend in this file is SYNTHETIC — not market data.
Where a test reconstructs a real case (COMI's 2025-12-17 split, the
2026-06-17 padded session, the 2025-11-24 unexplained gap) it mirrors the
behaviour Yahoo and EODHD showed on those dates — dates, corporate-action
factors, zero volumes, signs and which side disagrees — with round numbers in
place of the observed values.
"""

from datetime import date, datetime

import pytest

from core.domain import Bar, CorporateActionType
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from egxdata.adapters.yahoo import YahooAdapter, YahooError, _cumulative_split_factor
from egxdata.adjustment import AdjustmentStatus, ratio_implied_return, verify_adjustment
from egxdata.reconcile import DiscrepancyKind, reconcile_bars, reconcile_stored

COMI = EntityRef(ticker="COMI", venue="EGX")


class FakeFrame:
    """Minimal stand-in for the pandas frame yfinance returns."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows
        self.columns = list(rows[0]) if rows else []

    def __len__(self) -> int:
        return len(self._rows)

    def iterrows(self):  # type: ignore[no-untyped-def]
        for row in self._rows:
            yield row["Date"], row


class FakeTicker:
    def __init__(self, history_rows: list[dict[str, object]], action_rows: list[dict[str, object]]) -> None:
        self._history = FakeFrame(history_rows)
        self._actions = FakeFrame(action_rows)

    def history(self, period: str = "max", auto_adjust: bool = False, **kwargs: object) -> FakeFrame:
        return self._history

    @property
    def actions(self) -> FakeFrame:
        return self._actions


def bar_row(day: str, close: float, volume: int = 1000) -> dict[str, object]:
    return {
        "Date": datetime.fromisoformat(day),
        "Open": close,
        "High": close,
        "Low": close,
        "Close": close,
        "Volume": volume,
    }


def action_row(day: str, dividend: float = 0.0, split: float = 0.0) -> dict[str, object]:
    return {"Date": datetime.fromisoformat(day), "Dividends": dividend, "Stock Splits": split}


def adapter_for(history: list[dict[str, object]], actions: list[dict[str, object]]) -> YahooAdapter:
    return YahooAdapter(ticker_factory=lambda symbol: FakeTicker(history, actions))


# ---- corporate actions: the priority output ---------------------------


def test_dividends_and_splits_both_become_corporate_actions() -> None:
    adapter = adapter_for(
        [bar_row("2025-01-05", 100.0)],
        [action_row("2025-03-01", dividend=5.0), action_row("2025-06-01", split=1.1)],
    )

    actions = adapter.fetch_corporate_actions("COMI")

    kinds = {a.action_type for a in actions}
    assert CorporateActionType.REGULAR_DIVIDEND in kinds
    assert CorporateActionType.STOCK_SPLIT in kinds
    assert all(a.source == "YAHOO" for a in actions)


def test_a_no_op_split_ratio_is_discarded() -> None:
    """Yahoo emits 0.0 or 1.0 in the splits column on ordinary days. Storing
    those as corporate actions would fill the table with non-events."""
    adapter = adapter_for(
        [bar_row("2025-01-05", 100.0)],
        [action_row("2025-01-05", split=1.0), action_row("2025-01-06", split=0.0)],
    )

    assert adapter.fetch_corporate_actions("COMI") == []


def test_corporate_actions_are_seeded_in_the_same_run_as_the_prices() -> None:
    """Ingesting prices without their actions leaves a series nothing can
    safely compute a return from."""
    store = BitemporalStore()
    adapter = adapter_for(
        [bar_row("2025-01-05", 110.0), bar_row("2025-01-06", 100.0)],
        [action_row("2025-01-06", split=1.1)],
    )

    run = adapter.run(store, "COMI")

    assert run.result["corporate_actions_written"] == 1
    assert len(store.corporate_actions_asof(COMI, asof=datetime.max)) == 1
    assert len(store.bars_asof(COMI, asof=date.max)) == 2


# ---- raw reconstruction ------------------------------------------------


def test_close_is_un_adjusted_back_to_the_traded_price() -> None:
    """Yahoo's Close is split-back-adjusted. Multiplying by the ratios that
    take effect later recovers what actually traded -- verified live against
    EODHD to the cent (ADR 0029). SYNTHETIC closes; the 1.1 factor and dates
    are COMI's 2025-12-17 split."""
    adapter = adapter_for(
        [bar_row("2025-12-16", 100.00), bar_row("2025-12-17", 95.00)],
        [action_row("2025-12-17", split=1.1)],
    )

    bars = {b.effective_date: b.close for b in adapter.fetch("COMI").bars}

    assert bars[date(2025, 12, 16)] == pytest.approx(110.00, abs=0.01)
    assert bars[date(2025, 12, 17)] == pytest.approx(95.00, abs=0.01)


def test_the_split_factor_excludes_the_effective_date_itself() -> None:
    """Yahoo's adjustment applies from the effective date onward, so that
    day's own price is already post-split."""
    ratios = {date(2025, 12, 17): 1.1}

    assert _cumulative_split_factor(date(2025, 12, 16), ratios) == pytest.approx(1.1)
    assert _cumulative_split_factor(date(2025, 12, 17), ratios) == pytest.approx(1.0)


def test_multiple_splits_compound() -> None:
    ratios = {date(2021, 8, 16): 1.3333, date(2025, 12, 17): 1.1}

    assert _cumulative_split_factor(date(2020, 1, 1), ratios) == pytest.approx(1.3333 * 1.1)


def test_zero_volume_sessions_are_flagged_and_empty_responses_raise() -> None:
    adapter = adapter_for([bar_row("2025-01-05", 100.0, volume=0)], [])
    assert adapter.fetch("COMI").bars[0].halt_flag is True

    with pytest.raises(YahooError, match="no rows"):
        adapter_for([], []).fetch("COMI")


# ---- adjustment verification ------------------------------------------


def test_an_unadjusted_split_is_detected_with_its_false_return() -> None:
    """The failure the whole exercise exists to prevent: a 2:1 split in a raw
    series reads as a -50% one-day crash."""
    store = BitemporalStore()
    # Yahoo's own Close is smooth across its split (it back-adjusts). The
    # adapter reconstructs the raw series, which is where the jump appears.
    adapter = adapter_for(
        [bar_row("2025-06-02", 50.0), bar_row("2025-06-03", 50.0), bar_row("2025-06-04", 50.5)],
        [action_row("2025-06-03", split=2.0)],
    )
    adapter.run(store, "COMI")

    stored = {b.effective_date: b.close for b in store.bars_asof(COMI, asof=date.max)}
    assert stored[date(2025, 6, 2)] == pytest.approx(100.0), "pre-split raw price is double"
    assert stored[date(2025, 6, 3)] == pytest.approx(50.0)

    report = verify_adjustment(
        store.bars_asof(COMI, asof=date.max),
        store.corporate_actions_asof(COMI, asof=datetime.max),
    )

    assert len(report.unadjusted) == 1
    assert report.unadjusted[0].status is AdjustmentStatus.UNADJUSTED
    assert report.worst_false_return == pytest.approx(0.5, abs=0.02)


def test_an_adjusted_series_shows_no_jump() -> None:
    bars = [
        Bar(
            entity=COMI,
            effective_date=date(2025, 6, day),
            knowledge_date=date(2025, 6, day),
            open=50.0, high=50.0, low=50.0, close=close,
            volume=1000, currency=Currency.EGP, halt_flag=False, limit_hit=False, source="TEST",
        )
        for day, close in ((2, 50.0), (3, 50.2), (4, 50.5))
    ]
    from core.domain import CorporateAction

    actions = [
        CorporateAction(
            entity=COMI,
            action_type=CorporateActionType.STOCK_SPLIT,
            effective_date=date(2025, 6, 3),
            knowledge_date=datetime(2025, 6, 3),
            source="YAHOO",
            ratio_or_amount=2.0,
        )
    ]

    report = verify_adjustment(bars, actions)

    assert report.unadjusted == []
    assert report.checks[0].status is AdjustmentStatus.ADJUSTED


def test_ratio_implied_return_matches_the_arithmetic() -> None:
    from core.domain import CorporateAction

    split = CorporateAction(
        entity=COMI, action_type=CorporateActionType.STOCK_SPLIT,
        effective_date=date(2025, 1, 1), knowledge_date=datetime(2025, 1, 1),
        source="YAHOO", ratio_or_amount=1.1,
    )
    dividend = CorporateAction(
        entity=COMI, action_type=CorporateActionType.REGULAR_DIVIDEND,
        effective_date=date(2025, 1, 1), knowledge_date=datetime(2025, 1, 1),
        source="YAHOO", ratio_or_amount=5.0,
    )

    assert ratio_implied_return(split, 110.0) == pytest.approx(1 / 1.1 - 1)
    assert ratio_implied_return(dividend, 100.0) == pytest.approx(-0.05)


# ---- reconciliation ----------------------------------------------------


def make_bars(values: dict[str, float], volume: int = 1000) -> list[Bar]:
    return [
        Bar(
            entity=COMI, effective_date=date.fromisoformat(d), knowledge_date=date.fromisoformat(d),
            open=v, high=v, low=v, close=v, volume=volume,
            currency=Currency.EGP, halt_flag=False, limit_hit=False, source="TEST",
        )
        for d, v in values.items()
    ]


def test_matching_sources_report_no_discrepancies() -> None:
    a = make_bars({"2025-01-05": 100.0, "2025-01-06": 101.0})
    report = reconcile_bars(a, make_bars({"2025-01-05": 100.0, "2025-01-06": 101.0}), "YAHOO", "EODHD")

    assert report.discrepancies == []
    assert report.agreement_rate == 1.0
    assert report.overlapping_days == 2


def test_a_gap_matching_a_split_ratio_is_classified_as_adjustment_convention() -> None:
    """The most likely disagreement between any two vendors, and not a data
    error. Live, this classified 79 of 242 overlapping sessions."""
    a = make_bars({"2025-01-05": 110.0})
    b = make_bars({"2025-01-05": 100.0})

    report = reconcile_bars(a, b, "YAHOO", "EODHD", known_split_ratios=[1.1])

    assert [d.kind for d in report.discrepancies] == [DiscrepancyKind.ADJUSTMENT_CONVENTION]
    assert report.unexplained_price_mismatches == []


def test_an_unexplained_gap_is_kept_separate_from_an_explained_one() -> None:
    """The unexplained ones are what a human should look at; burying them
    among convention differences would waste the signal."""
    a = make_bars({"2025-01-05": 110.0, "2025-01-06": 105.0})
    b = make_bars({"2025-01-05": 100.0, "2025-01-06": 102.0})

    report = reconcile_bars(a, b, "YAHOO", "EODHD", known_split_ratios=[1.1])

    assert len(report.unexplained_price_mismatches) == 1
    assert report.unexplained_price_mismatches[0].effective_date == date(2025, 1, 6)


def test_sessions_present_in_only_one_source_are_coverage_gaps_not_price_errors() -> None:
    a = make_bars({"2025-01-05": 100.0, "2025-01-06": 101.0})
    b = make_bars({"2025-01-05": 100.0})

    report = reconcile_bars(a, b, "YAHOO", "EODHD")

    assert [d.kind for d in report.discrepancies] == [DiscrepancyKind.MISSING_IN_B]
    assert report.only_in_a == 1


def test_volume_disagreement_is_recorded_separately_from_price() -> None:
    a = make_bars({"2025-01-05": 100.0}, volume=1000)
    b = make_bars({"2025-01-05": 100.0}, volume=5000)

    report = reconcile_bars(a, b, "YAHOO", "EODHD")

    assert [d.kind for d in report.discrepancies] == [DiscrepancyKind.VOLUME_MISMATCH]


def test_the_report_states_that_it_prefers_no_source() -> None:
    """docs/BRIEF.md §4 forbids silently choosing one source. The module
    picks none, and says so in its own output."""
    report = reconcile_bars(make_bars({"2025-01-05": 100.0}), make_bars({"2025-01-05": 100.0}), "YAHOO", "EODHD")

    assert "no source is preferred" in str(report.summary()["policy"])


# ---- the two real Yahoo defects, pinned --------------------------------


def test_yahoo_split_adjustment_boundary_can_disagree_with_its_own_action_date() -> None:
    """A real defect found live (ADR 0029): Yahoo divided COMI's Close by
    1.1 from 2025-12-08 while reporting the split on 2025-12-17 — seven
    sessions apart. Reconstruction using the reported date is therefore
    correct after the boundary and over-adjusted before it.

    Reproduced here so that the reconstruction is never trusted unchecked.
    SYNTHETIC closes; the dates and the 1.1 factor are the real case's.
    """
    adapter = adapter_for(
        [
            bar_row("2025-12-07", 110.00),  # Yahoo has NOT divided yet
            bar_row("2025-12-08", 100.00),  # Yahoo HAS divided, 9 sessions early
            bar_row("2025-12-16", 100.00),
            bar_row("2025-12-17", 95.00),
        ],
        [action_row("2025-12-17", split=1.1)],
    )
    reconstructed = {b.effective_date: b.close for b in adapter.fetch("COMI").bars}

    # Correct after Yahoo's own (early) boundary...
    assert reconstructed[date(2025, 12, 16)] == pytest.approx(110.00, abs=0.01)
    # ...and wrong before it: the true traded price was 110.00, not 121.00.
    assert reconstructed[date(2025, 12, 7)] == pytest.approx(121.00, abs=0.01)
    assert reconstructed[date(2025, 12, 7)] != pytest.approx(110.00, abs=0.5)


def test_reconciliation_detects_that_defect() -> None:
    """The defect is invisible in one source and obvious in two. This is the
    case that justifies the two-source requirement."""
    yahoo = make_bars({"2025-12-07": 121.00, "2025-12-16": 110.00})
    eodhd = make_bars({"2025-12-07": 110.00, "2025-12-16": 110.00})

    report = reconcile_bars(yahoo, eodhd, "YAHOO", "EODHD", known_split_ratios=[1.1])

    assert len(report.discrepancies) == 1
    assert report.discrepancies[0].effective_date == date(2025, 12, 7)


def test_yahoo_pads_closed_sessions_with_stale_prices() -> None:
    """The second real defect: Yahoo emits rows for EGX holidays carrying the
    previous close at zero volume (three consecutive in the live data). These
    are not halts and not sessions — they are vendor forward-fill, the very
    thing docs/BRIEF.md §4 forbids, committed before we ever see the data.
    SYNTHETIC prices and volumes; the pattern is the observed one."""
    adapter = adapter_for(
        [
            bar_row("2026-05-25", 100.0, volume=50_000),
            bar_row("2026-05-26", 100.0, volume=0),
            bar_row("2026-05-27", 100.0, volume=0),
            bar_row("2026-05-28", 100.0, volume=0),
        ],
        [],
    )

    bars = adapter.fetch("COMI").bars
    padded = [b for b in bars if b.volume == 0]

    assert len(padded) == 3
    assert all(b.halt_flag for b in padded), (
        "zero-volume rows must be flagged so no return is computed across them"
    )
    assert len({b.close for b in padded}) == 1, "padding repeats the previous close"


# ---- reconciliation over stored data (ADR 0032) ------------------------


def sourced_bars(values: dict[str, float], source: str) -> list[Bar]:
    return [
        Bar(
            entity=COMI, effective_date=date.fromisoformat(d), knowledge_date=date.fromisoformat(d),
            open=v, high=v, low=v, close=v, volume=1000,
            currency=Currency.EGP, halt_flag=False, limit_hit=False, source=source,
        )
        for d, v in values.items()
    ]


def two_source_store() -> BitemporalStore:
    store = BitemporalStore()
    store.seed_bars(sourced_bars({"2025-01-05": 100.0, "2025-01-06": 101.0}, "EODHD"))
    store.seed_bars(sourced_bars({"2025-01-05": 100.0, "2025-01-06": 120.0}, "YAHOO"))
    return store


def test_a_store_holding_two_sources_refuses_an_unqualified_bars_query() -> None:
    """The failure this prevents is silent: two bars per session, every
    return computed from them wrong, and nothing looking wrong."""
    store = two_source_store()

    with pytest.raises(ValueError, match="pass source="):
        store.bars_asof(COMI, asof=date(2025, 1, 6))

    assert store.sources_for(COMI) == ["EODHD", "YAHOO"]
    assert len(store.bars_asof(COMI, asof=date(2025, 1, 6), source="YAHOO")) == 2


def test_reconciliation_runs_over_the_store_not_only_at_ingestion() -> None:
    """The point of Bar.source: a reviewer can re-run the only automated
    error detector this project has, over what the store actually holds."""
    report = reconcile_stored(two_source_store(), COMI, date(2025, 1, 6), "EODHD", "YAHOO")

    assert report.overlapping_days == 2
    assert [d.effective_date for d in report.unexplained_price_mismatches] == [date(2025, 1, 6)]


def test_stored_reconciliation_will_not_explain_a_gap_with_a_not_yet_public_split() -> None:
    """The ratios come from the store at the same asof, so an action
    announced later cannot retroactively excuse a mismatch."""
    from core.domain import CorporateAction

    store = BitemporalStore()
    store.seed_bars(sourced_bars({"2025-01-05": 100.0}, "EODHD"))
    store.seed_bars(sourced_bars({"2025-01-05": 50.0}, "YAHOO"))
    store.seed_corporate_actions(
        [
            CorporateAction(
                entity=COMI, action_type=CorporateActionType.STOCK_SPLIT,
                effective_date=date(2025, 1, 5), knowledge_date=datetime(2025, 3, 1),
                source="YAHOO", ratio_or_amount=2.0,
            )
        ]
    )

    before = reconcile_stored(store, COMI, date(2025, 1, 5), "EODHD", "YAHOO")
    after = reconcile_stored(store, COMI, date(2025, 3, 2), "EODHD", "YAHOO")

    assert before.counts_by_kind() == {DiscrepancyKind.PRICE_MISMATCH.value: 1}
    assert after.counts_by_kind() == {DiscrepancyKind.ADJUSTMENT_CONVENTION.value: 1}


# ---- stale padding and quarantine (ADR 0032) ---------------------------


def bar_with(day: str, close: float, volume: int, source: str) -> Bar:
    d = date.fromisoformat(day)
    return Bar(
        entity=COMI, effective_date=d, knowledge_date=d,
        open=close, high=close, low=close, close=close, volume=volume,
        currency=Currency.EGP, halt_flag=volume == 0, limit_hit=False, source=source,
    )


def test_a_padded_row_is_classified_as_padding_not_as_a_price_disagreement() -> None:
    """The real 2026-06-17 case: Yahoo reports zero volume and the previous
    close while EODHD reports a multi-million-share session. Counting that as
    a price mismatch would send someone hunting for a pricing error that does
    not exist, and would hide a missing observation. SYNTHETIC values."""
    eodhd = [
        bar_with("2026-06-16", 100.00, 2_000_000, "EODHD"),
        bar_with("2026-06-17", 103.00, 5_000_000, "EODHD"),
    ]
    yahoo = [
        bar_with("2026-06-16", 100.00, 2_000_000, "YAHOO"),
        bar_with("2026-06-17", 100.00, 0, "YAHOO"),
    ]

    report = reconcile_bars(eodhd, yahoo, "EODHD", "YAHOO")

    assert report.counts_by_kind() == {DiscrepancyKind.STALE_PADDING.value: 1}
    assert report.unexplained_price_mismatches == []
    assert report.quarantined_dates == []


def test_all_three_signatures_are_required_before_calling_a_row_padded() -> None:
    """A genuinely untraded session has zero volume too. Without the
    repeated-close and real-counterpart conditions, every quiet day on a thin
    EGX name would be misreported as a vendor defect. SYNTHETIC values."""
    eodhd = [
        bar_with("2026-06-16", 100.00, 2_000_000, "EODHD"),
        bar_with("2026-06-17", 103.00, 5_000_000, "EODHD"),
    ]
    # Zero volume, but the close moved -- so it is not a repeat of anything.
    yahoo = [
        bar_with("2026-06-16", 100.00, 2_000_000, "YAHOO"),
        bar_with("2026-06-17", 97.00, 0, "YAHOO"),
    ]

    report = reconcile_bars(eodhd, yahoo, "EODHD", "YAHOO")

    assert report.counts_by_kind() == {DiscrepancyKind.PRICE_MISMATCH.value: 1}


def test_an_unexplained_mismatch_is_quarantined_rather_than_reconciled() -> None:
    """The real 2025-11-24 case: both sources report a traded session and
    they disagree by more than a percent for no identified reason. The report
    must not choose between them. SYNTHETIC values (a 1.5% gap, and volumes
    that differ several-fold, as observed)."""
    eodhd = [bar_with("2025-11-24", 100.00, 500_000, "EODHD")]
    yahoo = [bar_with("2025-11-24", 98.50, 4_000_000, "YAHOO")]

    report = reconcile_bars(eodhd, yahoo, "EODHD", "YAHOO")

    assert report.quarantined_dates == [date(2025, 11, 24)]
    assert len(report.unexplained_price_mismatches) == 1
    # Neither price is preferred, adjusted or averaged anywhere in the output.
    values = {report.discrepancies[0].value_a, report.discrepancies[0].value_b}
    assert values == {100.00, 98.50}
    assert "no source is preferred" in str(report.summary()["policy"])


def test_padding_does_not_mask_a_real_mismatch_on_another_day() -> None:
    # SYNTHETIC values.
    eodhd = [
        bar_with("2026-06-16", 100.00, 2_000_000, "EODHD"),
        bar_with("2026-06-17", 103.00, 5_000_000, "EODHD"),
        bar_with("2026-06-18", 105.00, 1_000_000, "EODHD"),
    ]
    yahoo = [
        bar_with("2026-06-16", 100.00, 2_000_000, "YAHOO"),
        bar_with("2026-06-17", 100.00, 0, "YAHOO"),
        bar_with("2026-06-18", 90.00, 900_000, "YAHOO"),
    ]

    report = reconcile_bars(eodhd, yahoo, "EODHD", "YAHOO")

    assert report.counts_by_kind() == {
        DiscrepancyKind.STALE_PADDING.value: 1,
        DiscrepancyKind.PRICE_MISMATCH.value: 1,
    }
    assert report.quarantined_dates == [date(2026, 6, 18)]
