"""The `GetCompanyList` parser's contract.

**Every payload in this file is synthetic**, hand-written to exercise a
shape. None is a captured EGX response: the host resets non-browser clients,
so no real response has been obtained, and inventing one and calling it real
would be exactly the fabrication the project forbids. The shapes are taken
from the ASMX `ScriptService` conventions the operation is built on, not from
observed EGX output.

The point of most of these tests is that the parser **refuses to interpret**.
Extracting strings is safe; deciding that the second field is a ticker is not,
and that decision is gated on evidence a person supplies.
"""

from datetime import date
from pathlib import Path

import pytest

from egxdata.webservice import (
    EGX_WEBSERVICE,
    OPERATION,
    CompanyListEntry,
    FieldLayout,
    MalformedResponse,
    UnconfirmedLayout,
    analyse,
    parse_company_list,
    to_companies,
)

NAMESPACED = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<ArrayOfString xmlns="http://tempuri.org/">'
    "<string>Commercial International Bank|COMI</string>"
    "<string>Talaat Moustafa Group|TMGH</string>"
    "</ArrayOfString>"
)

BARE = (
    "<ArrayOfString>"
    "<string>Commercial International Bank|COMI</string>"
    "<string>Talaat Moustafa Group|TMGH</string>"
    "</ArrayOfString>"
)

JSON_ENVELOPE = '{"d":["Commercial International Bank|COMI","Talaat Moustafa Group|TMGH"]}'


def _layout(**kwargs: object) -> FieldLayout:
    defaults = dict(
        delimiter="|",
        fields=("name", "ticker"),
        confirmed_by="synthetic fixture, for tests only",
        confirmed_on=date(2026, 9, 20),
    )
    defaults.update(kwargs)
    return FieldLayout(**defaults)  # type: ignore[arg-type]


# -------------------------------------------------------------------- parsing


@pytest.mark.parametrize("payload", [NAMESPACED, BARE, JSON_ENVELOPE])
def test_parses_every_shape_asmx_emits(payload: str) -> None:
    entries = parse_company_list(payload)
    assert [e.raw for e in entries] == [
        "Commercial International Bank|COMI",
        "Talaat Moustafa Group|TMGH",
    ]
    assert [e.index for e in entries] == [0, 1]


def test_namespace_is_not_hardcoded() -> None:
    """ASMX defaults to tempuri.org, but a deployment may set its own. The
    local name is the stable part."""
    payload = NAMESPACED.replace("http://tempuri.org/", "https://www.egx.com.eg/")
    assert len(parse_company_list(payload)) == 2


def test_bytes_with_a_bom_are_accepted() -> None:
    assert len(parse_company_list(NAMESPACED.encode("utf-8-sig"))) == 2


@pytest.mark.parametrize(
    "payload,match",
    [
        ("", "empty payload"),
        ("   ", "empty payload"),
        ("not xml at all", "not XML and not JSON"),
        ("{bad json", "not JSON"),
        ('{"x": []}', "no 'd' member"),
        ('{"d": 5}', "expected a list"),
        ("<ArrayOfString></ArrayOfString>", "no <string> elements"),
        ("<html><body>blocked</body></html>", "no <string> elements"),
    ],
)
def test_unrecognised_payloads_raise_rather_than_returning_empty(
    payload: str, match: str
) -> None:
    """An empty result and an unparsed payload must not look alike.

    The WAF returns an HTML error page to some clients; parsing that to an
    empty list would read as "EGX lists no companies".
    """
    with pytest.raises(MalformedResponse, match=match):
        parse_company_list(payload)


# ------------------------------------------------------------------ analysing


def test_analyse_reports_structure_without_interpreting_it() -> None:
    report = analyse(parse_company_list(NAMESPACED))
    assert report.n_entries == 2
    assert report.delimiter_counts == {"|": 2}
    assert report.consistent_delimiters == ("|",)
    assert report.n_latin == 2 and report.n_arabic == 0
    # Nothing in the report names a field.
    assert "ticker" not in str(report.summary())


def test_a_delimiter_present_in_only_some_rows_is_not_consistent() -> None:
    """Punctuation inside a company name must not be proposed as a layout."""
    payload = (
        "<ArrayOfString>"
        "<string>Alpha, Beta and Gamma|AAA</string>"
        "<string>Delta|BBB</string>"
        "</ArrayOfString>"
    )
    report = analyse(parse_company_list(payload))
    assert "|" in report.consistent_delimiters
    assert "," not in report.consistent_delimiters


def test_duplicates_are_reported() -> None:
    payload = (
        "<ArrayOfString>"
        "<string>Same|AAA</string><string>Same|AAA</string><string>Other|BBB</string>"
        "</ArrayOfString>"
    )
    report = analyse(parse_company_list(payload))
    assert report.has_duplicates
    assert report.duplicates == ("Same|AAA",)
    assert report.n_entries == 3 and report.n_unique == 2


def test_arabic_latin_and_mixed_entries_are_counted_separately() -> None:
    payload = (
        "<ArrayOfString>"
        "<string>البنك التجاري الدولي</string>"
        "<string>Commercial International Bank</string>"
        "<string>البنك التجاري الدولي (CIB)</string>"
        "</ArrayOfString>"
    )
    report = analyse(parse_company_list(payload))
    assert (report.n_arabic, report.n_latin, report.n_mixed) == (1, 1, 1)


# --------------------------------------------------- layouts require evidence


@pytest.mark.parametrize("confirmed_by", ["", "   "])
def test_layout_without_confirmation_is_rejected(confirmed_by: str) -> None:
    with pytest.raises(UnconfirmedLayout, match="needs confirmed_by"):
        _layout(confirmed_by=confirmed_by)


def test_layout_rejects_field_names_nobody_has_established() -> None:
    with pytest.raises(UnconfirmedLayout, match="unknown field"):
        _layout(fields=("name", "probably_the_ticker"))


def test_layout_without_a_ticker_field_is_rejected() -> None:
    """A layout that produces no ticker produces no security."""
    with pytest.raises(UnconfirmedLayout, match="no 'ticker' field"):
        _layout(fields=("name", "ignore"))


def test_ignore_may_repeat_but_real_fields_may_not() -> None:
    _layout(fields=("ignore", "ticker", "ignore"))  # fine
    with pytest.raises(UnconfirmedLayout, match="once"):
        _layout(fields=("ticker", "ticker"))


# -------------------------------------------------------------------- mapping


def test_mapping_requires_a_layout_and_then_produces_securities() -> None:
    entries = parse_company_list(NAMESPACED)
    mapped, rejected = to_companies(entries, _layout())
    assert rejected == ()
    assert [m.ticker for m in mapped] == ["COMI", "TMGH"]
    assert mapped[0].name == "Commercial International Bank"


def test_rows_that_do_not_fit_are_returned_not_dropped_or_raised_on() -> None:
    """Three bad rows in two hundred is a finding. Dropping them hides it;
    raising loses the other 197."""
    payload = (
        "<ArrayOfString>"
        "<string>Good|AAA</string>"
        "<string>NoDelimiterHere</string>"
        "<string>Too|Many|Fields</string>"
        "<string>Blank|</string>"
        "</ArrayOfString>"
    )
    mapped, rejected = to_companies(parse_company_list(payload), _layout())
    assert [m.ticker for m in mapped] == ["AAA"]
    assert [r.raw for r in rejected] == ["NoDelimiterHere", "Too|Many|Fields", "Blank|"]


def test_security_carries_the_operation_as_evidence() -> None:
    mapped, _ = to_companies(parse_company_list(NAMESPACED), _layout())
    security = mapped[0].to_security(
        verified_on=date(2026, 9, 20), confirmed_by="synthetic fixture"
    )
    assert security.canonical == "COMI"
    assert security.venue == "EGX" and security.currency == "EGP"
    mapping = security.for_vendor(EGX_WEBSERVICE)
    assert mapping is not None and mapping.ticker == "COMI"
    assert OPERATION in mapping.method
    assert "Commercial International Bank|COMI" in mapping.evidence


def test_a_discovered_security_does_not_assert_listing_status() -> None:
    """Autocomplete membership is not listing membership. If this note is
    ever dropped, the registry becomes a survivor-only universe by
    implication."""
    mapped, _ = to_companies(parse_company_list(NAMESPACED), _layout())
    security = mapped[0].to_security(date(2026, 9, 20), "synthetic fixture")
    assert "not asserted" in security.note
    assert "listed on any date" in security.note


# ----------------------------------------------------------- no network, ever


def test_module_contains_no_http_client() -> None:
    """An architectural guarantee, asserted rather than trusted.

    A fetch function here would be one import from a scheduled job, which is
    what the WAF refuses and what ADR 0026's terms prohibit. The module's
    value depends on it staying a parser.
    """
    source = (Path(__file__).parent.parent / "src/egxdata/webservice.py").read_text()
    for forbidden in ("import requests", "import urllib", "import httpx", "urlopen", "http.client"):
        assert forbidden not in source, f"{forbidden!r} appeared in webservice.py"
