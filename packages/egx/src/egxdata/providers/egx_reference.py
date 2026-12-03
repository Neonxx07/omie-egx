"""EGX's own reference service — security discovery, not prices.

`SearchSecurities_ENG(prefixText, count)` on `www.egx.com.eg/WebService.asmx`
resolves a name fragment to EGX's own identifier. The operator confirmed the
response shape on 2026-09-20:

    Commercial  ->  EGS60121C018 - Commercial International Bank-Egypt (CIB)

That is an **ISIN followed by the English company name**, which makes this the
only source in the project that is authoritative for EGX security identity.

## Two honest caveats

**It is not a price API.** `GetCompanyList` and `SearchSecurities_ENG` are
autocomplete endpoints. Nothing here pretends otherwise, and no historical
OHLCV path is exposed from this module.

**It does not answer this machine.** `www.egx.com.eg` sits behind an F5
appliance that resets non-browser clients: TLS completes, the request is
delivered in full, the connection is then reset. Measured 10/10 across
`/WebService.asmx`, `?WSDL`, `?op=GetCompanyList`, `/en/homepage.aspx` and
this operation (`docs/data-sources/egx-webservice.md`).

The client is written anyway, because the block is network-dependent and may
not apply where the operator runs it. It uses an ordinary, honest
User-Agent. It does **not** impersonate a browser: ADR 0026 disqualified the
`egx` PyPI package for exactly that, and a client that has to disguise itself
is operating somewhere it has not been permitted. When the reset happens, the
result says so with `NOT_PERMITTED` and names the fallback —
`parse_search_response` on a payload the operator saved from a browser.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.etree import ElementTree

import requests

from egxdata.providers.base import ProviderResult, ProviderStatus, now_utc

SEARCH_URL = "https://www.egx.com.eg/WebService.asmx/SearchSecurities_ENG"
COMPANY_LIST_URL = "https://www.egx.com.eg/WebService.asmx/GetCompanyList"
COMPANY_LIST_AR_URL = "https://www.egx.com.eg/WebService.asmx/GetCompanyList_ar"

#: Honest and contactable. Never a browser string -- see the module docstring.
USER_AGENT = (
    "OMIE/0.1 (open market intelligence research; contact: set OMIE_CONTACT)"
)

DEFAULT_TIMEOUT = 20.0

#: F5 BigIP ASM serves this page instead of the resource when its policy
#: rejects a request. It arrives as HTTP 200, so status code alone says
#: nothing -- which is how a block reads as "the service answered".
_WAF_MARKERS = ("request rejected", "the requested url was rejected", "support id")
_SUPPORT_ID = re.compile(r"support ID is:\s*(?:&lt;|<)?\s*([0-9]+)", re.IGNORECASE)


def waf_rejection(payload: str | bytes) -> str | None:
    """The support ID if this is a WAF block page, else ``None``.

    Worth detecting precisely. A block page is not a parse failure and not an
    empty result: retrying will not help, changing the parser will not help,
    and the support ID is the one thing an administrator can act on.
    """
    text = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else payload
    lowered = text.lower()
    if not any(marker in lowered for marker in _WAF_MARKERS):
        return None
    match = _SUPPORT_ID.search(text)
    return match.group(1) if match else "unknown"

#: ``EGS60121C018- Commercial International Bank-Egypt (CIB)``, with or
#: without a space before the hyphen. Both spellings are confirmed from the
#: live service (2026-09-20).
#:
#: **Never split on every hyphen.** Company names contain them —
#: "Commercial International Bank-Egypt", "Credit Agricole - Egypt" — so the
#: identifier is matched *positionally* as the leading token and the first
#: hyphen after it ends the identifier. Everything remaining, hyphens
#: included, is the name.
#:
#: The identifier charset is deliberately loose: EGX uses ISIN-shaped codes
#: like ``EGS60121C018`` and ``EGS59U92C011``, but this parser should not be
#: the thing that rejects a valid row because an identifier had an unexpected
#: length. Rows that do not match at all are reported, not silently dropped.
_ENTRY = re.compile(r"^\s*(?P<security_id>[A-Za-z0-9]{6,20})\s*-\s*(?P<name>\S.*?)\s*$")


@dataclass(frozen=True)
class ParseOutcome:
    """What a payload turned out to be.

    Separated from the securities because the previous version collapsed
    three different failures — not XML, XML with no ``<string>`` elements,
    and strings that matched no pattern — into one message. That sent us
    looking at the separator when the separator was fine. A parser that
    cannot say *which* way it failed makes the next person debug the wrong
    thing.
    """

    shape: str
    n_strings: int
    n_parsed: int
    unmatched: tuple[str, ...] = ()
    detail: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "shape": self.shape,
            "strings_found": self.n_strings,
            "securities_parsed": self.n_parsed,
            "unmatched_samples": list(self.unmatched[:5]),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class DiscoveredSecurity:
    """One row of EGX's own answer. No ticker: the service does not give one.

    That absence is the important part. A canonical EGX ticker such as
    ``COMI`` cannot be derived from either the ISIN or the company name, and
    inventing one here would defeat `egxdata.symbols`. Resolution to a ticker
    is a separate, verified step.
    """

    security_id: str
    company_name_en: str
    raw: str

    def summary(self) -> dict[str, object]:
        return {
            "security_id": self.security_id,
            "company_name_en": self.company_name_en,
            "raw": self.raw,
        }


def extract_strings(payload: str | bytes) -> tuple[tuple[str, ...], str, str]:
    """Pull the raw strings out of whatever the service returned.

    Returns ``(strings, shape, detail)``. ASMX can answer as XML
    (``ArrayOfString``, any namespace) or, under ``ScriptService``, as the
    JSON envelope ``{"d": [...]}``. Both are handled because which one comes
    back depends on how the endpoint is invoked, and a client that only knew
    one would report an empty result for a perfectly good response.
    """
    text = payload.decode("utf-8-sig") if isinstance(payload, bytes) else payload
    stripped = text.strip()
    if not stripped:
        return (), "empty", "the payload was empty"

    if stripped.startswith("{") or stripped.startswith("["):
        import json

        try:
            document = json.loads(stripped)
        except json.JSONDecodeError as error:
            return (), "unparseable", f"looks like JSON but is not: {error}"
        items = document.get("d") if isinstance(document, dict) else document
        if isinstance(items, list):
            return tuple(str(i) for i in items), "json", ""
        return (), "json", f"JSON contained no list; keys were {sorted(document)[:6]}"

    try:
        root = ElementTree.fromstring(stripped)
    except ElementTree.ParseError as error:
        head = stripped[:200].replace("\n", " ")
        return (), "unparseable", f"not XML and not JSON ({error}); begins: {head!r}"

    values = tuple(
        (element.text or "").strip()
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == "string"
    )
    if values:
        return values, "xml", ""

    # Some deployments wrap the list differently. Fall back to any leaf text
    # rather than declaring the response empty.
    leaves = tuple(
        (element.text or "").strip()
        for element in root.iter()
        if len(list(element)) == 0 and (element.text or "").strip()
    )
    if leaves:
        return leaves, "xml-other", (
            f"no <string> elements; used {len(leaves)} leaf text nodes under "
            f"root {root.tag!r}"
        )
    return (), "xml-empty", f"XML root {root.tag!r} contained no text nodes"


def parse_search_response(
    payload: str | bytes,
) -> tuple[DiscoveredSecurity, ...]:
    """Parse a search response into securities. See ``parse_with_outcome``."""
    return parse_with_outcome(payload)[0]


def parse_with_outcome(
    payload: str | bytes,
) -> tuple[tuple[DiscoveredSecurity, ...], ParseOutcome]:
    """Parse, and say exactly what happened.

    Rows that do not match are **reported in the outcome**, not silently
    dropped: a row this cannot read is a row whose meaning is unknown, and
    the sample is what lets the pattern be fixed instead of guessed at.
    """
    strings, shape, detail = extract_strings(payload)
    out: list[DiscoveredSecurity] = []
    unmatched: list[str] = []
    for raw in strings:
        match = _ENTRY.match(raw)
        if match is None:
            if raw:
                unmatched.append(raw)
            continue
        out.append(
            DiscoveredSecurity(
                security_id=match.group("security_id"),
                company_name_en=match.group("name"),
                raw=raw,
            )
        )
    return tuple(out), ParseOutcome(
        shape=shape,
        n_strings=len(strings),
        n_parsed=len(out),
        unmatched=tuple(unmatched),
        detail=detail,
    )


class EgxReferenceClient:
    """Security discovery against EGX's own service.

    ``requests``, not browser automation: the endpoint is machine-readable and
    `docs/BRIEF.md` is explicit that an official machine-readable endpoint is
    not to be scraped as HTML.
    """

    name = "egx_reference"

    def __init__(
        self,
        session: object | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        search_url: str = SEARCH_URL,
    ) -> None:
        self._session = session or requests.Session()
        self._timeout = timeout
        self._search_url = search_url

    @property
    def configured(self) -> bool:
        """No credential exists for this service; it is public."""
        return True

    def search(
        self, prefix: str, count: int = 20, save_raw: object | None = None
    ) -> tuple[tuple[DiscoveredSecurity, ...], ProviderResult]:
        """Resolve a name fragment. Returns the securities and the outcome.

        The outcome is returned rather than raised so a blocked network
        degrades to an empty master with an explanation, not a crash in the
        middle of a refresh.
        """
        try:
            response = self._session.get(  # type: ignore[attr-defined]
                self._search_url,
                params={"prefixText": prefix, "count": count},
                headers={"User-Agent": USER_AGENT, "Accept": "application/xml"},
                timeout=self._timeout,
            )
        except Exception as error:  # noqa: BLE001
            reset = "reset" in str(error).lower() or "ConnectionError" in type(error).__name__
            return (), ProviderResult(
                provider=self.name,
                status=ProviderStatus.NOT_PERMITTED if reset else ProviderStatus.TRANSPORT_ERROR,
                detail=(
                    f"{type(error).__name__}: {error}. "
                    "www.egx.com.eg resets non-browser clients from some networks. "
                    "This client does not impersonate a browser (ADR 0026). If you "
                    "can reach the endpoint yourself, save the XML and use "
                    "parse_search_response, or `omie-data search --from-file`."
                ),
            )

        status_code = getattr(response, "status_code", 0)
        if status_code != 200:
            return (), ProviderResult(
                provider=self.name,
                status=ProviderStatus.TRANSPORT_ERROR,
                detail=f"HTTP {status_code} from {self._search_url}",
            )

        body = getattr(response, "content", b"") or getattr(response, "text", "")
        support_id = waf_rejection(body)
        if support_id is not None:
            return (), ProviderResult(
                provider=self.name,
                status=ProviderStatus.NOT_PERMITTED,
                detail=(
                    "the edge appliance rejected this request (F5 'Request "
                    f"Rejected', support ID {support_id}). It answered HTTP 200, "
                    "so the status code says nothing -- this is a policy block, "
                    "not a parse failure. This client does not impersonate a "
                    "browser (ADR 0026). If the URL works in your browser, save "
                    "the XML and use --from-file."
                ),
            )
        if save_raw is not None:
            # Written before parsing, so a payload this client cannot read is
            # still recoverable. Diagnosing a parser against a response nobody
            # kept is guesswork.
            raw = body if isinstance(body, bytes) else str(body).encode("utf-8")
            with open(str(save_raw), "wb") as handle:
                handle.write(raw)
        securities, outcome = parse_with_outcome(body)
        if not securities:
            return (), ProviderResult(
                provider=self.name,
                status=ProviderStatus.INCOMPLETE,
                detail=(
                    f"the service answered ({outcome.shape}); found "
                    f"{outcome.n_strings} string(s), parsed {outcome.n_parsed}. "
                    + (f"{outcome.detail} " if outcome.detail else "")
                    + (
                        f"First unparsed row: {outcome.unmatched[0]!r}"
                        if outcome.unmatched
                        else "No rows were returned to parse."
                    )
                ),
            )
        return securities, ProviderResult(
            provider=self.name,
            status=ProviderStatus.OK,
            detail=f"{len(securities)} securities for prefix {prefix!r}",
        )
