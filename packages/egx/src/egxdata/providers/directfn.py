"""DirectFN Egypt's public delayed page, as a market-data provider.

**Read this before using any value from it.**

The page at ``/tradingData.aspx`` is headed *"Today Traded"* and carries the
note *"All data are 15 minutes late during market session."* Both are false of
the data actually served. On 2026-09-28 the table was a frozen snapshot of
**2025-12-31** — 271 days old — and byte-identical across repeated fetches.

Dated two independent ways, neither relying on the other (the figures are
vendor market data and are kept in the operator's private evidence, not
here):

* COMI's row — open, high, low, last and volume — matches the EODHD bar for
  2025-12-31 on all five fields, including volume to the individual share.
* The EGX30 figure on ``/Default.aspx`` — level, change and percentage
  change — matches CASE30's 2025-12-31 row on all three.

So this adapter treats the feed as **undated**. It sets ``market_date=None``
and ``delay_class=UNDATED`` on every observation, records the provider's
contradictory claim in ``delay_note``, and leaves the dating to a caller with
a reference series. It does **not** stamp the retrieval date onto the data:
that is precisely the error that would turn a nine-month-old print into
today's close.

**Scope.** Ten fields per security, server-rendered in an HTML table. The
best bid/ask, quantities and VWAP that DirectFN's product literature
advertises are **not on any public page** — see
``docs/DIRECTFN_DISCOVERY.md`` for the field-by-field classification.

No authentication is used or attempted. ``robots.txt`` returns 404, so there
are no crawl directives to honour; the default interval is 5 s regardless.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from egxdata import symbols as symbol_registry
from egxdata.providers.base import ProviderStatus, now_utc
from egxdata.providers.marketdata import (
    Availability,
    DelayClass,
    MarketObservation,
    SnapshotResult,
)

PROVIDER_NAME = "directfn"

BASE = "https://www.directfn.com.eg"
TRADING_DATA_URL = f"{BASE}/tradingData.aspx"

USER_AGENT = (
    "OMIE-egxdata/0.1 (Egyptian market microstructure research; "
    "contact: set OMIE_CONTACT)"
)

_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})

#: Columns of the public table, in order, as served.
EXPECTED_HEADERS: tuple[str, ...] = (
    "Company Name", "Symbol", "Open", "Last", "High", "Low",
    "Change", "Change %", "Volume", "Turnover",
)

#: What DirectFN's product literature lists for the delayed EGX feed. Held
#: here so the gap against what actually arrives is checkable rather than
#: remembered. See ``Availability``.
DOCUMENTED_FIELDS: tuple[str, ...] = (
    "symbol", "best_ask_price", "best_ask_quantity", "best_bid_price",
    "best_bid_quantity", "last", "last_trade_quantity", "open", "high", "low",
    "change", "change_percent", "volume", "turnover", "vwap",
)

DELAY_NOTE = (
    "DirectFN's page is headed 'Today Traded' and states 'All data are 15 "
    "minutes late during market session', but publishes no timestamp and no "
    "date. On 2026-09-28 the table was a frozen snapshot of 2025-12-31, "
    "verified against both an EODHD COMI bar (five fields including exact "
    "volume) and the CASE30 index close. Treat as undated until a caller "
    "dates it against a reference."
)

_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")


class DirectFNParseError(Exception):
    """The page did not contain the table this adapter knows."""


def _text(html: str) -> str:
    return _TAG.sub("", html).replace("&nbsp;", " ").replace("&amp;", "&").strip()


def parse_number(raw: str) -> float | None:
    """A number, or ``None`` when the cell carries none.

    Blank, ``-`` and ``N/A`` mean absent. ``0`` means zero and is returned as
    ``0.0``, because a traded zero and an empty cell are different facts.
    """
    if raw is None:
        return None
    cleaned = raw.replace(",", "").replace("%", "").replace("+", "").strip()
    if cleaned in ("", "-", "--", "N/A", "n/a", "NA"):
        return None
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_trading_table(html: str) -> list[dict[str, Any]]:
    """Rows of the public trading table, as dictionaries of raw strings."""
    rows: list[dict[str, Any]] = []
    for index, block in enumerate(_ROW.findall(html)):
        cells = [_text(cell) for cell in _CELL.findall(block)]
        if len(cells) < len(EXPECTED_HEADERS):
            continue
        symbol = cells[1].strip()
        if not symbol or not re.fullmatch(r"[A-Z0-9.]+", symbol):
            continue
        rows.append(
            {
                "row_index": index,
                "company_name": cells[0],
                "symbol": symbol,
                "open": cells[2],
                "last": cells[3],
                "high": cells[4],
                "low": cells[5],
                "change": cells[6],
                "change_percent": cells[7],
                "volume": cells[8],
                "turnover": cells[9],
            }
        )
    if not rows:
        raise DirectFNParseError(
            "no trading rows found. The page may be an error page, or the "
            "table structure has changed."
        )
    return rows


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
    except Exception as error:  # noqa: BLE001 - a transport failure is a status
        return None, None, f"{type(error).__name__}: {error}"


class DirectFNProvider:
    """DirectFN's public EGX table. One request returns the whole market."""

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
        self.last_page_body: str | None = None

    @property
    def configured(self) -> bool:
        """Public: no credential exists to be missing."""
        return True

    def _pace(self) -> None:
        gap = self._min_interval - (self._clock() - self._last_request)
        if gap > 0:
            self._sleep(gap)
        self._last_request = self._clock()

    def fetch_snapshot(self) -> SnapshotResult:
        self.last_page_body = None
        html: str | None = None
        status_code: int | None = None
        detail = ""
        attempt = 0

        for attempt in range(1, self._retries + 2):
            self._pace()
            html, status_code, detail = self._fetch(TRADING_DATA_URL, self._timeout)
            if html is not None:
                break
            if status_code is not None and status_code not in _RETRYABLE_HTTP:
                break
            if attempt <= self._retries:
                self._sleep(self._backoff * attempt)

        if html is None:
            if status_code in (401,):
                status = ProviderStatus.NOT_CONFIGURED
            elif status_code in (402, 403):
                status = ProviderStatus.NOT_PERMITTED
            elif status_code == 404:
                status = ProviderStatus.INVALID_RESPONSE
            elif status_code == 429:
                status = ProviderStatus.RATE_LIMITED
            elif status_code is None and "timeout" in detail.lower():
                status = ProviderStatus.TIMEOUT
            else:
                status = ProviderStatus.TRANSPORT_ERROR
            return SnapshotResult(
                provider=self.name, status=status, detail=detail,
                source_url=TRADING_DATA_URL, attempts=attempt, http_status=status_code,
            )

        try:
            rows = parse_trading_table(html)
        except DirectFNParseError as error:
            return SnapshotResult(
                provider=self.name, status=ProviderStatus.SCHEMA_ERROR,
                detail=str(error), source_url=TRADING_DATA_URL,
                attempts=attempt, http_status=status_code,
            )

        self.last_page_body = html
        observations = self.to_observations(rows)
        return SnapshotResult(
            provider=self.name,
            status=ProviderStatus.OK,
            observations=tuple(observations),
            source_url=TRADING_DATA_URL,
            attempts=attempt,
            http_status=status_code,
            market_date=None,
            delay_class=DelayClass.UNDATED,
            detail=DELAY_NOTE,
        )

    def to_observations(
        self,
        rows: list[dict[str, Any]],
        *,
        ingestion_run_id: str = "",
        raw_record_reference: str = "",
    ) -> list[MarketObservation]:
        """Map raw rows to observations, resolving identity through the registry.

        A DirectFN symbol that OMIE has not registered is **skipped**, not
        invented: this adapter does not create securities, and a company name
        is never used to bind one.
        """
        retrieved = now_utc()
        out: list[MarketObservation] = []
        for row in rows:
            security = symbol_registry.resolve(row["symbol"])
            if security is None:
                continue
            mapping = security.for_vendor(PROVIDER_NAME)
            if mapping is None or mapping.ticker != row["symbol"]:
                continue
            out.append(
                MarketObservation(
                    canonical_symbol=security.canonical,
                    isin=security.isin,
                    provider=self.name,
                    provider_symbol=row["symbol"],
                    provider_name_raw=row["company_name"] or None,
                    market_date=None,
                    provider_timestamp=None,
                    retrieved_at=retrieved,
                    delay_class=DelayClass.UNDATED,
                    delay_note=DELAY_NOTE,
                    open=parse_number(row["open"]),
                    high=parse_number(row["high"]),
                    low=parse_number(row["low"]),
                    last=parse_number(row["last"]),
                    change=parse_number(row["change"]),
                    change_percent=parse_number(row["change_percent"]),
                    volume=parse_number(row["volume"]),
                    turnover=parse_number(row["turnover"]),
                    # Not published anywhere public -- left absent, never zero.
                    vwap=None,
                    best_bid_price=None,
                    best_bid_quantity=None,
                    best_ask_price=None,
                    best_ask_quantity=None,
                    last_trade_quantity=None,
                    currency="EGP",
                    source_url=TRADING_DATA_URL,
                    source_reference=f"tradingData.aspx table row {row['row_index']}",
                    ingestion_run_id=ingestion_run_id,
                    raw_record_reference=raw_record_reference,
                )
            )
        return out

    @staticmethod
    def documented_field_availability() -> dict[str, Availability]:
        """DirectFN's advertised delayed-feed fields against what arrives."""
        captured = {
            "symbol": True, "open": True, "high": True, "low": True,
            "last": True, "change": True, "change_percent": True,
            "volume": True, "turnover": True,
        }
        out: dict[str, Availability] = {}
        for name in DOCUMENTED_FIELDS:
            if name in captured:
                out[name] = Availability.ACTUALLY_CAPTURED
            else:
                # Advertised for the delayed product; absent from every public
                # page inspected on 2026-09-28.
                out[name] = Availability.NOT_PUBLIC
        return out
