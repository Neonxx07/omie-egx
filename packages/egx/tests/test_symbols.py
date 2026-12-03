"""The symbol registry's safety properties.

The registry exists to stop two specific failures, and most of these tests
name one of them: binding the wrong instrument because a vendor answered to
a guessed format, and letting a depositary receipt stand in for its
underlying.
"""

from datetime import date

import pytest

from egxdata import symbols
from egxdata.symbols import (
    ALPHA_VANTAGE,
    EODHD,
    YAHOO,
    Security,
    TickerNotVerified,
    UnknownSecurity,
    VendorTicker,
)


def _mapping(vendor: str = EODHD, ticker: str | None = "X.Y") -> VendorTicker:
    return VendorTicker(
        vendor=vendor,
        ticker=ticker,
        verified_on=date(2026, 1, 1),
        method="test",
        evidence="test fixture",
    )


# ------------------------------------------------------- evidence is required


@pytest.mark.parametrize("method,evidence", [("", "e"), ("m", ""), ("  ", "  ")])
def test_mapping_without_method_or_evidence_is_rejected(method: str, evidence: str) -> None:
    with pytest.raises(ValueError, match="no method or evidence"):
        VendorTicker(
            vendor=EODHD,
            ticker="X.Y",
            verified_on=date(2026, 1, 1),
            method=method,
            evidence=evidence,
        )


def test_one_ticker_per_vendor_per_security() -> None:
    """Two lines on one vendor are two securities, not one with two names."""
    with pytest.raises(ValueError, match="two mappings for the same vendor"):
        Security(
            canonical="X",
            name="X",
            venue="V",
            currency="EGP",
            tickers=(_mapping(EODHD, "A"), _mapping(EODHD, "B")),
        )


# ------------------------------------------------------------- no guessing


def test_unknown_security_raises_and_offers_no_near_match() -> None:
    with pytest.raises(UnknownSecurity) as excinfo:
        symbols.get("COMMERCIAL_INTERNATIONAL_BANK")
    assert "not registered" in str(excinfo.value)


def test_require_raises_on_verified_absence_and_carries_the_evidence() -> None:
    """The failure must say who checked and what they found, so the same
    negative is not rediscovered in a month."""
    with pytest.raises(TickerNotVerified) as excinfo:
        symbols.require("COMI", ALPHA_VANTAGE)
    message = str(excinfo.value)
    assert "does not carry" in message
    assert "2026-09-20" in message
    assert "SYMBOL_SEARCH" in message


def test_require_raises_when_nothing_was_ever_recorded() -> None:
    with pytest.raises(TickerNotVerified, match="no .* mapping recorded"):
        symbols.require("COMI", "some_vendor_with_no_record")


def test_require_never_returns_a_constructed_format() -> None:
    """The borsa pattern this module rejects: build COMI.EGX, COMI.CA,
    COMI.EG and try each. Something usually answers, and on Alpha Vantage
    what answers to 'COMI' is a US commodity index fund."""
    for vendor in (ALPHA_VANTAGE, "finnhub", "quandl"):
        try:
            resolved = symbols.require("COMI", vendor)
        except TickerNotVerified:
            continue
        assert resolved == "COMI.EGX" or resolved.startswith("COMI"), resolved
        assert vendor in {m.vendor for m in symbols.get("COMI").tickers}


def test_ticker_for_returns_none_rather_than_raising() -> None:
    assert symbols.ticker_for("COMI", ALPHA_VANTAGE) is None
    assert symbols.ticker_for("COMI", "unrecorded_vendor") is None


def test_verified_absence_is_distinguishable_from_no_record() -> None:
    """Both give None from ticker_for; the record tells them apart."""
    absent = symbols.get("COMI").for_vendor(ALPHA_VANTAGE)
    assert absent is not None and absent.available is False
    assert symbols.get("COMI").for_vendor("unrecorded_vendor") is None


# ------------------------------------------ depositary receipts stay separate


def test_comi_never_resolves_to_a_depositary_line() -> None:
    """CIBEY and CBKD.LON are receipts over CIB, on other venues in USD.
    Substituting one for the EGX line is the error this separation prevents."""
    comi_tickers = {m.ticker for m in symbols.get("COMI").tickers}
    assert "CIBEY" not in comi_tickers
    assert "CBKD.LON" not in comi_tickers


def test_depositary_lines_are_registered_as_their_own_securities() -> None:
    for name in ("CIBEY", "CBKD.LON"):
        security = symbols.get(name)
        assert security.related_to == "COMI"
        assert security.currency == "USD"
        assert security.venue != "EGX"


def test_every_related_to_names_a_registered_security() -> None:
    for name in symbols.registered():
        related = symbols.get(name).related_to
        if related is not None:
            assert related in symbols.registered(), f"{name} -> {related}"
            assert related != name


def test_related_securities_do_not_share_a_venue_with_their_underlying() -> None:
    """A relation that shared a venue and currency would be an alias, and
    aliases are what let a substitution pass unnoticed."""
    for name in symbols.registered():
        security = symbols.get(name)
        if security.related_to is None:
            continue
        underlying = symbols.get(security.related_to)
        assert (security.venue, security.currency) != (underlying.venue, underlying.currency)


# ------------------------------------------------- integrity of the registry


def test_every_registered_mapping_carries_evidence() -> None:
    for name in symbols.registered():
        for mapping in symbols.get(name).tickers:
            assert mapping.method.strip(), f"{name}/{mapping.vendor}"
            assert mapping.evidence.strip(), f"{name}/{mapping.vendor}"
            assert mapping.verified_on <= date.today(), f"{name}/{mapping.vendor}"


def test_registry_is_small_and_is_not_a_universe() -> None:
    """A guard against drift. If this ever holds hundreds of names somebody
    has pasted in a listings dump, and that dump is today's survivors, it has
    become a survivorship-biased universe wearing a lookup table's clothes."""
    assert len(symbols.registered()) < 50


# ------------------------------- the scattered constants must match this table


def test_fx_module_constants_match_the_registry() -> None:
    """``fx.py`` holds the USDEGP symbols. Drift between the two would
    reintroduce exactly the 2,500x inversion the registry documents."""
    from egxdata import fx

    assert fx.YAHOO_SYMBOL == symbols.require("USDEGP", YAHOO)
    assert fx.EODHD_SYMBOL == symbols.require("USDEGP", EODHD)


def test_eodhd_composed_symbols_match_the_registry() -> None:
    """``eodhd.py`` keeps the ticker and the exchange suffix apart, because the
    request needs both. The registry stores what the vendor is actually asked
    for, which is the composition. Both are right; this asserts they agree, so
    a change to either is caught."""
    from egxdata.adapters import eodhd

    assert f"{eodhd.BENCHMARK_TICKER}.{eodhd.INDX_SUFFIX}" == symbols.require("EGX30", EODHD)
    assert f"COMI.{eodhd.EGX_SUFFIX}" == symbols.require("COMI", EODHD)


def test_research_catalog_benchmark_matches_the_registry() -> None:
    from research import catalog

    assert catalog.BENCHMARK_SYMBOL == symbols.require("EGX30", EODHD)


def test_usdegp_is_recorded_in_the_direction_numeraire_expects() -> None:
    """EGP per USD, not the reciprocal. Both are valid Yahoo symbols
    returning plausible positive numbers."""
    security = symbols.get("USDEGP")
    assert "per one US dollar" in security.name
    assert symbols.require("USDEGP", YAHOO) == "USDEGP=X"
    assert "EGPUSD" not in symbols.require("USDEGP", YAHOO)
