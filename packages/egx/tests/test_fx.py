"""EGP/USD acquisition and its cross-checks. No network: vendors are faked."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from core.domain import StructuralBreak
from core.numeraire import EGP_PER_USD
from core.store import BitemporalStore
from egxdata.fx import (
    IMPLAUSIBLE_DAILY_MOVE,
    UNIT,
    YAHOO_SYMBOL,
    FxIngestion,
    compare,
    fetch_yahoo,
    run_fx_ingestion,
    validate_against_breaks,
)


class FakeIndex:
    def __init__(self, day: date) -> None:
        self._day = day

    def date(self) -> date:
        return self._day


class FakeFrame:
    def __init__(self, rows: list[tuple[date, float]]) -> None:
        self._rows = rows

    def __len__(self) -> int:
        return len(self._rows)

    def iterrows(self):  # type: ignore[no-untyped-def]
        for day, close in self._rows:
            yield FakeIndex(day), {"Close": close}


def factory(rows: list[tuple[date, float]]):  # type: ignore[no-untyped-def]
    class Ticker:
        def history(self, period: str = "10y", auto_adjust: bool = False) -> FakeFrame:
            return FakeFrame(rows)

    return lambda symbol: Ticker()


def days(start: date, values: list[float]) -> list[tuple[date, float]]:
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


# ---- direction, the error that would be silent -------------------------


def test_the_symbol_is_the_egp_per_usd_direction_not_its_reciprocal() -> None:
    """`EGPUSD=X` is the inverse. Taking it would leave every USD figure wrong
    by a factor of about 2,500, with both orientations looking like plausible
    positive numbers."""
    assert YAHOO_SYMBOL == "USDEGP=X"
    assert UNIT == "egp_per_usd"


def test_rates_are_stored_as_a_macro_series_not_as_bars() -> None:
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.000, 48.000])))

    assert len(ingestion.observations) == 2
    assert {o.series_id for o in ingestion.observations} == {EGP_PER_USD}
    assert {o.unit for o in ingestion.observations} == {UNIT}


# ---- bad rows ----------------------------------------------------------


def test_a_non_positive_rate_is_rejected_and_recorded() -> None:
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.000, 0.0, 48.000])))

    assert len(ingestion.observations) == 2
    assert ingestion.completeness["rows_received"] == 3
    assert ingestion.completeness["rejections_by_rule"] == {"non_positive_rate": 1}
    assert ingestion.completeness["complete"] is True


# ---- large moves are reported, not cleaned -----------------------------


def test_the_2024_devaluation_is_reported_as_a_large_move_not_an_error() -> None:
    """A move of more than half in one session can be real data. A currency series is one of the few
    where a very large single-day move must survive cleaning."""
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.000, 48.000])))

    assert len(ingestion.large_moves) == 1
    day, move = ingestion.large_moves[0]
    assert day == date(2024, 3, 6), "Yahoo's 2024-03-07 bar is Egypt's 2024-03-06 (ADR 0047)"
    assert move == pytest.approx(0.604, abs=0.005)
    assert ingestion.implausible_moves == []


def test_a_move_beyond_any_recorded_devaluation_is_flagged_separately() -> None:
    """Set above the largest real move (the 2024 float, under +100%) so a genuine event does not
    trip it but a decimal-point error does."""
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.0, 300.0])))

    assert ingestion.large_moves == []
    assert len(ingestion.implausible_moves) == 1
    assert IMPLAUSIBLE_DAILY_MOVE == 1.0


# ---- two-source agreement ----------------------------------------------


def test_two_vendors_agreeing_produce_no_disagreements() -> None:
    rows = days(date(2026, 1, 1), [49.0, 49.1, 49.2])
    a = fetch_yahoo(factory(rows))
    b = fetch_yahoo(factory(rows))

    agreement = compare(a, b)

    assert agreement.overlapping_days == 3
    assert agreement.max_relative_gap == pytest.approx(0.0)
    assert agreement.disagreements == []


def test_a_vendor_disagreement_beyond_tolerance_is_listed() -> None:
    a = fetch_yahoo(factory(days(date(2026, 1, 1), [49.0, 49.1])))
    b = fetch_yahoo(factory(days(date(2026, 1, 1), [49.0, 60.0])))

    agreement = compare(a, b, tolerance=0.005)

    assert len(agreement.disagreements) == 1
    assert agreement.disagreements[0][0] == date(2026, 1, 1)


# ---- cross-check against the seeded breaks -----------------------------


def test_a_seeded_devaluation_is_confirmed_by_the_rate_series() -> None:
    """Two independent parts of the system agreeing: `core.seeds`, typed in
    from the historical record, and a vendor's daily rates."""
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.000, 48.000, 47.800])))
    breaks = [
        StructuralBreak(
            description="EGP devaluation",
            starts=date(2024, 3, 6),
            knowledge_date=date(2024, 3, 6),
        )
    ]

    check = validate_against_breaks(ingestion, breaks)[0]

    assert check.confirmed is True
    assert check.observed_on == date(2024, 3, 6)
    assert check.lag_sessions == 0, (
        "the rate moved on the announcement day; the old T+1 was Yahoo's dating (ADR 0047)"
    )
    assert check.move is not None and check.move > 0.5


def test_a_seeded_break_with_no_move_in_the_rate_is_not_confirmed() -> None:
    """Either the date is wrong or the series is. Both are worth knowing
    before anything is denominated in USD."""
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.0, 30.01, 30.02])))
    breaks = [
        StructuralBreak(
            description="EGP devaluation",
            starts=date(2024, 3, 6),
            knowledge_date=date(2024, 3, 6),
        )
    ]

    check = validate_against_breaks(ingestion, breaks)[0]

    assert check.confirmed is False
    assert check.observed_on is None


# ---- the store ---------------------------------------------------------


def test_ingestion_seeds_the_store_and_logs_a_run() -> None:
    store = BitemporalStore()
    ingestion = fetch_yahoo(factory(days(date(2024, 3, 6), [30.000, 48.000])))

    run = run_fx_ingestion(store, ingestion)

    stored = store.macro_observations_asof(EGP_PER_USD, asof=datetime.max)
    assert len(stored) == 2
    assert run.parameters["series_id"] == EGP_PER_USD
    assert len(store.experiment_runs()) == 1


def test_rates_are_invisible_before_the_session_they_describe_closes() -> None:
    """Yahoo bars dated 03-06 and 03-07 are Egypt's 03-05 and 03-06. At
    midday on 03-06 only 03-05's rate is knowable; 03-06's is not."""
    store = BitemporalStore()
    run_fx_ingestion(store, fetch_yahoo(factory(days(date(2024, 3, 6), [30.000, 48.000]))))

    early = store.macro_observations_asof(
        EGP_PER_USD, asof=datetime(2024, 3, 6, 12, 0)
    )
    assert [o.effective_date for o in early] == [date(2024, 3, 5)], (
        "a session's close is not knowable at midday"
    )


# ---- Yahoo's dating (ADR 0047) -------------------------------------------


def test_a_yahoo_bar_is_redated_to_the_previous_egyptian_day() -> None:
    """Yahoo stamps bars Monday-Friday at 00:00 London; Egypt's FX market
    trades Sunday-Thursday. Each bar is the previous day's Egyptian rate."""
    monday, friday = date(2026, 10, 5), date(2026, 10, 9)
    ingestion = fetch_yahoo(factory([(monday, 50.00), (friday, 50.20)]))

    assert [o.effective_date for o in ingestion.observations] == [
        date(2026, 10, 4), date(2026, 10, 8)
    ]
    assert [o.effective_date.strftime("%a") for o in ingestion.observations] == ["Sun", "Thu"]


def test_a_full_yahoo_week_covers_every_egx_session() -> None:
    """Re-dating is what gives EGX's Sunday sessions a rate at all: as dated,
    Yahoo has no Sunday bar and 20% of sessions had no conversion."""
    week = days(date(2026, 10, 5), [50.00, 50.10, 50.05, 50.15, 50.20])   # Mon..Fri bars
    ingestion = fetch_yahoo(factory(week))
    weekdays = {o.effective_date.strftime("%a") for o in ingestion.observations}
    assert weekdays == {"Sun", "Mon", "Tue", "Wed", "Thu"}


def test_the_2024_float_lands_on_its_announcement_day() -> None:
    """SYNTHETIC rates in the real pattern: Yahoo's 2024-03-06 bar holds the
    old rate, its 2024-03-07 bar the new one. The float was announced on
    2024-03-06 and EGX's own USD index translated at the new rate that day."""
    ingestion = fetch_yahoo(factory([(date(2024, 3, 6), 30.000), (date(2024, 3, 7), 48.000)]))
    rates = {o.effective_date: o.value for o in ingestion.observations}
    assert rates[date(2024, 3, 6)] == 48.000
    assert rates[date(2024, 3, 5)] == 30.000
