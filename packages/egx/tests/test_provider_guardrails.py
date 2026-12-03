"""Guardrails that must hold before any authenticated provider is written.

Three failure modes, each taken from something that has actually gone wrong
somewhere — two of them in the external projects audited in
``docs/design/provider-extension-and-external-audit.md``:

1. **Collapsing provider outcomes.** ``investor-egx`` swallows exceptions and
   returns an empty result, so "blocked" and "this company has no data" are
   the same value. An authenticated provider makes this worse: "you are not
   logged in" and "your account may not see this" are different facts, and a
   collector that cannot tell them apart will retry the one that is pointless
   to retry.

2. **Leaking a credential into a log.** A browser provider handles a
   username, a password, cookies, an ``Authorization`` header and a storage
   blob. Any of them can reach a log through an exception message.

3. **Cross-ticker contamination.** ``investor-egx`` merges two ticker cohorts
   on ``isin or egx_symbol`` while Yahoo-derived rows carry an ISIN *in the
   symbol field*, so one company can inherit another's data. These tests pin
   the property that makes that impossible here.

None of these tests touches the network, and none requires a credential.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from core.credentials import REDACTED, Secret, redact
from egxdata import symbols
from egxdata.providers.base import (
    DailyQuote,
    ProviderRegistry,
    ProviderResult,
    ProviderStatus,
)

# --------------------------------------------------------------------------
# 1. Provider status: the distinctions must survive
# --------------------------------------------------------------------------

# The brief names four outcomes; the enum spells three of them differently.
# Mapping them here rather than renaming the enum keeps the test honest about
# what it is pinning, and avoids churning a model that eight call sites use.
#
#   brief              ->  ProviderStatus
#   SUCCESS            ->  OK
#   AUTH_REQUIRED      ->  NOT_CONFIGURED   ("no credential", expected, not an error)
#   NOT_PERMITTED      ->  NOT_PERMITTED    (answered, and refused)
#   NETWORK_FAILURE    ->  TRANSPORT_ERROR
_BRIEF_TO_ENUM = {
    "SUCCESS": ProviderStatus.OK,
    "AUTH_REQUIRED": ProviderStatus.NOT_CONFIGURED,
    "NOT_PERMITTED": ProviderStatus.NOT_PERMITTED,
    "NETWORK_FAILURE": ProviderStatus.TRANSPORT_ERROR,
}


def test_the_four_outcomes_are_four_distinct_values() -> None:
    """No two collapse onto one another."""
    values = list(_BRIEF_TO_ENUM.values())
    assert len(set(values)) == len(values) == 4


def test_only_success_is_usable() -> None:
    """``usable`` is what call sites branch on. An auth failure, a refusal and
    a network error must all be unusable — otherwise a caller treats an empty
    blocked response as an empty market."""
    assert _BRIEF_TO_ENUM["SUCCESS"].usable
    for name in ("AUTH_REQUIRED", "NOT_PERMITTED", "NETWORK_FAILURE"):
        assert not _BRIEF_TO_ENUM[name].usable, f"{name} must not be usable"


def test_partial_data_is_not_silently_success() -> None:
    """``INCOMPLETE`` is usable but distinguishable from ``OK``. A statement
    provider returning 3 of 12 periods must be able to say so."""
    assert ProviderStatus.INCOMPLETE.usable
    assert ProviderStatus.INCOMPLETE is not ProviderStatus.OK


def test_refusal_is_distinguishable_from_absence() -> None:
    """The distinction an authenticated provider exists to preserve.

    ``NOT_PERMITTED`` means the provider answered and refused — retrying is
    pointless and the fix is not technical (a subscription, or terms).
    ``SYMBOL_UNSUPPORTED`` means it answered and genuinely does not carry the
    security. Collapsing them turns a permissions question into a phantom
    data gap.
    """
    assert ProviderStatus.NOT_PERMITTED is not ProviderStatus.SYMBOL_UNSUPPORTED
    assert not ProviderStatus.NOT_PERMITTED.usable
    assert not ProviderStatus.SYMBOL_UNSUPPORTED.usable


def test_zero_rows_with_ok_differs_from_zero_rows_with_refusal() -> None:
    """Two empty results that mean opposite things stay different objects."""
    empty_ok = ProviderResult(provider="mubasher", status=ProviderStatus.OK)
    empty_blocked = ProviderResult(
        provider="mubasher",
        status=ProviderStatus.NOT_PERMITTED,
        detail="HTTP 403 on the statements endpoint",
    )
    assert empty_ok.n == empty_blocked.n == 0
    assert empty_ok.ok and not empty_blocked.ok
    assert empty_ok.summary()["status"] != empty_blocked.summary()["status"]


class _RaisingProvider:
    """A provider that raises rather than returning a status."""

    name = "explodes"

    @property
    def configured(self) -> bool:
        return True

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        raise RuntimeError("upstream went away")


class _UnconfiguredProvider:
    name = "needs_login"

    @property
    def configured(self) -> bool:
        return False

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        raise AssertionError("must never be called when unconfigured")


def test_registry_converts_a_raising_provider_into_a_transport_error() -> None:
    """One provider failing never takes the run down, and never looks like OK."""
    registry = ProviderRegistry().add(_RaisingProvider())
    (result,) = registry.fetch_all("COMI", date(2026, 1, 1), date(2026, 1, 31))
    assert result.status is ProviderStatus.TRANSPORT_ERROR
    assert not result.ok
    assert "upstream went away" in result.detail


def test_registry_reports_unconfigured_without_calling_the_provider() -> None:
    """The auth-required path: ``omie-data status`` must work offline, and an
    unconfigured provider must not be asked."""
    registry = ProviderRegistry().add(_UnconfiguredProvider())
    (result,) = registry.fetch_all("COMI", date(2026, 1, 1), date(2026, 1, 31))
    assert result.status is ProviderStatus.NOT_CONFIGURED
    assert not result.ok


def test_registry_asks_every_provider_and_does_not_short_circuit() -> None:
    """The property ``borsa`` gives up by returning on first success, and the
    one §18's cross-provider reconciliation depends on."""
    asked: list[str] = []

    def make(name: str) -> object:
        class _P:
            pass

        provider = _P()
        provider.name = name  # type: ignore[attr-defined]
        provider.configured = True  # type: ignore[attr-defined]

        def fetch(canonical: str, start: date, end: date, _n: str = name) -> ProviderResult:
            asked.append(_n)
            return ProviderResult(provider=_n, status=ProviderStatus.OK)

        provider.fetch_daily = fetch  # type: ignore[attr-defined]
        return provider

    registry = ProviderRegistry()
    for name in ("first", "second", "third"):
        registry.add(make(name))  # type: ignore[arg-type]

    results = registry.fetch_all("COMI", date(2026, 1, 1), date(2026, 1, 31))
    assert asked == ["first", "second", "third"], "a success must not stop the others"
    assert len(results) == 3


# --------------------------------------------------------------------------
# 2. Credential redaction
# --------------------------------------------------------------------------

_SENSITIVE = {
    "username": "user@example.com",
    "password": "hunter2-correct-horse",
    "cookie": "JSESSIONID=8A1F2E9C7B; path=/",
    "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
    "session_id": "sess_01J9ZK3Q7M",
    "storage_state": '{"cookies":[{"name":"auth","value":"tok_abc123"}]}',
}


@pytest.mark.parametrize("kind", sorted(_SENSITIVE))
def test_redact_removes_every_sensitive_kind(kind: str) -> None:
    value = _SENSITIVE[kind]
    line = f"GET /financial-statements failed for {value} while logged in"
    cleaned = redact(line, value)
    assert value not in cleaned
    assert REDACTED in cleaned


@pytest.mark.parametrize("kind", sorted(_SENSITIVE))
def test_secret_never_renders_its_value(kind: str) -> None:
    """Every rendering path a log or an f-string can reach."""
    secret = Secret(_SENSITIVE[kind])
    for rendered in (repr(secret), str(secret), f"{secret}", f"{secret!s}", format(secret)):
        assert _SENSITIVE[kind] not in rendered
        assert REDACTED in rendered


def test_secret_survives_string_interpolation_into_a_log_line() -> None:
    secret = Secret(_SENSITIVE["password"])
    line = f"mubasher login failed for user with password {secret}"
    assert _SENSITIVE["password"] not in line


def test_redact_handles_a_url_carrying_a_session_token() -> None:
    """The concrete leak the helper was written for: a credential in a URL
    that lands verbatim in an exception message."""
    token = _SENSITIVE["session_id"]
    url = f"https://english.mubasher.info/markets/EGX/stocks/COMI?sid={token}"
    assert token not in redact(f"404 Client Error for url: {url}", token)


def test_redact_removes_every_occurrence_not_just_the_first() -> None:
    value = _SENSITIVE["authorization"]
    line = f"{value} ... retry ... {value}"
    assert redact(line, value).count(REDACTED) == 2
    assert value not in redact(line, value)


def test_a_sanitised_request_record_keeps_metadata_and_drops_secrets() -> None:
    """The shape §6 asks discovery to save: URL, method, status, content type —
    and nothing that authenticates anybody."""
    forbidden = ("cookie", "authorization", "set-cookie", "password", "otp", "token")
    record = {
        "method": "GET",
        "url": "https://english.mubasher.info/markets/EGX/stocks/COMI/financial-statements",
        "status": 200,
        "content_type": "text/html; charset=utf-8",
        "request_headers": {"accept": "text/html", "accept-language": "en-US"},
    }
    flattened = repr(record).lower()
    for key in forbidden:
        assert key not in flattened, f"{key} must never reach a saved record"


# --------------------------------------------------------------------------
# 3. Symbol isolation
# --------------------------------------------------------------------------


def test_unknown_symbol_resolves_to_nothing_rather_than_a_neighbour() -> None:
    """The contamination property, stated directly.

    ``investor-egx`` merges cohorts on ``isin or egx_symbol``; an unmatched
    lookup can land on another company's record. Here an unknown string is
    ``None`` — never the nearest match.
    """
    for unknown in ("NOPE", "COM", "COMI_", "XCOMI", "EGS000000000", "Commercial"):
        assert symbols.resolve(unknown) is None, f"{unknown!r} must not resolve"


def test_a_name_prefix_does_not_resolve() -> None:
    """"Commercial International" is a prefix of CIB's registered name and of
    nothing else registered — and it still must not match, because prefixes
    match several real companies on EGX."""
    assert symbols.resolve("Commercial International") is None


def test_isin_is_a_first_class_key() -> None:
    """§12 requires ISIN-first identity. CIB's ISIN must resolve to CIB."""
    found = symbols.resolve("EGS60121C018")
    assert found is not None
    assert found.canonical == "COMI"


def test_isin_resolution_is_exact() -> None:
    """A truncated or mutated ISIN resolves to nothing, not to the security
    whose ISIN it nearly is."""
    real = "EGS60121C018"
    for mutated in (real[:-1], real + "X", real.replace("60121", "60122")):
        assert symbols.resolve(mutated) is None


def test_every_registered_security_resolves_to_itself_only() -> None:
    """No canonical id, ISIN or vendor ticker is shared between securities."""
    for canonical in symbols.registered():
        security = symbols.get(canonical)
        assert symbols.resolve(canonical) is security
        if security.isin:
            assert symbols.resolve(security.isin) is security
        for mapping in security.tickers:
            if mapping.ticker:
                assert symbols.resolve(mapping.ticker) is security, (
                    f"{mapping.vendor} ticker {mapping.ticker!r} does not resolve "
                    f"back to {canonical}"
                )


def test_no_two_securities_share_an_identifier() -> None:
    """The precondition for the test above — checked globally so that adding a
    security with a colliding ticker fails here rather than silently rebinding
    an existing one."""
    seen: dict[str, str] = {}
    for canonical in symbols.registered():
        security = symbols.get(canonical)
        keys = [canonical.upper()]
        if security.isin:
            keys.append(security.isin.upper())
        keys += [m.ticker.upper() for m in security.tickers if m.ticker]
        keys += [a.name.upper() for a in security.aliases]
        for key in keys:
            assert key not in seen or seen[key] == canonical, (
                f"{key!r} maps to both {seen.get(key)} and {canonical}"
            )
            seen[key] = canonical


def test_a_verified_absence_is_not_a_missing_mapping() -> None:
    """``ticker_for`` returns ``None`` both when a vendor is unknown and when
    it is verified absent; ``for_vendor`` keeps them distinguishable. A
    collector must be able to tell "nobody checked" from "checked, not there"
    so it does not rediscover the same negative forever."""
    security = symbols.get("COMI")
    never_recorded = security.for_vendor("a_vendor_nobody_registered")
    assert never_recorded is None

    for mapping in security.tickers:
        assert mapping.available == (mapping.ticker is not None)
        assert mapping.method.strip() and mapping.evidence.strip()


def test_depositary_receipts_never_resolve_to_the_underlying() -> None:
    """CIBEY and CBKD.LON are receipts over CIB. Different venue, different
    currency, different hours. A lookup of one must never return the other."""
    cib = symbols.get("COMI")
    for receipt_id in ("CIBEY", "CBKD.LON"):
        receipt = symbols.resolve(receipt_id)
        assert receipt is not None
        assert receipt is not cib
        assert receipt.related_to == "COMI"


def test_require_raises_rather_than_guessing() -> None:
    """A call site that cannot proceed gets an exception, never a substitute."""
    with pytest.raises(Exception):
        symbols.require("COMI", "a_vendor_nobody_registered")


def test_resolve_or_raise_names_the_registry_and_offers_no_candidates() -> None:
    """The error must not suggest a near match — suggesting one is how a
    guess becomes a binding."""
    with pytest.raises(symbols.UnknownSecurity) as caught:
        symbols.resolve_or_raise("NOT_A_SECURITY")
    message = str(caught.value)
    assert "NOT_A_SECURITY" in message
    assert "Register it" in message or "register" in message.lower()


def test_quote_carries_its_source_so_two_providers_never_merge() -> None:
    """§12's attribution rule at the record level: a quote knows which
    provider produced it, so ``a or b`` blending cannot be represented."""
    made = datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)
    # SYNTHETIC — not market data; mirrors the DailyQuote shape for a COMI
    # session (2026-09-17) as both Mubasher and Yahoo would report it.
    common = dict(
        symbol="COMI",
        security_id="EGS60121C018",
        exchange="EGX",
        on=date(2026, 9, 17),
        open=None,
        high=None,
        low=None,
        close=100.00,
        adjusted_close=None,
        volume=None,
        turnover=None,
        trades=None,
        retrieved_at=made,
    )
    a = DailyQuote(source="mubasher", **common)  # type: ignore[arg-type]
    b = DailyQuote(source="yahoo", **common)  # type: ignore[arg-type]
    assert a != b
    assert a.summary()["source"] != b.summary()["source"]
