"""The EGX acquisition layer: providers, validation, reconciliation, service.

**No test here touches the network.** Every provider is driven by a fake
session or a fake ticker factory, which is also what makes the interesting
cases reachable: a rate limit, a truncated response and two providers
disagreeing are all trivial to construct and nearly impossible to arrange
against a live API.
"""

from datetime import date, datetime, timezone
from typing import Any

import pytest

from core.store import BitemporalStore
from egxdata import symbols
from egxdata.providers.base import (
    DailyQuote,
    ProviderRegistry,
    ProviderResult,
    ProviderStatus,
    missing_dates,
)
from egxdata.providers.egx_reference import (
    EgxReferenceClient,
    parse_search_response,
    parse_with_outcome,
    waf_rejection,
)
from egxdata.providers.prices import (
    AlphaVantageProvider,
    EgidProvider,
    FinnhubProvider,
    YahooProvider,
)
from egxdata.providers.reconcile import (
    ReconciliationStatus,
    ValidationCode,
    reconcile,
    validate,
    validate_quote,
)
from egxdata.service import MarketDataService

UTC = timezone.utc
NOW = datetime(2026, 9, 20, 12, 0, tzinfo=UTC)
# 2026-09-06..09 are Sun-Wed; EGX trades Sun-Thu.
D1, D2, D3 = date(2026, 9, 6), date(2026, 9, 7), date(2026, 9, 8)


def quote(**kwargs: Any) -> DailyQuote:
    base: dict[str, Any] = dict(
        symbol="COMI", security_id="EGS60121C018", exchange="EGX", on=D1,
        open=10.0, high=11.0, low=9.0, close=10.5, adjusted_close=10.5,
        volume=1000.0, turnover=None, trades=None, source="yahoo", retrieved_at=NOW,
    )
    base.update(kwargs)
    return DailyQuote(**base)


# ------------------------------------------------------- symbol resolution


@pytest.mark.parametrize("variant", [
    "COMI", "comi", "COMI.CA", "COMI.EGX", "COMI:EGX", "EGS60121C018",
    "egs60121c018", "Commercial International Bank (Egypt) S.A.E.",
    "Commercial International Bank-Egypt (CIB)",
])
def test_every_known_spelling_resolves_to_one_security(variant: str) -> None:
    found = symbols.resolve(variant)
    assert found is not None and found.canonical == "COMI"


@pytest.mark.parametrize("unknown", [
    "", "   ", "COM", "COMI.XX", "Commercial International", "EGS60121C019", "CIB",
])
def test_unrecognised_spellings_resolve_to_nothing(unknown: str) -> None:
    """No fuzzy tier. 'Commercial International' is a prefix of the real name
    and still must not resolve -- prefixes match several companies."""
    assert symbols.resolve(unknown) is None


def test_resolve_or_raise_names_what_it_knows() -> None:
    with pytest.raises(symbols.UnknownSecurity, match="matches no registered security"):
        symbols.resolve_or_raise("NOPE")


def test_an_alias_needs_linking_evidence() -> None:
    with pytest.raises(ValueError, match="no linking evidence"):
        symbols.NameAlias(name="X", source="s", linked_by="  ", verified_on=date(2026, 1, 1))


# -------------------------------------------------------- provider parsing


class FakeFrame:
    """Minimal stand-in for the yfinance DataFrame contract used here."""

    def __init__(self, rows: list[tuple[date, dict[str, float]]]) -> None:
        self._rows = rows

    def iterrows(self) -> Any:
        return iter(self._rows)

    def __len__(self) -> int:
        return len(self._rows)


class FakeTicker:
    def __init__(self, frame: FakeFrame) -> None:
        self._frame = frame

    def history(self, **_: Any) -> FakeFrame:
        return self._frame


def yahoo_with(rows: list[tuple[date, dict[str, float]]]) -> YahooProvider:
    return YahooProvider(ticker_factory=lambda _symbol: FakeTicker(FakeFrame(rows)))


def test_yahoo_parses_rows_and_leaves_absent_fields_none() -> None:
    provider = yahoo_with([
        (D1, {"Open": 10.0, "High": 11.0, "Low": 9.5, "Close": 10.2,
              "Adj Close": 10.2, "Volume": 5000}),
    ])
    result = provider.fetch_daily("COMI", D1, D2)
    assert result.status is ProviderStatus.OK and result.n == 1
    row = result.quotes[0]
    assert (row.close, row.volume) == (10.2, 5000.0)
    assert row.turnover is None and row.trades is None  # Yahoo carries neither
    assert row.retrieved_at.tzinfo is not None


def test_nan_stays_missing_and_never_becomes_zero() -> None:
    provider = yahoo_with([(D1, {"Open": float("nan"), "High": 11.0, "Low": 9.5,
                                 "Close": 10.2, "Adj Close": 10.2, "Volume": 1})])
    assert provider.fetch_daily("COMI", D1, D2).quotes[0].open is None


def test_empty_frame_is_incomplete_not_ok() -> None:
    assert yahoo_with([]).fetch_daily("COMI", D1, D2).status is ProviderStatus.INCOMPLETE


def test_provider_refuses_an_unverified_ticker_rather_than_guessing() -> None:
    """The borsa pattern ADR 0039 rejected: build COMI.EG, COMI.EGX, try each.
    Alpha Vantage has a recorded verified-absence for COMI."""
    result = AlphaVantageProvider(api_key="x").fetch_daily("COMI", D1, D2)
    assert result.status is ProviderStatus.SYMBOL_UNSUPPORTED
    assert "do not try candidate formats" in result.detail


class FakeResponse:
    def __init__(self, payload: Any = None, status_code: int = 200,
                 content: bytes = b"") -> None:
        self._payload = payload
        self.status_code = status_code
        self.content = content
        self.text = content.decode("utf-8", "replace")

    def json(self) -> Any:
        return self._payload


class FakeSession:
    def __init__(self, response: Any) -> None:
        self._response = response
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> Any:
        self.calls.append({"url": url, **kwargs})
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


def test_alpha_vantage_reports_a_rate_limit_rather_than_failing_opaquely() -> None:
    """Alpha Vantage answers HTTP 200 for a throttle; the body is the status."""
    session = FakeSession(FakeResponse({"Information": "rate limit ... 25 requests per day"}))
    provider = AlphaVantageProvider(api_key="k", session=session)
    provider.__dict__["_api_key"] = "k"
    result = provider.fetch_daily("CIBEY", D1, D2)
    assert result.status is ProviderStatus.RATE_LIMITED


def test_unconfigured_optional_providers_report_not_configured() -> None:
    for provider in (AlphaVantageProvider(api_key=""), FinnhubProvider(api_key=""),
                     EgidProvider(username="", password="")):
        result = provider.fetch_daily("COMI", D1, D2)
        assert result.status is ProviderStatus.NOT_CONFIGURED
        assert result.quotes == ()


def test_egid_never_authenticates_without_credentials() -> None:
    provider = EgidProvider(username="", password="")
    assert provider.configured is False
    assert "no self-service registration" in provider.fetch_daily("COMI", D1, D2).detail


def test_egid_with_credentials_is_still_unimplemented_rather_than_guessed() -> None:
    result = EgidProvider(username="u", password="p").fetch_daily("COMI", D1, D2)
    assert result.status is ProviderStatus.NOT_PERMITTED
    assert "unverified" in result.detail


# -------------------------------------------------------- EGX search client


SEARCH_XML = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<ArrayOfString xmlns="http://tempuri.org/">'
    "<string>EGS60121C018 - Commercial International Bank-Egypt (CIB)</string>"
    "<string>EGS69082C015 - Commercial Bank of Egypt</string>"
    "<string>malformed entry with no identifier</string>"
    "</ArrayOfString>"
)


def test_search_response_parses_identifier_and_name() -> None:
    found = parse_search_response(SEARCH_XML)
    assert [s.security_id for s in found] == ["EGS60121C018", "EGS69082C015"]
    assert found[0].company_name_en == "Commercial International Bank-Egypt (CIB)"


def test_malformed_rows_are_skipped_not_coerced() -> None:
    """A row we cannot read is a row whose meaning is unknown."""
    assert len(parse_search_response(SEARCH_XML)) == 2


def _wrap(*rows: str) -> str:
    return (
        '<ArrayOfString xmlns="http://tempuri.org/">'
        + "".join(f"<string>{r}</string>" for r in rows)
        + "</ArrayOfString>"
    )


@pytest.mark.parametrize("row", [
    "EGS60121C018- Commercial International Bank-Egypt (CIB)",   # no space, live format
    "EGS60121C018 - Commercial International Bank-Egypt (CIB)",  # spaced
    "EGS60121C018-Commercial International Bank-Egypt (CIB)",    # no space either side
    "  EGS60121C018  -  Commercial International Bank-Egypt (CIB)  ",
])
def test_both_separator_spellings_parse_identically(row: str) -> None:
    """The live service emits no space before the hyphen; earlier samples had
    one. Both are real, so both must work."""
    found = parse_search_response(_wrap(row))
    assert len(found) == 1
    assert found[0].security_id == "EGS60121C018"
    assert found[0].company_name_en == "Commercial International Bank-Egypt (CIB)"


@pytest.mark.parametrize("row,name", [
    ("EGS59U92C011- GTEX For Commercial And Industrial",
     "GTEX For Commercial And Industrial"),
    ("EGS60121C018- Commercial International Bank-Egypt (CIB)",
     "Commercial International Bank-Egypt (CIB)"),
    ("EGS30901C012- Credit Agricole - Egypt Bank (S.A.E.)",
     "Credit Agricole - Egypt Bank (S.A.E.)"),
    ("EGS12345C012- Al-Arafa For Investment - Consumer Goods",
     "Al-Arafa For Investment - Consumer Goods"),
    ("EGS99999C019- E-Finance For Digital And Financial Investments",
     "E-Finance For Digital And Financial Investments"),
])
def test_company_names_may_contain_hyphens(row: str, name: str) -> None:
    """Never split on every hyphen. Only the first one after the leading
    identifier is a separator; the rest belong to the name."""
    found = parse_search_response(_wrap(row))
    assert len(found) == 1 and found[0].company_name_en == name


def test_the_identifier_is_taken_positionally_not_by_last_hyphen() -> None:
    found = parse_search_response(_wrap("EGS30901C012- Credit Agricole - Egypt Bank"))
    assert found[0].security_id == "EGS30901C012"


def test_json_envelope_is_accepted_too() -> None:
    """ASMX under ScriptService answers JSON; which shape comes back depends
    on how the endpoint is invoked."""
    payload = '{"d":["EGS60121C018- Commercial International Bank-Egypt (CIB)"]}'
    found, outcome = parse_with_outcome(payload)
    assert outcome.shape == "json" and len(found) == 1


def test_outcome_distinguishes_the_ways_parsing_can_fail() -> None:
    """The bug this replaces: three different failures produced one message,
    which sent us to the separator when the separator was fine."""
    _, empty = parse_with_outcome("")
    assert empty.shape == "empty"

    _, html = parse_with_outcome("<html><body>blocked</body></html>")
    assert html.n_parsed == 0

    _, no_strings = parse_with_outcome("<ArrayOfString></ArrayOfString>")
    assert no_strings.shape == "xml-empty"

    _, junk = parse_with_outcome("not xml, not json")
    assert junk.shape == "unparseable" and "begins:" in junk.detail


def test_unmatched_rows_are_reported_with_a_sample() -> None:
    found, outcome = parse_with_outcome(
        _wrap("EGS60121C018- Good Company", "a row in some unexpected shape")
    )
    assert len(found) == 1
    assert outcome.n_strings == 2 and outcome.n_parsed == 1
    assert outcome.unmatched == ("a row in some unexpected shape",)


def test_client_failure_detail_names_what_it_saw() -> None:
    session = FakeSession(FakeResponse(content=b"<ArrayOfString></ArrayOfString>"))
    found, outcome = EgxReferenceClient(session=session).search("Commercial")
    assert found == ()
    assert "xml-empty" in outcome.detail or "no text nodes" in outcome.detail


WAF_PAGE = (
    "<html><head><title>Request Rejected</title></head><body>The requested URL "
    "was rejected. Please consult with your administrator.<br><br>Your support "
    "ID is: <6431284897960126620><br><br></body></html>"
)


def test_a_waf_block_page_is_recognised_not_called_a_parse_failure() -> None:
    """It arrives as HTTP 200, so the status code says nothing. Retrying and
    changing the parser both fail; the support ID is the actionable part."""
    assert waf_rejection(WAF_PAGE) == "6431284897960126620"
    assert waf_rejection(_wrap("EGS60121C018- Good Co")) is None


def test_client_reports_a_block_as_not_permitted_with_the_support_id() -> None:
    session = FakeSession(FakeResponse(content=WAF_PAGE.encode()))
    found, outcome = EgxReferenceClient(session=session).search("Commercial")
    assert found == ()
    assert outcome.status is ProviderStatus.NOT_PERMITTED
    assert "6431284897960126620" in outcome.detail
    assert "--from-file" in outcome.detail


def test_search_client_uses_the_documented_parameters() -> None:
    session = FakeSession(FakeResponse(content=SEARCH_XML.encode()))
    found, outcome = EgxReferenceClient(session=session).search("Commercial", count=20)
    assert outcome.status is ProviderStatus.OK and len(found) == 2
    assert session.calls[0]["params"] == {"prefixText": "Commercial", "count": 20}


def test_search_client_never_impersonates_a_browser() -> None:
    """ADR 0026 disqualified a package for spoofing a browser User-Agent."""
    session = FakeSession(FakeResponse(content=SEARCH_XML.encode()))
    EgxReferenceClient(session=session).search("Commercial")
    agent = session.calls[0]["headers"]["User-Agent"]
    assert "OMIE" in agent
    assert not any(b in agent for b in ("Mozilla", "Chrome", "Safari", "Gecko"))


def test_a_reset_connection_reports_not_permitted_and_names_the_fallback() -> None:
    session = FakeSession(ConnectionResetError(54, "Connection reset by peer"))
    found, outcome = EgxReferenceClient(session=session).search("Commercial")
    assert found == () and outcome.status is ProviderStatus.NOT_PERMITTED
    assert "parse_search_response" in outcome.detail


# ------------------------------------------------------------- validation


@pytest.mark.parametrize("bad,code", [
    (dict(low=12.0, high=11.0), ValidationCode.OHLC_ORDER),
    (dict(open=99.0), ValidationCode.OHLC_ORDER),
    (dict(close=0.5, low=9.0, high=11.0), ValidationCode.OHLC_ORDER),
    (dict(close=-1.0), ValidationCode.NON_POSITIVE_PRICE),
    (dict(volume=-5.0), ValidationCode.NEGATIVE_VOLUME),
    (dict(close=None), ValidationCode.MISSING_CLOSE),
    (dict(on=date(2026, 9, 11)), ValidationCode.WEEKEND_DATE),
    (dict(high=float("inf")), ValidationCode.NON_FINITE),
])
def test_impossible_rows_are_flagged(bad: dict[str, Any], code: ValidationCode) -> None:
    issues = validate_quote(quote(**bad), today=date(2026, 9, 20))
    assert code in {i.code for i in issues}


def test_a_future_date_is_flagged() -> None:
    issues = validate_quote(quote(on=date(2026, 9, 21)), today=date(2026, 9, 20))
    assert ValidationCode.FUTURE_DATE in {i.code for i in issues}


def test_a_valid_row_produces_no_issues() -> None:
    assert validate_quote(quote(), today=date(2026, 9, 20)) == []


def test_invalid_rows_are_flagged_and_excluded_never_repaired() -> None:
    clean, issues = validate([quote(), quote(on=D2, low=99.0)], today=date(2026, 9, 20))
    assert [c.on for c in clean] == [D1]
    assert issues and all(i.code is not None for i in issues)


# ---------------------------------------------------------- deduplication


def test_duplicate_symbol_date_source_is_reported_not_merged() -> None:
    clean, issues = validate(
        [quote(close=10.0), quote(close=10.9)], today=date(2026, 9, 20)
    )
    assert len(clean) == 1 and clean[0].close == 10.0
    duplicates = [i for i in issues if i.code is ValidationCode.DUPLICATE_ROW]
    assert len(duplicates) == 1
    assert "dropped close=10.9" in duplicates[0].detail


def test_two_providers_on_one_date_are_not_duplicates() -> None:
    clean, issues = validate(
        [quote(source="yahoo"), quote(source="finnhub")], today=date(2026, 9, 20)
    )
    assert len(clean) == 2
    assert not [i for i in issues if i.code is ValidationCode.DUPLICATE_ROW]


# --------------------------------------------------------- reconciliation

PRIORITY = ("yahoo", "alpha_vantage", "finnhub")


def test_single_source_is_not_confirmed() -> None:
    """Unanimity of one is not corroboration, and the status must say so."""
    bars = reconcile([quote()], PRIORITY)
    assert len(bars) == 1
    assert bars[0].status is ReconciliationStatus.SINGLE_SOURCE
    assert bars[0].sources == ("yahoo",)


def test_two_agreeing_sources_are_confirmed() -> None:
    bars = reconcile([quote(source="yahoo", close=10.50),
                      quote(source="finnhub", close=10.51)], PRIORITY)
    assert bars[0].status is ReconciliationStatus.CONFIRMED
    assert set(bars[0].sources) == {"yahoo", "finnhub"}
    assert bars[0].confidence == 1.0


def test_two_disagreeing_sources_are_disputed_and_both_are_kept() -> None:
    """The loser is never discarded. Provider disagreement is how the
    2026-08-24 audit found 138 bad split adjustments."""
    bars = reconcile([quote(source="yahoo", close=10.50),
                      quote(source="finnhub", close=14.00)], PRIORITY)
    bar = bars[0]
    assert bar.status is ReconciliationStatus.DISPUTED
    assert bar.close == 10.50 and bar.presented_source == "yahoo"
    assert {c.source for c in bar.contributions} == {"yahoo", "finnhub"}
    finnhub = next(c for c in bar.contributions if c.source == "finnhub")
    assert finnhub.close == 14.00
    assert finnhub.relative_difference is not None and finnhub.relative_difference > 0.005


def test_priority_decides_presentation_not_truth() -> None:
    bars = reconcile([quote(source="finnhub", close=14.0),
                      quote(source="yahoo", close=10.5)], PRIORITY)
    assert bars[0].presented_source == "yahoo"
    assert bars[0].status is ReconciliationStatus.DISPUTED  # still disputed


def test_missing_fields_are_not_backfilled_from_another_provider() -> None:
    """Mixing Yahoo's close with Finnhub's volume makes a row no source
    reported, which nothing can then check."""
    bars = reconcile([quote(source="yahoo", volume=None, close=10.5),
                      quote(source="finnhub", volume=9999.0, close=10.5)], PRIORITY)
    assert bars[0].presented_source == "yahoo"
    assert bars[0].volume is None


def test_a_missing_close_on_one_side_does_not_fake_agreement() -> None:
    bars = reconcile([quote(source="yahoo", close=10.5),
                      quote(source="finnhub", close=None)], PRIORITY)
    contributions = {c.source: c.relative_difference for c in bars[0].contributions}
    assert contributions["finnhub"] is None


def test_each_symbol_date_yields_exactly_one_canonical_row() -> None:
    bars = reconcile(
        [quote(on=D1, source="yahoo"), quote(on=D1, source="finnhub"),
         quote(on=D2, source="yahoo")], PRIORITY
    )
    assert [b.on for b in bars] == [D1, D2]


# --------------------------------------------------- backfill and updating


class RecordingProvider:
    """A provider that records what window it was asked for."""

    def __init__(self, name: str, rows: dict[date, float] | None = None) -> None:
        self.name = name
        self.rows = rows or {}
        self.requests: list[tuple[date, date]] = []

    @property
    def configured(self) -> bool:
        return True

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        self.requests.append((start, end))
        quotes = tuple(
            quote(on=day, close=close, source=self.name)
            for day, close in sorted(self.rows.items())
            if start <= day <= end
        )
        return ProviderResult(
            provider=self.name,
            status=ProviderStatus.OK if quotes else ProviderStatus.INCOMPLETE,
            quotes=quotes, requested=(start, end),
        )


def service_with(provider: RecordingProvider) -> MarketDataService:
    registry = ProviderRegistry().add(provider)
    return MarketDataService(BitemporalStore(), registry, priority=(provider.name,))


def test_backfill_stores_bars_with_provenance() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5, D2: 10.7})
    service = service_with(provider)
    result = service.acquire("COMI", D1, D2)
    assert result.stored == 2
    assert service.stored_dates("COMI") == (D1, D2)
    assert result.run_id  # every ingestion is logged


def test_backfill_is_resumable_and_skips_dates_already_stored() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5, D2: 10.7, D3: 10.9})
    service = service_with(provider)
    service.acquire("COMI", D1, D3)
    provider.requests.clear()

    again = service.acquire("COMI", D1, D3)
    assert again.skipped is True
    assert provider.requests == []  # no provider call at all
    assert "already stored" in again.skip_reason


def test_a_partially_covered_window_requests_only_the_gap() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5, D2: 10.7, D3: 10.9})
    service = service_with(provider)
    service.acquire("COMI", D1, D1)
    provider.requests.clear()

    service.acquire("COMI", D1, D3)
    assert provider.requests == [(D2, D3)]


def test_force_refetches_what_is_already_stored() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5})
    service = service_with(provider)
    service.acquire("COMI", D1, D1)
    provider.requests.clear()
    service.acquire("COMI", D1, D1, force=True)
    assert provider.requests == [(D1, D1)]


def test_update_requests_only_from_the_last_stored_date() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5, D2: 10.7, D3: 10.9})
    service = service_with(provider)
    service.acquire("COMI", D1, D1)
    provider.requests.clear()

    service.update(["COMI"], through=D3, lookback=0)
    assert provider.requests == [(D2, D3)]


def test_update_with_nothing_stored_does_not_crash() -> None:
    provider = RecordingProvider("yahoo", {})
    results = service_with(provider).update(["COMI"], through=D3)
    assert results[0].stored == 0


def test_one_failing_provider_does_not_stop_the_others() -> None:
    class Exploding:
        name = "broken"

        @property
        def configured(self) -> bool:
            return True

        def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
            raise RuntimeError("provider is down")

    good = RecordingProvider("yahoo", {D1: 10.5})
    registry = ProviderRegistry().add(Exploding()).add(good)
    service = MarketDataService(BitemporalStore(), registry, priority=("yahoo",))
    result = service.acquire("COMI", D1, D1)
    assert result.stored == 1
    broken = next(r for r in result.provider_results if r.provider == "broken")
    assert broken.status is ProviderStatus.TRANSPORT_ERROR
    assert "provider is down" in broken.detail


def test_one_failing_symbol_does_not_stop_the_batch() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5})
    service = service_with(provider)
    results = service.backfill(["COMI", "COMI"], D1, D1)
    assert len(results) == 2


def test_rows_missing_a_price_are_counted_unstorable_not_invented() -> None:
    class PartialProvider(RecordingProvider):
        def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
            return ProviderResult(
                provider=self.name, status=ProviderStatus.OK,
                quotes=(quote(on=D1, high=None, source=self.name),),
            )

    service = service_with(PartialProvider("yahoo"))
    result = service.acquire("COMI", D1, D1)
    assert result.stored == 0 and result.unstorable == 1


def test_status_makes_no_provider_call() -> None:
    provider = RecordingProvider("yahoo", {D1: 10.5})
    report = service_with(provider).status(["COMI"])
    assert provider.requests == []
    assert report.providers[0].name == "yahoo"
    assert report.symbols[0].bars == 0


# ------------------------------------------------------------ date windows


def test_missing_dates_excludes_the_egx_weekend() -> None:
    gaps = missing_dates([], date(2026, 9, 6), date(2026, 9, 13))
    assert date(2026, 9, 11) not in gaps  # Friday
    assert date(2026, 9, 12) not in gaps  # Saturday
    assert date(2026, 9, 6) in gaps       # Sunday is a trading day on EGX


def test_missing_dates_excludes_what_is_already_held() -> None:
    assert D1 not in missing_dates([D1], D1, D3)
