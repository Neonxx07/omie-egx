"""Which ticker each vendor uses for each security, and how we know.

Vendor ticker constants were scattered across four packages —
``YAHOO_SYMBOL`` in ``fx.py``, ``VENUE`` and ``BENCHMARK_TICKER`` in
``adapters/eodhd.py``, ``BENCHMARK_SYMBOL`` in ``research/catalog.py``,
literals in ``research/lanes.py``. Each was correct; none was checkable, and
nothing connected them.

**Getting one wrong is silent.** ``fx.py`` already records the worst case:
``USDEGP=X`` and ``EGPUSD=X`` are both valid Yahoo symbols returning
plausible positive numbers, and confusing them puts every USD figure out by a
factor of about 2,500 with no error raised anywhere. This module exists so
that identity is stated once, with the evidence for it, rather than restated
per call site and hoped for.

**This is identity, not membership.** It says what Yahoo calls CIB. It does
not say which securities were listed on any date, and it must never be used
as a universe: it holds only the handful of instruments this project has
actually verified, so treating it as a universe would be survivorship bias in
its purest form. `store.universe` is the place for membership, and it is
deliberately empty.

## Why there are no candidate lists

The obvious design — and the one `7ashraf/borsa` uses in
``provider_formats`` — returns several formats to try per vendor
(``["COMI", "COMI.EGX", "COMI.CA", "COMI.EG"]``) and takes whichever answers.
That is convenient and wrong here, because **something usually answers**.
Alpha Vantage's ``SYMBOL_SEARCH`` for ``COMI`` (probed 2026-09-20) returns
``COMIX``, a US commodity index fund, and ``CMLEF``, a Canadian REIT. A
try-until-something-responds resolver would bind CIB to a Canadian REIT and
report success.

So each mapping here is one verified ticker, or a recorded absence. There is
no fallback, and ``require`` raises rather than guessing.

## Depositary receipts are different securities

``CIBEY`` and ``CBKD.LON`` are receipts over CIB shares; they are not CIB's
EGX line. They trade on other venues, in USD, during other hours, at a
premium or discount that moves on its own. They are registered here as
**separate securities** with a ``related_to`` link, precisely so that no
lookup of ``COMI`` can return one of them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# Vendor identifiers. Strings rather than an enum so a vendor can be named in
# a record before any adapter for it exists.
EODHD = "eodhd"
YAHOO = "yahoo"
ALPHA_VANTAGE = "alpha_vantage"
MUBASHER = "mubasher"
DIRECTFN = "directfn"
EGID = "egid"


class UnknownSecurity(KeyError):
    """No security is registered under that name."""


class TickerNotVerified(LookupError):
    """The mapping was never verified, or was verified absent.

    Raised rather than returning a guess. A caller that reaches this has
    asked for something the registry cannot answer honestly, and the correct
    response is to verify the mapping and record it — not to try a format
    and see what comes back.
    """


@dataclass(frozen=True)
class VendorTicker:
    """One vendor's name for one security, or a recorded absence.

    ``ticker is None`` means **verified absent**: somebody checked and the
    vendor does not carry it. That is a different and more useful state than
    "no record", which is what a missing entry means, and it is worth storing
    so the same negative is not rediscovered every few weeks.
    """

    vendor: str
    ticker: str | None
    verified_on: date
    method: str
    evidence: str

    def __post_init__(self) -> None:
        if not self.method.strip() or not self.evidence.strip():
            raise ValueError(
                f"{self.vendor} mapping for {self.ticker!r} has no method or "
                "evidence. An unverified mapping is a guess, and the guesses "
                "are what this module exists to prevent."
            )

    @property
    def available(self) -> bool:
        return self.ticker is not None


@dataclass(frozen=True)
class NameAlias:
    """Another name a source prints for this security, and what links it.

    ``linked_by`` must name the evidence connecting the alias to the
    security — normally a shared ISIN. Two companies can have confusingly
    similar names, so "it looks like the same company" is not a link, and
    this field is what stops an alias from being that.
    """

    name: str
    source: str
    linked_by: str
    verified_on: date

    def __post_init__(self) -> None:
        if not self.linked_by.strip():
            raise ValueError(
                f"alias {self.name!r} has no linking evidence. An alias without "
                "a link is a guess that two names mean one company."
            )


@dataclass(frozen=True)
class Security:
    """One instrument, and what each vendor calls it."""

    canonical: str
    name: str
    venue: str
    currency: str
    tickers: tuple[VendorTicker, ...]
    aliases: tuple[NameAlias, ...] = ()
    isin: str | None = None
    related_to: str | None = None
    """Another registered security this one derives from — a depositary
    receipt naming its underlying. A relation, never a substitution: the two
    have different prices, venues and trading hours."""

    note: str = ""

    def __post_init__(self) -> None:
        seen = [t.vendor for t in self.tickers]
        if len(seen) != len(set(seen)):
            raise ValueError(
                f"{self.canonical} has two mappings for the same vendor. One "
                "security has one ticker per vendor; if a vendor genuinely "
                "carries two distinct lines, they are two securities."
            )

    def for_vendor(self, vendor: str) -> VendorTicker | None:
        """The record for ``vendor``, or ``None`` if there is no record.

        A returned record may itself be a verified absence — check
        ``.available``. The two cases are distinct and callers that care
        should distinguish them.
        """
        for mapping in self.tickers:
            if mapping.vendor == vendor:
                return mapping
        return None


#: Everything this project has actually verified. Small on purpose: a
#: mapping belongs here once somebody has checked it, not before.
_REGISTRY: dict[str, Security] = {}


def _register(security: Security) -> Security:
    if security.canonical in _REGISTRY:
        raise ValueError(f"duplicate security {security.canonical!r}")
    _REGISTRY[security.canonical] = security
    return security


# ------------------------------------------------------------------ equities

COMI = _register(
    Security(
        canonical="COMI",
        name="Commercial International Bank (Egypt) S.A.E.",
        venue="EGX",
        currency="EGP",
        isin="EGS60121C018",
        aliases=(
            NameAlias(
                name="Commercial International Bank-Egypt (CIB)",
                source="EGX SearchSecurities_ENG",
                linked_by=(
                    "EGX's own service returns 'EGS60121C018 - Commercial "
                    "International Bank-Egypt (CIB)', and EGS60121C018 is this "
                    "security's registered ISIN. The identifier is the link, not "
                    "the resemblance of the names."
                ),
                verified_on=date(2026, 9, 20),
            ),
        ),
        note=(
            "The ISIN was observed in EGID's getAllMarketWatchNames on "
            "2026-09-20. An ISIN is a public standard identifier rather than "
            "market data, but ADR 0038 leaves EGID's access unresolved, so "
            "confirm it independently before relying on it."
        ),
        tickers=(
            VendorTicker(
                vendor=EODHD,
                ticker="COMI.EGX",
                verified_on=date(2026, 8, 28),
                method="successful historical pull, stored and reconciled",
                evidence="242 bars in omie_egx.duckdb under source EODHD; ADR 0026",
            ),
            VendorTicker(
                vendor=YAHOO,
                ticker="COMI.CA",
                verified_on=date(2026, 8, 24),
                method="successful pull via the Yahoo adapter; corroborated by EGID's Reuters field",
                evidence="ADR 0029; EGID getAllMarketWatchNames Reuters='COMI.CA' observed 2026-09-20",
            ),
            VendorTicker(
                vendor=DIRECTFN,
                ticker="COMI",
                verified_on=date(2026, 9, 28),
                method="read the public tradingData.aspx table and matched the printed company name",
                evidence=(
                    "row: symbol 'COMI', company name 'CIB'. DirectFN publishes no "
                    "ISIN, so the binding is the EGX trading symbol plus the name; "
                    "the ISIN link is EGX's, recorded above. NOTE the row's values "
                    "are a frozen 2025-12-31 snapshot -- see docs/DIRECTFN_DISCOVERY.md."
                ),
            ),
            VendorTicker(
                vendor=MUBASHER,
                ticker="COMI",
                verified_on=date(2026, 9, 24),
                method=(
                    "loaded /markets/EGX/stocks/COMI/financial-statements both "
                    "anonymously and from a signed-in session"
                ),
                evidence=(
                    "HTTP 200, <title>Commercial International Bank - Egypt (CIB) "
                    "Statements - Mubasher Info</title>, carrying a parseable "
                    "statement object. Mubasher publishes no ISIN on the page, so "
                    "the binding is the EGX trading symbol plus the company name; "
                    "the ISIN link is EGX's, recorded above."
                ),
            ),
            VendorTicker(
                vendor=ALPHA_VANTAGE,
                ticker=None,
                verified_on=date(2026, 9, 20),
                method="SYMBOL_SEARCH for 'COMI' and for the full company name; TIME_SERIES_DAILY for COMI.CA",
                evidence=(
                    "SYMBOL_SEARCH 'COMI' returned only COMIX (a US commodity index "
                    "fund) and CMLEF (a Canadian REIT); 'Egypt' returned 0 matches; "
                    "COMI.CA returned not-found. docs/research/README.md"
                ),
            ),
        ),
    )
)


AIFI = _register(
    Security(
        canonical="AIFI",
        name="Atlas for Investment & Food Industries",
        venue="EGX",
        currency="EGP",
        isin="EGS071L1C018",
        note=(
            "Registered 2026-09-23 as a reconciliation target: this is the only "
            "EGX security for which the project holds a primary-source statement "
            "PDF (344385_1.pdf, six months to 2026-06-30). The identity comes "
            "from EGX's own disclosure feed, not from a vendor."
        ),
        tickers=(
            VendorTicker(
                vendor=DIRECTFN,
                ticker="AIFI",
                verified_on=date(2026, 9, 28),
                method="read the public tradingData.aspx table and matched the printed company name",
                evidence=(
                    "row: symbol 'AIFI', company name 'Atlas'. Consistent with EGX's "
                    "own 'Atlas for Investment & Food Industries' for ISIN "
                    "EGS071L1C018; DirectFN publishes no ISIN."
                ),
            ),
            VendorTicker(
                vendor=MUBASHER,
                ticker="AIFI",
                verified_on=date(2026, 9, 23),
                method=(
                    "loaded /markets/EGX/stocks/AIFI/financial-statements "
                    "anonymously and read the page title"
                ),
                evidence=(
                    "HTTP 200, <title>Atlas For Investment and Food Industries "
                    "Statements - Mubasher Info</title>. Mubasher publishes no "
                    "ISIN on this page, so the binding rests on the EGX trading "
                    "symbol plus the company name; the ISIN link is EGX's, below."
                ),
            ),
        ),
        aliases=(
            NameAlias(
                name="Atlas For Investment and Food Industries",
                source="Mubasher",
                linked_by=(
                    "Mubasher serves this name at the EGX trading symbol AIFI, "
                    "which EGX's own disclosure feed reports as the Reuters code "
                    "AIFI.CA for ISIN EGS071L1C018 — this security's registered "
                    "ISIN. Note the link is the symbol, not the name: Mubasher "
                    "publishes no ISIN anywhere on the page."
                ),
                verified_on=date(2026, 9, 23),
            ),
        ),
    )
)


TMGH = _register(
    Security(
        canonical="TMGH",
        name="T M G Holding",
        venue="EGX",
        currency="EGP",
        isin="EGS691S1C011",
        note=(
            "Registered 2026-09-23 to test whether a real-estate developer's "
            "statements are represented differently from a bank's (COMI) and an "
            "industrial's (AIFI). Second-largest EGX30 constituent by weight in "
            "the 2026-09-20 capture (the weight itself is EGX data and is not "
            "recorded here)."
        ),
        tickers=(
            VendorTicker(
                vendor=DIRECTFN,
                ticker="TMGH",
                verified_on=date(2026, 9, 28),
                method="read the public tradingData.aspx table and matched the printed company name",
                evidence=(
                    "row: symbol 'TMGH', company name 'TMG Holding'. Consistent with "
                    "EGX's 'T M G Holding' for ISIN EGS691S1C011; no ISIN on the page."
                ),
            ),
            VendorTicker(
                vendor=MUBASHER,
                ticker="TMGH",
                verified_on=date(2026, 9, 23),
                method=(
                    "loaded /markets/EGX/stocks/TMGH/financial-statements "
                    "anonymously and read the page title"
                ),
                evidence=(
                    "HTTP 200, <title>Talaat Moustafa Group Holding (TMG Holding) "
                    "Statements - Mubasher Info</title>. No ISIN on the page; the "
                    "binding is the EGX trading symbol."
                ),
            ),
        ),
        aliases=(
            NameAlias(
                name="Talaat Moustafa Group Holding (TMG Holding)",
                source="Mubasher",
                linked_by=(
                    "Mubasher serves this name at the EGX trading symbol TMGH. "
                    "EGX's own egx30-weights response of 2026-09-20 carries "
                    "{'isin': 'EGS691S1C011', 'reuters': 'TMGH.CA', 'name': "
                    "'T M G Holding'}, which is this security's registered ISIN."
                ),
                verified_on=date(2026, 9, 23),
            ),
        ),
    )
)


# ------------------------------------------ depositary receipts over the above
#
# Separate securities, deliberately. See the module docstring.

CIBEY = _register(
    Security(
        canonical="CIBEY",
        name="Commercial International Bank (Egypt) — US depositary line",
        venue="OTC",
        currency="USD",
        related_to="COMI",
        note=(
            "Not a substitute for COMI. Different venue, session and currency, "
            "and a discount that moves independently — measured as a discount "
            "of a few percent against the local line on 2026-09-20. Must never "
            "proxy the EGX line in an event study."
        ),
        tickers=(
            VendorTicker(
                vendor=ALPHA_VANTAGE,
                ticker="CIBEY",
                verified_on=date(2026, 9, 20),
                method="TIME_SERIES_DAILY returned 100 sessions",
                evidence="100 days through 2026-09-18, priced in USD; docs/research/README.md",
            ),
        ),
    )
)

CBKD_LON = _register(
    Security(
        canonical="CBKD.LON",
        name="Commercial International Bank (Egypt) — London depositary line",
        venue="LSE",
        currency="USD",
        related_to="COMI",
        note=(
            "Not a substitute for COMI; see CIBEY. Measured as a discount of a few "
            "percent, wider than CIBEY's, against the local line on 2026-09-20. The currency field is as Alpha Vantage "
            "reports it and has not been independently confirmed."
        ),
        tickers=(
            VendorTicker(
                vendor=ALPHA_VANTAGE,
                ticker="CBKD.LON",
                verified_on=date(2026, 9, 20),
                method="TIME_SERIES_DAILY returned 100 sessions",
                evidence="100 days through 2026-09-18, priced in USD; docs/research/README.md",
            ),
        ),
    )
)


# ------------------------------------------------------------------- indices

EGX30 = _register(
    Security(
        canonical="EGX30",
        name="EGX 30 Index",
        venue="INDX",
        currency="EGP",
        note=(
            "EODHD carries indices under the virtual .INDX exchange, not .EGX. "
            "EGX30.EGX does not resolve and /api/search/EGX30 returns [] — the "
            "series is served but undiscoverable, which is why this record exists."
        ),
        tickers=(
            VendorTicker(
                vendor=EODHD,
                ticker="EGX30.INDX",
                verified_on=date(2026, 8, 27),
                method="historical pull; year-end closes checked against published values",
                evidence=(
                    "ADR 0033; anchors held privately per egxdata/benchmark.py "
                    "(OMIE_EGX30_ANCHORS_FILE / egx_data/reference/)"
                ),
            ),
        ),
    )
)


# --------------------------------------------------------------------- macro

USDEGP = _register(
    Security(
        canonical="USDEGP",
        name="Egyptian pounds per one US dollar",
        venue="FOREX",
        currency="EGP",
        note=(
            "Direction matters and is not self-evident. EGP per USD, not the "
            "reciprocal: EGPUSD=X is also a valid Yahoo symbol returning "
            "plausible numbers, and confusing the two is a silent error of "
            "roughly 2,500x. See core/numeraire.EGP_PER_USD."
        ),
        tickers=(
            VendorTicker(
                vendor=YAHOO,
                ticker="USDEGP=X",
                verified_on=date(2026, 8, 29),
                method="10y pull; all five seeded structural breaks confirmed at T+1",
                evidence="ADR 0036; core/seeds.STRUCTURAL_BREAKS",
            ),
            VendorTicker(
                vendor=EODHD,
                ticker="USDEGP.FOREX",
                verified_on=date(2026, 8, 29),
                method="cross-source comparison against the Yahoo series",
                evidence="ADR 0036; egxdata/fx.compare",
            ),
        ),
    )
)

XAUUSD = _register(
    Security(
        canonical="XAUUSD",
        name="Gold, US dollars per troy ounce",
        venue="FOREX",
        currency="USD",
        note=(
            "Chosen over the LBMA feed, whose terms of use are unverified and "
            "which lbma.py flags UNCONFIRMED. EODHD is already licensed."
        ),
        tickers=(
            VendorTicker(
                vendor=EODHD,
                ticker="XAUUSD.FOREX",
                verified_on=date(2026, 9, 20),
                method="daily OHLCV pull returned full bars",
                evidence="probed 2026-09-20; confirmed adjusted_close and volume present",
            ),
        ),
    )
)


# ------------------------------------------------------------------ lookup API


def get(canonical: str) -> Security:
    """The registered security, or raise. Never a near match."""
    try:
        return _REGISTRY[canonical]
    except KeyError:
        raise UnknownSecurity(
            f"{canonical!r} is not registered. Add it with the evidence that "
            f"verifies it; known: {', '.join(sorted(_REGISTRY))}"
        ) from None


def ticker_for(canonical: str, vendor: str) -> str | None:
    """The vendor's ticker, or ``None`` if unverified or verified absent.

    ``None`` deliberately conflates "never checked" with "checked, absent" —
    callers that must distinguish them should use ``get(...).for_vendor(...)``
    and read the record. What both have in common, and what matters at a call
    site, is that there is no ticker anyone has stood behind.
    """
    mapping = get(canonical).for_vendor(vendor)
    return mapping.ticker if mapping is not None else None


def require(canonical: str, vendor: str) -> str:
    """The vendor's ticker, or raise — for call sites that cannot proceed.

    The alternative to raising is a fallback, and a fallback here binds the
    wrong instrument silently. Better to stop.
    """
    security = get(canonical)
    mapping = security.for_vendor(vendor)
    if mapping is None:
        raise TickerNotVerified(
            f"no {vendor} mapping recorded for {canonical!r}. Verify it and "
            "register it; do not try candidate formats until one responds, "
            "which is how CIB gets bound to a Canadian REIT."
        )
    if mapping.ticker is None:
        raise TickerNotVerified(
            f"{vendor} does not carry {canonical!r} — verified "
            f"{mapping.verified_on.isoformat()} by {mapping.method}. "
            f"Evidence: {mapping.evidence}"
        )
    return mapping.ticker


def registered() -> tuple[str, ...]:
    """Every registered canonical name. **Not a universe** — see the module
    docstring. These are the instruments we have verified, which has nothing
    to do with which securities were listed on any date."""
    return tuple(sorted(_REGISTRY))


def coverage() -> dict[str, dict[str, str | None]]:
    """The whole registry as a table, for reports and provenance blocks."""
    return {
        name: {m.vendor: m.ticker for m in security.tickers}
        for name, security in sorted(_REGISTRY.items())
    }


def resolve(query: str) -> Security | None:
    """Map any *known* spelling of a security to the security itself.

    Accepts a canonical id (``COMI``), any registered vendor ticker
    (``COMI.CA``, ``COMI.EGX``), an exchange-qualified form (``COMI:EGX``),
    an ISIN (``EGS60121C018``), or an exact registered company name.

    **Exact matches only.** Every accepted spelling is one somebody recorded,
    so this can never bind a security by resemblance. An unrecognised string
    returns ``None`` — there is no fuzzy tier, because the one place a fuzzy
    match would be used is the place it does most damage.
    """
    if not query or not query.strip():
        return None
    needle = query.strip()
    folded = needle.upper()

    for canonical, security in _REGISTRY.items():
        if folded == canonical.upper():
            return security
        if security.isin and folded == security.isin.upper():
            return security
        if needle == security.name or folded == security.name.upper():
            return security
        for alias in security.aliases:
            if folded == alias.name.upper():
                return security
        for mapping in security.tickers:
            if mapping.ticker and folded == mapping.ticker.upper():
                return security
        # ``COMI:EGX`` -- venue-qualified, a common spelling in feed configs.
        if folded == f"{canonical.upper()}:{security.venue.upper()}":
            return security
    return None


def resolve_or_raise(query: str) -> Security:
    """``resolve``, for call sites that cannot continue without an answer."""
    found = resolve(query)
    if found is None:
        raise UnknownSecurity(
            f"{query!r} matches no registered security by id, ISIN, vendor "
            f"ticker or exact name. Known: {', '.join(registered())}. Register "
            "it with the evidence that verifies it rather than widening the match."
        )
    return found
