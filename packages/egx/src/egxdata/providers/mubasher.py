"""Mubasher as a public, unauthenticated financial-statement provider.

**No login, deliberately.** A signed-in session was compared against an
anonymous one for COMI, AIFI and TMGH on 2026-09-24 and the parsed statement
objects were byte-identical (same SHA-256). Authentication buys nothing here,
so this adapter holds no credential, no cookie and no session — there is
nothing to leak. See ``docs/MUBASHER_PUBLIC_FINANCIALS_DISCOVERY.md``.

**One request per company.** The whole statement — every period, every year —
is server-rendered into the HTML document as a JavaScript object literal. The
page's own controller only re-points an array index when the period selector
changes, so there is no second request to make.

**Two defects travel with every observation rather than being smoothed over:**

1. *The scale is unstated and inconsistent.* Mubasher names a currency and
   never a unit. The same figure appears in units under one period label and
   in thousands under another — COMI's 2024 total assets under *Fourth
   Quarter* are exactly 1,000× the same digits under *annual budget*. So
   ``unit_scale`` is ``None``, always, with the reason attached.
2. *There is no ISIN.* Identity on the page is the EGX trading symbol and
   nothing else, so the ISIN is taken from OMIE's registry or left ``None``.
   It is never inferred from the page.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Callable

from egxdata import symbols as symbol_registry
from egxdata.providers.base import ProviderStatus, now_utc
from egxdata.providers.financials import (
    ConsolidationBasis,
    FinancialObservation,
    FinancialsResult,
    PeriodType,
    ValuePresence,
)
from egxdata.providers.mubasher_parse import NotFound, UnsafeLiteral, extract

PROVIDER_NAME = "mubasher"

PAGE_URL = "https://english.mubasher.info/markets/EGX/stocks/{symbol}/financial-statements"

USER_AGENT = (
    "OMIE-egxdata/0.1 (Egyptian market microstructure research; "
    "contact: set OMIE_CONTACT)"
)

#: Statuses worth one more try. 504 is what this host actually returns when
#: unwell; 403 and 404 are deliberately absent, because retrying a refusal is
#: pointless and impolite.
_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})

#: ``english.mubasher.info/robots.txt`` (read 2026-09-26) sets
#: ``Crawl-delay: 5`` for ``User-agent: *``. The default interval matches it.
#: ``/markets/`` is not disallowed; ``/api/`` is, which is a second reason this
#: adapter reads the page rather than the JSON endpoints behind it.
ROBOTS_CRAWL_DELAY_SECONDS = 5.0

#: The unit problem, stated once so every observation carries the same words.
UNIT_SCALE_REASON = (
    "Mubasher states a currency and no unit. The scale is also inconsistent "
    "between periods of the same company (COMI 2024 total assets under "
    "'Fourth Quarter' are exactly 1,000x the same digits under 'annual "
    "budget'), so no single multiplier is correct for a company. It must be "
    "established per (company, period) against a reference before use."
)

PERIOD_BOUNDS_NOTE = (
    "period_end is derived from the provider's period label, its year, and its "
    "stated fiscal year start. period_start is deliberately null: the provider "
    "does not say whether a quarter label means that quarter standing alone or "
    "the year to that date, and choosing one would halve or double every "
    "interim flow figure."
)

#: Month a quarter label ends in, for a January fiscal-year start.
_QUARTER_END_MONTH = {
    "first quarter": 3,
    "second quarter": 6,
    "third quarter": 9,
    "fourth quarter": 12,
}

_MONTH_NUMBER = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}

_LAST_DAY = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30,
             7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def classify_period(label: str) -> PeriodType:
    """What span a provider label describes.

    ``annual budget`` is Mubasher's label for the full year, not a forecast:
    its figures equal the Fourth Quarter figures for the same year (verified
    on COMI 2024, identical to the digit). The label is misleading and is kept
    verbatim anyway; only the classification is corrected.
    """
    folded = label.strip().lower()
    if folded in _QUARTER_END_MONTH:
        return PeriodType.QUARTER_END
    if "annual" in folded:
        return PeriodType.ANNUAL
    return PeriodType.UNKNOWN


def derive_period_end(label: str, year: str, year_start: str | None) -> date | None:
    """The last day of the period, or ``None`` rather than a guess.

    Returns ``None`` for any fiscal year that does not start in January: the
    quarter-to-month mapping below assumes it, and a non-January start would
    silently shift every period by the offset.
    """
    if not year.isdigit():
        return None
    if year_start is not None and _MONTH_NUMBER.get(year_start.strip().lower()) != 1:
        return None
    kind = classify_period(label)
    if kind is PeriodType.ANNUAL:
        return date(int(year), 12, 31)
    if kind is PeriodType.QUARTER_END:
        month = _QUARTER_END_MONTH[label.strip().lower()]
        return date(int(year), month, _LAST_DAY[month])
    return None


def _http_get(url: str, timeout: float) -> tuple[str | None, int | None, str]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", "replace"), response.status, ""
    except urllib.error.HTTPError as error:
        return None, error.code, f"HTTP {error.code}"
    except TimeoutError as error:
        return None, None, f"TimeoutError: {error}"
    except Exception as error:  # noqa: BLE001 - a transport failure is a status
        name = type(error).__name__
        if "timeout" in name.lower() or "timed out" in str(error).lower():
            return None, None, f"{name}: {error}"
        return None, None, f"{name}: {error}"


class MubasherFinancialsProvider:
    """Public Mubasher statements, one HTTP request per company.

    ``min_interval`` is a floor on the gap between requests, held on the
    instance so a multi-company run paces itself without the caller having to
    remember. Defaults are deliberately conservative.
    """

    name = PROVIDER_NAME

    def __init__(
        self,
        *,
        min_interval: float = 5.0,
        timeout: float = 45.0,
        retries: int = 2,
        backoff: float = 5.0,
        fetcher: Callable[[str, float], tuple[str | None, int | None, str]] | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._min_interval = min_interval
        self._timeout = timeout
        self._retries = retries
        self._backoff = backoff
        self._fetch = fetcher or _http_get
        self._sleep = sleep if sleep is not None else time.sleep
        self._clock = clock if clock is not None else time.monotonic
        self._last_request = 0.0

        #: The last page and object seen, so the warehouse can land raw and
        #: bronze without this adapter knowing where the warehouse is. Reset
        #: on every fetch so a failed call cannot hand back a stale page.
        self.last_page_body: str | None = None
        self.last_parsed_object: dict[str, Any] | None = None

    @property
    def configured(self) -> bool:
        """Always true: this provider is public and holds no credential."""
        return True

    def _pace(self) -> None:
        gap = self._min_interval - (self._clock() - self._last_request)
        if gap > 0:
            self._sleep(gap)
        self._last_request = self._clock()

    def _provider_symbol(self, canonical: str) -> str | None:
        security = symbol_registry.resolve(canonical)
        if security is None:
            return None
        mapping = security.for_vendor(PROVIDER_NAME)
        return mapping.ticker if mapping is not None else None

    def fetch_financials(self, canonical: str) -> FinancialsResult:
        self.last_page_body = None
        self.last_parsed_object = None
        security = symbol_registry.resolve(canonical)
        if security is None:
            return FinancialsResult(
                provider=self.name,
                canonical_symbol=canonical,
                status=ProviderStatus.SYMBOL_UNSUPPORTED,
                detail=(
                    f"{canonical!r} is not in OMIE's registry. Register it with the "
                    "evidence that verifies its identity rather than fetching a "
                    "symbol nobody has checked."
                ),
            )
        provider_symbol = self._provider_symbol(security.canonical)
        if provider_symbol is None:
            return FinancialsResult(
                provider=self.name,
                canonical_symbol=security.canonical,
                status=ProviderStatus.SYMBOL_UNSUPPORTED,
                detail=(
                    f"no verified Mubasher ticker for {security.canonical}. A "
                    "mapping must be recorded with its evidence before this "
                    "provider will request it."
                ),
            )

        url = PAGE_URL.format(symbol=provider_symbol)
        html: str | None = None
        status_code: int | None = None
        detail = ""
        attempt = 0
        for attempt in range(1, self._retries + 2):
            self._pace()
            html, status_code, detail = self._fetch(url, self._timeout)
            if html is not None:
                break
            if status_code is not None and status_code not in _RETRYABLE_HTTP:
                break
            if attempt <= self._retries:
                self._sleep(self._backoff * attempt)

        if html is None:
            if status_code == 404:
                status = ProviderStatus.SYMBOL_UNSUPPORTED
            elif status_code in (401, 403):
                status = ProviderStatus.NOT_PERMITTED
            elif status_code == 429:
                status = ProviderStatus.RATE_LIMITED
            elif status_code is None and "timeout" in detail.lower():
                status = ProviderStatus.TIMEOUT
            else:
                status = ProviderStatus.TRANSPORT_ERROR
            return FinancialsResult(
                provider=self.name, canonical_symbol=security.canonical,
                status=status, detail=detail, source_url=url,
                attempts=attempt, http_status=status_code,
            )

        try:
            statement = extract(html)
        except NotFound:
            return FinancialsResult(
                provider=self.name, canonical_symbol=security.canonical,
                status=ProviderStatus.INVALID_RESPONSE,
                detail=(
                    "the page carries no statement object. Observed causes: a "
                    "sign-in interstitial served to automated browsers, and a "
                    "Cloudflare error page. Neither is retried here."
                ),
                source_url=url, attempts=attempt, http_status=status_code,
            )
        except UnsafeLiteral as error:
            return FinancialsResult(
                provider=self.name, canonical_symbol=security.canonical,
                status=ProviderStatus.SCHEMA_ERROR,
                detail=f"the embedded object is not a plain literal: {error}",
                source_url=url, attempts=attempt, http_status=status_code,
            )

        self.last_page_body = html
        self.last_parsed_object = statement
        observations = self.to_observations(
            statement, security.canonical, provider_symbol, security.isin, url,
        )
        if not observations:
            return FinancialsResult(
                provider=self.name, canonical_symbol=security.canonical,
                status=ProviderStatus.SCHEMA_ERROR,
                detail="the statement object parsed but carried no periods or records",
                source_url=url, attempts=attempt, http_status=status_code,
            )
        return FinancialsResult(
            provider=self.name, canonical_symbol=security.canonical,
            status=ProviderStatus.OK, observations=tuple(observations),
            source_url=url, attempts=attempt, http_status=status_code,
        )

    def to_observations(
        self,
        statement: dict[str, Any],
        canonical: str,
        provider_symbol: str,
        isin: str | None,
        url: str,
        *,
        ingestion_run_id: str = "",
        raw_record_reference: str = "",
    ) -> list[FinancialObservation]:
        """Flatten a parsed statement into observations. No value is altered."""
        currency = statement.get("currency")
        year_start = statement.get("yearStart")
        retrieved = now_utc()
        out: list[FinancialObservation] = []

        for p_index, period in enumerate(statement.get("periods") or []):
            label = str(period.get("label") or "")
            for s_index, section in enumerate(period.get("sections") or []):
                section_label = str(section.get("label") or "")
                for r_index, record in enumerate(section.get("records") or []):
                    field_label = str(record.get("label") or "")
                    values = record.get("values") or {}
                    for year, raw in values.items():
                        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                            # An explicit null in the source. Not a zero.
                            presence = ValuePresence.NULL_IN_SOURCE
                            value: float | None = None
                        else:
                            presence = ValuePresence.REPORTED
                            value = float(raw)
                        out.append(
                            FinancialObservation(
                                canonical_symbol=canonical,
                                isin=isin,
                                provider=self.name,
                                provider_symbol=provider_symbol,
                                provider_security_id=None,
                                period_label=label,
                                period_year=str(year),
                                period_type=classify_period(label),
                                period_end=derive_period_end(label, str(year), year_start),
                                period_start=None,
                                period_bounds_note=PERIOD_BOUNDS_NOTE,
                                statement_type=section_label,
                                field_label=field_label,
                                value=value,
                                presence=presence,
                                consolidation=ConsolidationBasis.UNKNOWN,
                                currency=currency,
                                unit_scale=None,
                                unit_scale_reason=UNIT_SCALE_REASON,
                                source_url=url,
                                source_reference=(
                                    f"periods[{p_index}].sections[{s_index}]"
                                    f".records[{r_index}].values[{year!r}]"
                                ),
                                retrieved_at=retrieved,
                                ingestion_run_id=ingestion_run_id,
                                raw_record_reference=raw_record_reference,
                            )
                        )
        return out
