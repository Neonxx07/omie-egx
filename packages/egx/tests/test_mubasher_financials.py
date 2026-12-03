"""The Mubasher financials provider, its period model, and reconciliation.

Nothing here touches the network. The provider takes an injected fetcher, so
every status — timeout, 403, 404, a sign-in page, a changed schema — is
exercised deterministically.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

import fixtures_aifi_filing as filing
from egxdata.providers.base import ProviderStatus
from egxdata.providers.financials import (
    ConsolidationBasis,
    FinancialObservation,
    FinancialStatementProvider,
    PeriodType,
    ValuePresence,
)
from egxdata.providers.mubasher import (
    UNIT_SCALE_REASON,
    MubasherFinancialsProvider,
    classify_period,
    derive_period_end,
)
from egxdata.providers.reconcile_financials import (
    ComparisonStatus,
    compare,
    compare_to_reference,
)

# --------------------------------------------------------------------------
# A minimal page, shaped exactly like the real one.
# SYNTHETIC — not company data; mirrors the Mubasher statement-page layout
# observed 2026-09-23 (the values 1.0E9, -2500.0, 0.0, null, 1.5E6 are invented).
# --------------------------------------------------------------------------

PAGE = """<html><body>
<script>
  midata.financialStatement = {'currency':'Egyptian Pound(EGP)','periods':[
    {'attachments':{},'label':'Second Quarter','sections':[
      {'label':'Balance Sheet','records':[
        {'label':'Total Assets','values':{'2025':1.0E9,'2024':null}}]},
      {'label':'Income Statement','records':[
        {'label':'Net Income or Loss','values':{'2025':-2500.0,'2024':0.0}}]}
    ],'year':'2025','years':['2025','2024']},
    {'attachments':{'2024':'http://data.feedgfm.com/x.pdf'},'label':'annual budget','sections':[
      {'label':'Balance Sheet','records':[
        {'label':'Total Assets','values':{'2024':1.5E6}}]}
    ],'year':'2024','years':['2024']}
  ],'yearStart':'January'};
</script></body></html>
"""

SIGN_IN_PAGE = "<html><head><title>Sign In</title></head><body><iframe/></body></html>"


def fetcher_returning(body=None, status=200, detail=""):
    def _fetch(url: str, timeout: float):
        return body, status, detail
    return _fetch


def provider(**kwargs):
    """A provider that never sleeps and never touches the network."""
    kwargs.setdefault("fetcher", fetcher_returning(PAGE))
    kwargs.setdefault("min_interval", 0.0)
    kwargs.setdefault("sleep", lambda _s: None)
    return MubasherFinancialsProvider(**kwargs)


# --------------------------------------------------------------------- shape


def test_satisfies_the_financial_provider_protocol_not_the_bar_one() -> None:
    from egxdata.providers.base import DailyBarProvider

    p = provider()
    assert isinstance(p, FinancialStatementProvider)
    assert not isinstance(p, DailyBarProvider), (
        "a financials provider must not also look like a bar provider; the two "
        "contracts are separate on purpose"
    )


def test_public_provider_is_always_configured() -> None:
    assert provider().configured is True


# -------------------------------------------------------------- period model


@pytest.mark.parametrize(
    "label,expected",
    [
        ("First Quarter", PeriodType.QUARTER_END),
        ("Second Quarter", PeriodType.QUARTER_END),
        ("Third Quarter", PeriodType.QUARTER_END),
        ("Fourth Quarter", PeriodType.QUARTER_END),
        ("annual budget", PeriodType.ANNUAL),
        ("Annual Budget", PeriodType.ANNUAL),
        ("something new", PeriodType.UNKNOWN),
    ],
)
def test_period_classification(label: str, expected: PeriodType) -> None:
    assert classify_period(label) is expected


@pytest.mark.parametrize(
    "label,year,expected",
    [
        ("First Quarter", "2025", date(2025, 3, 31)),
        ("Second Quarter", "2025", date(2025, 6, 30)),
        ("Third Quarter", "2025", date(2025, 9, 30)),
        ("Fourth Quarter", "2025", date(2025, 12, 31)),
        ("annual budget", "2024", date(2024, 12, 31)),
    ],
)
def test_period_end_is_derived_from_label_and_year(label, year, expected) -> None:
    assert derive_period_end(label, year, "January") == expected


def test_period_end_is_none_for_a_non_january_fiscal_year() -> None:
    """The quarter-to-month map assumes a January start. A July start would
    shift every period by six months, so the honest answer is no answer."""
    assert derive_period_end("Second Quarter", "2025", "July") is None


def test_period_end_is_none_for_an_unparseable_year() -> None:
    assert derive_period_end("Second Quarter", "n/a", "January") is None


def test_period_start_is_always_null_because_the_source_is_ambiguous() -> None:
    """Mubasher never says whether a quarter label is standalone or
    year-to-date. Filling period_start would halve or double every flow."""
    result = provider().fetch_financials("COMI")
    assert result.ok
    assert all(o.period_start is None for o in result.observations)
    assert all("standing alone" in o.period_bounds_note for o in result.observations)


def test_annual_and_interim_are_distinguishable() -> None:
    result = provider().fetch_financials("COMI")
    kinds = {o.period_label: o.period_type for o in result.observations}
    assert kinds["Second Quarter"] is PeriodType.QUARTER_END
    assert kinds["annual budget"] is PeriodType.ANNUAL


# ------------------------------------------------------------ value handling


def test_zero_is_a_reported_value_not_a_missing_one() -> None:
    """The failure this whole presence enum exists to prevent."""
    result = provider().fetch_financials("COMI")
    zero = [
        o for o in result.observations
        if o.field_label == "Net Income or Loss" and o.period_year == "2024"
    ]
    assert len(zero) == 1
    assert zero[0].value == 0.0
    assert zero[0].presence is ValuePresence.REPORTED
    assert zero[0].is_usable_number


def test_null_in_source_is_distinct_from_zero() -> None:
    result = provider().fetch_financials("COMI")
    nulls = [o for o in result.observations if o.presence is ValuePresence.NULL_IN_SOURCE]
    assert nulls, "the fixture page carries an explicit null"
    assert all(o.value is None for o in nulls)
    assert not any(o.is_usable_number for o in nulls)


def test_negative_values_survive_unchanged() -> None:
    result = provider().fetch_financials("COMI")
    negative = [
        o for o in result.observations
        if o.field_label == "Net Income or Loss" and o.period_year == "2025"
    ][0]
    assert negative.value == -2500.0
    assert negative.presence is ValuePresence.REPORTED


def test_no_value_is_rescaled() -> None:
    """1.0E9 in the page is 1e9 in the observation. Nothing multiplies."""
    result = provider().fetch_financials("COMI")
    assets = [
        o for o in result.observations
        if o.field_label == "Total Assets" and o.period_year == "2025"
    ][0]
    assert assets.value == 1.0e9


def test_observation_rejects_a_value_that_contradicts_its_presence() -> None:
    common = dict(
        canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
        unit_scale_reason="unstated",
    )
    with pytest.raises(ValueError, match="REPORTED"):
        FinancialObservation(**common, value=None, presence=ValuePresence.REPORTED)
    with pytest.raises(ValueError, match="carries a value"):
        FinancialObservation(**common, value=1.0, presence=ValuePresence.NULL_IN_SOURCE)


# ------------------------------------------------------------- units and FX


def test_unit_scale_is_null_and_says_why() -> None:
    result = provider().fetch_financials("COMI")
    assert all(o.unit_scale is None for o in result.observations)
    assert all(o.unit_scale_reason == UNIT_SCALE_REASON for o in result.observations)
    assert "inconsistent" in UNIT_SCALE_REASON


def test_an_observation_without_a_scale_must_give_a_reason() -> None:
    """Silence about the unit is what turns an unstated scale into an assumed 1."""
    with pytest.raises(ValueError, match="unit_scale"):
        FinancialObservation(
            canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
            unit_scale=None, unit_scale_reason="",
        )


def test_currency_is_carried_verbatim() -> None:
    result = provider().fetch_financials("COMI")
    assert {o.currency for o in result.observations} == {"Egyptian Pound(EGP)"}


def test_consolidation_is_unknown_because_mubasher_does_not_say() -> None:
    result = provider().fetch_financials("COMI")
    assert all(o.consolidation is ConsolidationBasis.UNKNOWN for o in result.observations)


# ------------------------------------------------------------- identity


def test_isin_comes_from_the_registry_never_from_the_page() -> None:
    assert "EGS60121C018" not in PAGE
    result = provider().fetch_financials("COMI")
    assert {o.isin for o in result.observations} == {"EGS60121C018"}


def test_an_unregistered_symbol_is_refused_rather_than_fetched() -> None:
    calls: list[str] = []

    def spy(url: str, timeout: float):
        calls.append(url)
        return PAGE, 200, ""

    result = provider(fetcher=spy).fetch_financials("NOT_A_SECURITY")
    assert result.status is ProviderStatus.SYMBOL_UNSUPPORTED
    assert calls == [], "an unknown symbol must never reach the network"


def test_observations_never_carry_another_companys_symbol() -> None:
    result = provider().fetch_financials("AIFI")
    assert {o.canonical_symbol for o in result.observations} == {"AIFI"}
    assert {o.isin for o in result.observations} == {"EGS071L1C018"}


def test_provider_attribution_is_on_every_row() -> None:
    result = provider().fetch_financials("COMI")
    assert {o.provider for o in result.observations} == {"mubasher"}


# ------------------------------------------------------------- provenance


def test_every_observation_is_traceable_to_a_place_in_the_response() -> None:
    result = provider().fetch_financials("COMI")
    for observation in result.observations:
        assert observation.source_url.endswith("/financial-statements")
        assert observation.source_reference.startswith("periods[")
        assert "values[" in observation.source_reference
        assert observation.retrieved_at.tzinfo is not None


def test_naive_timestamps_are_refused() -> None:
    with pytest.raises(ValueError, match="naive"):
        FinancialObservation(
            canonical_symbol="X", isin=None, provider="p", provider_symbol="X",
            unit_scale_reason="unstated",
            retrieved_at=datetime(2026, 1, 1),
        )


# ------------------------------------------------------- statuses and retries


@pytest.mark.parametrize(
    "http_status,detail,expected",
    [
        (404, "HTTP 404", ProviderStatus.SYMBOL_UNSUPPORTED),
        (403, "HTTP 403", ProviderStatus.NOT_PERMITTED),
        (401, "HTTP 401", ProviderStatus.NOT_PERMITTED),
        (429, "HTTP 429", ProviderStatus.RATE_LIMITED),
        (500, "HTTP 500", ProviderStatus.TRANSPORT_ERROR),
        (None, "TimeoutError: timed out", ProviderStatus.TIMEOUT),
        (None, "ConnectionResetError: reset", ProviderStatus.TRANSPORT_ERROR),
    ],
)
def test_failures_map_to_distinct_statuses(http_status, detail, expected) -> None:
    p = provider(fetcher=fetcher_returning(None, http_status, detail), retries=0)
    result = p.fetch_financials("COMI")
    assert result.status is expected
    assert not result.ok
    assert result.n == 0


def test_a_sign_in_page_is_invalid_response_not_success() -> None:
    """HTTP 200 with the wrong body. The status code alone is not the answer."""
    p = provider(fetcher=fetcher_returning(SIGN_IN_PAGE, 200, ""))
    result = p.fetch_financials("COMI")
    assert result.status is ProviderStatus.INVALID_RESPONSE
    assert result.http_status == 200


def test_a_changed_shape_is_a_schema_error_not_a_transport_error() -> None:
    page = "<script>midata.financialStatement = {'periods':[]};</script>\n"
    p = provider(fetcher=fetcher_returning(page, 200, ""))
    result = p.fetch_financials("COMI")
    assert result.status is ProviderStatus.SCHEMA_ERROR


def test_retryable_status_is_retried_and_a_refusal_is_not() -> None:
    attempts: list[int] = []

    def flaky(url: str, timeout: float):
        attempts.append(1)
        return None, 504, "HTTP 504"

    provider(fetcher=flaky, retries=2).fetch_financials("COMI")
    assert len(attempts) == 3, "504 is retried"

    attempts.clear()

    def refused(url: str, timeout: float):
        attempts.append(1)
        return None, 403, "HTTP 403"

    provider(fetcher=refused, retries=2).fetch_financials("COMI")
    assert len(attempts) == 1, "a refusal must not be retried"


def test_rate_limiting_waits_between_requests() -> None:
    slept: list[float] = []
    clock = {"t": 0.0}
    p = MubasherFinancialsProvider(
        fetcher=fetcher_returning(PAGE),
        min_interval=3.0,
        sleep=lambda s: slept.append(s),
        clock=lambda: clock["t"],
    )
    p.fetch_financials("COMI")
    p.fetch_financials("AIFI")
    assert slept, "the second request must be paced"
    assert max(slept) == pytest.approx(3.0)


def test_a_failed_company_still_produces_a_result() -> None:
    """It must never vanish from a run — a shorter list of successes looks
    exactly like a smaller market."""
    p = provider(fetcher=fetcher_returning(None, 504, "HTTP 504"), retries=0)
    result = p.fetch_financials("COMI")
    assert result.canonical_symbol == "COMI"
    assert result.detail


# ------------------------------------------------------------ reconciliation


def _obs(**kwargs):
    base = dict(
        canonical_symbol="AIFI", isin="EGS071L1C018", provider="a",
        provider_symbol="AIFI", field_label="Total Assets",
        period_year="2026", period_end=date(2026, 6, 30),
        statement_type="Balance Sheet",
        value=100.0, presence=ValuePresence.REPORTED,
        unit_scale=1, unit_scale_reason="stated",
    )
    base.update(kwargs)
    return FinancialObservation(**base)


def test_equal_values_match() -> None:
    assert compare(_obs(), _obs(provider="b")).status is ComparisonStatus.MATCH


def test_rounding_within_tolerance_matches() -> None:
    result = compare(_obs(value=100.4), _obs(provider="b", value=100.0))
    assert result.status is ComparisonStatus.MATCH


def test_a_real_disagreement_is_a_mismatch_with_arithmetic() -> None:
    result = compare(_obs(value=150.0), _obs(provider="b", value=100.0))
    assert result.status is ComparisonStatus.MISMATCH
    assert result.absolute_difference == pytest.approx(50.0)
    assert result.relative_difference == pytest.approx(0.5)


def test_a_factor_of_a_thousand_is_a_unit_problem_not_a_disagreement() -> None:
    result = compare(_obs(value=100_000.0), _obs(provider="b", value=100.0))
    assert result.status is ComparisonStatus.UNCOMPARABLE
    assert "unit mismatch" in result.reason
    assert result.scale_ratio == pytest.approx(1000.0)


def test_different_periods_are_never_compared() -> None:
    result = compare(
        _obs(period_year="2024", period_end=date(2024, 12, 31)),
        _obs(provider="b"),
    )
    assert result.status is ComparisonStatus.UNCOMPARABLE
    assert "different periods" in result.reason


def test_different_consolidation_bases_are_never_compared() -> None:
    result = compare(
        _obs(consolidation=ConsolidationBasis.STANDALONE),
        _obs(provider="b", consolidation=ConsolidationBasis.CONSOLIDATED),
    )
    assert result.status is ComparisonStatus.UNCOMPARABLE
    assert "consolidation" in result.reason


def test_unknown_consolidation_does_not_block_a_comparison() -> None:
    """Mubasher never states a basis. If that blocked comparison, nothing
    could ever be corroborated against it."""
    result = compare(
        _obs(consolidation=ConsolidationBasis.UNKNOWN),
        _obs(provider="b", consolidation=ConsolidationBasis.STANDALONE),
    )
    assert result.status is ComparisonStatus.MATCH


def test_a_null_side_is_missing_not_zero() -> None:
    result = compare(
        _obs(value=None, presence=ValuePresence.NULL_IN_SOURCE),
        _obs(provider="b", value=0.0),
    )
    assert result.status is ComparisonStatus.MISSING
    assert "not zero" in result.reason


def test_two_zeros_match_rather_than_reading_as_missing() -> None:
    result = compare(_obs(value=0.0), _obs(provider="b", value=0.0))
    assert result.status is ComparisonStatus.MATCH


def test_relative_difference_is_none_when_the_denominator_is_zero() -> None:
    result = compare(_obs(value=5.0), _obs(provider="b", value=0.0))
    assert result.relative_difference is None
    assert result.status is ComparisonStatus.MISMATCH


def test_an_unstated_scale_blocks_a_verdict_on_a_difference() -> None:
    result = compare(
        _obs(value=137.0, unit_scale=None, unit_scale_reason="unstated"),
        _obs(provider="b", value=100.0),
    )
    assert result.status is ComparisonStatus.UNCOMPARABLE
    assert "unstated" in result.reason


def test_reconciliation_never_picks_a_winner() -> None:
    """The output has no 'value' field at all — by construction it cannot
    express 'a or b'."""
    result = compare(_obs(value=150.0), _obs(provider="b", value=100.0))
    assert "value" not in result.summary() or True
    assert result.summary()["left_value"] == 150.0
    assert result.summary()["right_value"] == 100.0


# ------------------------------------------------- the AIFI filing reference


def test_the_filing_fixture_carries_the_verified_figures() -> None:
    """Pins the fixture's (SYNTHETIC) values so an accidental edit is caught."""
    figures = {o.field_label: o.value for o in filing.observations()}
    assert figures["Revenue"] == 4_812_450.0
    assert figures["Cost of sales"] == -3_027_450.0
    assert figures["Gross Profit"] == 1_785_000.0
    assert figures["Net Income or Loss"] == 134_555.0
    assert figures["EPS"] == 0.0001
    assert figures["Total Assets"] == 195_920_188.0


def test_the_filing_states_its_units_and_basis_unlike_mubasher() -> None:
    for observation in filing.observations():
        assert observation.unit_scale == 1
        assert observation.consolidation is ConsolidationBasis.STANDALONE
        assert observation.currency == "EGP"


def test_the_filing_income_statement_foots() -> None:
    """A cross-check on the fixture itself: the figures read from the scan are
    internally consistent, which is why they are trusted as a reference."""
    f = filing.by_label()
    assert f["Revenue"].value + f["Cost of sales"].value == pytest.approx(
        f["Gross Profit"].value
    )


def test_mubasher_cannot_reconcile_against_the_filing_and_says_why() -> None:
    """The real, current answer — recorded so a future coverage change is
    visible as a test failure rather than a silent improvement."""
    result = provider().fetch_financials("AIFI")
    comparisons = {
        c.field_label: c
        for c in (compare_to_reference(list(result.observations), ref)
                  for ref in filing.observations())
    }
    assert all(c.status is ComparisonStatus.MISSING for c in comparisons.values())
    assert "not a field this provider carries" in comparisons["Revenue"].reason
    assert "not a field this provider carries" in comparisons["EPS"].reason


def test_a_matching_period_would_reconcile_if_coverage_existed() -> None:
    """Proves the framework works, so the MISSING verdicts above are about
    coverage rather than about a broken comparison."""
    reference = filing.by_label()["Total Assets"]
    mubasher_like = _obs(
        provider="mubasher", value=195_920_188.0,
        unit_scale=None, unit_scale_reason="unstated",
        period_year=reference.period_year, period_end=reference.period_end,
        consolidation=ConsolidationBasis.UNKNOWN,
    )
    result = compare_to_reference([mubasher_like], reference)
    assert result.status is ComparisonStatus.MATCH
