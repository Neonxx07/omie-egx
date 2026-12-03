"""DirectFN parsing, freshness semantics, validation and reconciliation.

No network. The provider takes an injected fetcher, so every status is
exercised deterministically.

The central property under test is **that an undated source stays undated**.
DirectFN's page claims to be today's data with a 15-minute delay, and on
2026-09-28 was serving a frozen 2025-12-31 snapshot. Nothing in this adapter
may quietly supply the missing date.

Every price, volume and turnover in this file is SYNTHETIC — not market data.
The fixtures mirror the shape of what DirectFN and EGX served (column order,
number formats, an AIFI row whose low sits above its open), not their values.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from egxdata.providers.base import DailyBarProvider, ProviderStatus
from egxdata.providers.directfn import (
    DOCUMENTED_FIELDS,
    DirectFNParseError,
    DirectFNProvider,
    parse_number,
    parse_trading_table,
)
from egxdata.providers.marketdata import (
    Availability,
    DelayClass,
    MarketObservation,
    MarketSnapshotProvider,
)
from egxdata.providers.reconcile_market import MarketStatus, compare_market

#: SYNTHETIC — not market data; mirrors the DirectFN tradingData.aspx table
#: schema (ten columns, in served order) observed 2026-09-28. Values are round
#: numbers chosen to keep each tested property: COMI's row is OHLC-consistent,
#: AIFI's low is above its open (as in the real feed), ZZZZ is unregistered.
PAGE = """<html><body><table>
<thead><tr><th>Company Name</th><th>Symbol</th><th>Open</th><th>Last</th><th>High</th>
<th>Low</th><th>Change</th><th>Change %</th><th>Volume</th><th>Turnover</th></tr></thead>
<tbody>
<tr><td>CIB</td><td>COMI</td><td>100.00</td><td>100.00</td><td>101.00</td><td>100.00</td>
    <td>0.00</td><td>0.00</td><td>1000000</td><td>100500000</td></tr>
<tr><td>Atlas</td><td>AIFI</td><td>5.00</td><td>5.20</td><td>5.30</td><td>5.10</td>
    <td>0.20</td><td>4.00</td><td>2000000</td><td>10400000</td></tr>
<tr><td>TMG Holding</td><td>TMGH</td><td>50.00</td><td>50.50</td><td>51.00</td><td>49.90</td>
    <td>0.50</td><td>1.00</td><td>3000000</td><td>151000000</td></tr>
<tr><td>Not Registered</td><td>ZZZZ</td><td>1.00</td><td>1.00</td><td>1.00</td><td>1.00</td>
    <td>0.00</td><td>0.00</td><td>10</td><td>10</td></tr>
</tbody></table></body></html>"""


def fetcher(body=PAGE, status=200, detail=""):
    def _fetch(url: str, timeout: float):
        return body, status, detail
    return _fetch


def provider(**kwargs):
    kwargs.setdefault("fetcher", fetcher())
    kwargs.setdefault("min_interval", 0.0)
    kwargs.setdefault("sleep", lambda _s: None)
    return DirectFNProvider(**kwargs)


# ------------------------------------------------------------------- numbers


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("100.00", 100.0), ("1,000,000", 1000000.0), ("0.00", 0.0), ("0", 0.0),
        ("-1.55", -1.55), ("4.00%", 4.0), ("+2.40", 2.4), ("(1.25)", -1.25),
        ("", None), ("-", None), ("--", None), ("N/A", None), ("n/a", None),
        ("abc", None),
    ],
)
def test_number_parsing(raw: str, expected: float | None) -> None:
    assert parse_number(raw) == expected


def test_zero_is_a_number_not_an_absence() -> None:
    """A traded zero and an empty cell are different facts."""
    assert parse_number("0") == 0.0
    assert parse_number("0") is not None
    assert parse_number("") is None


# ------------------------------------------------------------------- parsing


def test_table_parses_every_data_row() -> None:
    rows = parse_trading_table(PAGE)
    assert len(rows) == 4
    assert {r["symbol"] for r in rows} == {"COMI", "AIFI", "TMGH", "ZZZZ"}


def test_parsing_a_page_without_the_table_raises() -> None:
    with pytest.raises(DirectFNParseError):
        parse_trading_table("<html><body><p>nothing here</p></body></html>")


def test_header_row_is_not_mistaken_for_data() -> None:
    rows = parse_trading_table(PAGE)
    assert all(r["symbol"] != "Symbol" for r in rows)


# ------------------------------------------------------- protocol separation


def test_is_a_snapshot_provider_and_not_a_bar_provider() -> None:
    p = provider()
    assert isinstance(p, MarketSnapshotProvider)
    assert not isinstance(p, DailyBarProvider), (
        "a snapshot source cannot honour fetch_daily(start, end); keeping the "
        "protocols separate is what stops it pretending to"
    )


def test_public_provider_is_always_configured() -> None:
    assert provider().configured is True


# --------------------------------------------------------------- freshness


def test_every_observation_is_undated() -> None:
    """The property this whole adapter exists to preserve."""
    result = provider().fetch_snapshot()
    assert result.ok
    assert result.market_date is None
    assert result.delay_class is DelayClass.UNDATED
    assert all(o.market_date is None for o in result.observations)
    assert all(o.delay_class is DelayClass.UNDATED for o in result.observations)


def test_the_retrieval_time_is_never_used_as_the_market_date() -> None:
    """The specific error that would turn a nine-month-old print into today."""
    result = provider().fetch_snapshot()
    for observation in result.observations:
        assert observation.market_date is None
        assert observation.retrieved_at is not None
        assert observation.provider_timestamp is None


def test_an_undated_observation_must_explain_itself() -> None:
    with pytest.raises(ValueError, match="UNDATED with no delay_note"):
        MarketObservation(
            canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
            delay_class=DelayClass.UNDATED, delay_note="",
        )


def test_a_dated_delay_class_requires_a_date() -> None:
    with pytest.raises(ValueError, match="requires a date"):
        MarketObservation(
            canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
            market_date=None, delay_class=DelayClass.DELAYED,
        )


def test_the_delay_note_records_the_providers_contradictory_claim() -> None:
    result = provider().fetch_snapshot()
    note = result.observations[0].delay_note
    assert "Today Traded" in note
    assert "15 minutes" in note
    assert "2025-12-31" in note


def test_naive_timestamps_are_refused() -> None:
    with pytest.raises(ValueError, match="naive"):
        MarketObservation(
            canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
            delay_class=DelayClass.UNDATED, delay_note="n",
            retrieved_at=datetime(2026, 1, 1),
        )


# ---------------------------------------------------------------- identity


def test_unregistered_symbols_are_skipped_not_invented() -> None:
    """ZZZZ is in the page and not in OMIE's registry."""
    result = provider().fetch_snapshot()
    assert {o.canonical_symbol for o in result.observations} == {"COMI", "AIFI", "TMGH"}


def test_isin_comes_from_the_registry_not_the_page() -> None:
    assert "EGS60121C018" not in PAGE
    result = provider().fetch_snapshot()
    comi = result.for_symbol("COMI")
    assert comi is not None and comi.isin == "EGS60121C018"


def test_provider_attribution_on_every_row() -> None:
    result = provider().fetch_snapshot()
    assert {o.provider for o in result.observations} == {"directfn"}
    assert all(o.source_url.endswith("tradingData.aspx") for o in result.observations)
    assert all(o.source_reference.startswith("tradingData.aspx table row")
               for o in result.observations)


def test_the_providers_own_company_name_is_kept_verbatim() -> None:
    result = provider().fetch_snapshot()
    comi = result.for_symbol("COMI")
    assert comi is not None and comi.provider_name_raw == "CIB"


# -------------------------------------------------------------- validation


def test_ohlc_inconsistency_is_flagged_not_discarded() -> None:
    """The real feed served an AIFI row whose low was above its open. The
    synthetic row reproduces that shape (low 5.10 > open 5.00)."""
    result = provider().fetch_snapshot()
    aifi = result.for_symbol("AIFI")
    assert aifi is not None
    problems = aifi.ohlc_consistent()
    assert problems, "the inconsistency must be reported"
    assert "low" in problems[0]
    assert aifi.low == 5.10, "and the row must survive with its values intact"


def test_a_consistent_row_reports_nothing() -> None:
    result = provider().fetch_snapshot()
    comi = result.for_symbol("COMI")
    assert comi is not None and comi.ohlc_consistent() == []


def test_negative_volume_and_turnover_are_flagged() -> None:
    observation = MarketObservation(
        canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
        delay_class=DelayClass.UNDATED, delay_note="n",
        volume=-1.0, turnover=-2.0,
    )
    problems = observation.ohlc_consistent()
    assert any("negative volume" in p for p in problems)
    assert any("negative turnover" in p for p in problems)


def test_a_crossed_book_is_flagged() -> None:
    observation = MarketObservation(
        canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
        delay_class=DelayClass.UNDATED, delay_note="n",
        best_bid_price=10.0, best_ask_price=9.0,
    )
    assert any("crossed book" in p for p in observation.ohlc_consistent())


def test_implied_vwap_is_derived_and_never_stored_as_the_providers_vwap() -> None:
    result = provider().fetch_snapshot()
    comi = result.for_symbol("COMI")
    assert comi is not None
    assert comi.vwap is None, "DirectFN publishes no VWAP publicly"
    assert comi.implied_vwap() == pytest.approx(100500000 / 1000000)


def test_implied_vwap_is_none_when_volume_is_zero() -> None:
    observation = MarketObservation(
        canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
        delay_class=DelayClass.UNDATED, delay_note="n",
        volume=0.0, turnover=100.0,
    )
    assert observation.implied_vwap() is None


# ---------------------------------------------- documented vs actually public


def test_microstructure_fields_are_absent_not_zero() -> None:
    result = provider().fetch_snapshot()
    for observation in result.observations:
        assert observation.best_bid_price is None
        assert observation.best_ask_price is None
        assert observation.best_bid_quantity is None
        assert observation.best_ask_quantity is None
        assert observation.last_trade_quantity is None
        assert observation.vwap is None


def test_documented_fields_are_classified_against_what_arrives() -> None:
    """Marketing copy lists fifteen fields; nine arrive."""
    availability = DirectFNProvider.documented_field_availability()
    assert set(availability) == set(DOCUMENTED_FIELDS)
    captured = [k for k, v in availability.items() if v is Availability.ACTUALLY_CAPTURED]
    not_public = [k for k, v in availability.items() if v is Availability.NOT_PUBLIC]
    assert set(not_public) == {
        "best_ask_price", "best_ask_quantity", "best_bid_price",
        "best_bid_quantity", "last_trade_quantity", "vwap",
    }
    assert len(captured) == 9


# ------------------------------------------------------ statuses and retries


@pytest.mark.parametrize(
    "http_status,detail,expected",
    [
        (403, "HTTP 403", ProviderStatus.NOT_PERMITTED),
        (402, "HTTP 402", ProviderStatus.NOT_PERMITTED),
        (401, "HTTP 401", ProviderStatus.NOT_CONFIGURED),
        (404, "HTTP 404", ProviderStatus.INVALID_RESPONSE),
        (429, "HTTP 429", ProviderStatus.RATE_LIMITED),
        (None, "TimeoutError: timed out", ProviderStatus.TIMEOUT),
        (None, "ConnectionResetError: reset", ProviderStatus.TRANSPORT_ERROR),
    ],
)
def test_failures_map_to_distinct_statuses(http_status, detail, expected) -> None:
    p = provider(fetcher=fetcher(None, http_status, detail), retries=0)
    result = p.fetch_snapshot()
    assert result.status is expected
    assert not result.ok
    assert result.n == 0


def test_a_page_without_the_table_is_a_schema_error() -> None:
    p = provider(fetcher=fetcher("<html>maintenance</html>", 200, ""))
    assert p.fetch_snapshot().status is ProviderStatus.SCHEMA_ERROR


@pytest.mark.parametrize("status", [403, 402, 401, 404])
def test_access_refusals_are_not_retried(status: int) -> None:
    """§18: never retry an access refusal."""
    attempts: list[int] = []

    def counting(url: str, timeout: float):
        attempts.append(1)
        return None, status, f"HTTP {status}"

    provider(fetcher=counting, retries=3).fetch_snapshot()
    assert len(attempts) == 1


def test_transient_errors_are_retried_within_a_bound() -> None:
    attempts: list[int] = []

    def flaky(url: str, timeout: float):
        attempts.append(1)
        return None, 503, "HTTP 503"

    provider(fetcher=flaky, retries=2).fetch_snapshot()
    assert len(attempts) == 3


def test_requests_are_paced() -> None:
    slept: list[float] = []
    clock = {"t": 0.0}
    p = DirectFNProvider(
        fetcher=fetcher(), min_interval=5.0,
        sleep=lambda s: slept.append(s), clock=lambda: clock["t"],
    )
    p.fetch_snapshot()
    p.fetch_snapshot()
    assert slept and max(slept) == pytest.approx(5.0)


# ------------------------------------------------------------ reconciliation


def _obs(provider_name: str, market_date: date | None, **kwargs):
    # SYNTHETIC — not market data; same values as the synthetic COMI row above.
    base = dict(
        canonical_symbol="COMI", isin="EGS60121C018", provider=provider_name,
        provider_symbol="COMI", market_date=market_date,
        delay_class=DelayClass.END_OF_DAY if market_date else DelayClass.UNDATED,
        delay_note="" if market_date else "source states no date",
        open=100.0, high=101.0, low=100.0, last=100.0, volume=1000000.0,
    )
    base.update(kwargs)
    return MarketObservation(**base)


def test_an_undated_side_blocks_the_price_comparison_entirely() -> None:
    """The decisive rule: date before price."""
    result = compare_market(_obs("directfn", None), _obs("egx_bff", date(2026, 9, 24)))
    assert result.overall is MarketStatus.UNCOMPARABLE
    assert "states no market date" in result.reason
    assert all(f.status is MarketStatus.UNCOMPARABLE for f in result.fields)


def test_different_sessions_are_a_timestamp_difference_not_a_mismatch() -> None:
    # SYNTHETIC — not market data; mirrors the shape of an EGX BFF
    # observation for 2026-09-24 (a later session at a different level).
    result = compare_market(
        _obs("directfn", date(2025, 12, 31)),
        _obs("egx_bff", date(2026, 9, 24), open=120.0, high=121.5, low=119.5, last=121.0),
    )
    assert result.overall is MarketStatus.TIMESTAMP_DIFFERENCE
    assert "not in disagreement" in result.reason


def test_identical_rows_on_the_same_session_match() -> None:
    result = compare_market(
        _obs("directfn", date(2025, 12, 31)), _obs("eodhd", date(2025, 12, 31))
    )
    assert result.overall is MarketStatus.MATCH
    matched = [f for f in result.fields if f.status is MarketStatus.MATCH]
    assert {f.field for f in matched} >= {"open", "high", "low", "last", "volume"}


def test_a_small_difference_is_rounding_not_a_mismatch() -> None:
    result = compare_market(
        _obs("directfn", date(2025, 12, 31), last=100.0),
        _obs("yahoo", date(2025, 12, 31), last=100.004),
    )
    last = next(f for f in result.fields if f.field == "last")
    assert last.status is MarketStatus.ROUNDING_DIFFERENCE


def test_a_real_difference_is_a_mismatch_with_arithmetic() -> None:
    result = compare_market(
        _obs("directfn", date(2025, 12, 31), last=100.0),
        _obs("yahoo", date(2025, 12, 31), last=107.0),
    )
    last = next(f for f in result.fields if f.field == "last")
    assert last.status is MarketStatus.MISMATCH
    assert last.absolute_difference == pytest.approx(7.0)


def test_a_field_absent_on_one_side_is_missing() -> None:
    result = compare_market(
        _obs("directfn", date(2025, 12, 31), turnover=100500000.0),
        _obs("eodhd", date(2025, 12, 31), turnover=None),
    )
    turnover = next(f for f in result.fields if f.field == "turnover")
    assert turnover.status is MarketStatus.MISSING


def test_reconciliation_never_produces_a_chosen_value() -> None:
    result = compare_market(
        _obs("directfn", date(2025, 12, 31)), _obs("eodhd", date(2025, 12, 31))
    )
    for field_result in result.fields:
        keys = set(field_result.summary())
        assert "value" not in keys
        assert {"left_value", "right_value"} <= keys
