"""Daily-bar providers: Yahoo, Alpha Vantage, Finnhub, EGID.

All four share one behaviour worth stating once. **A provider only requests a
ticker `egxdata.symbols` has verified for it.** There is no format
construction and no candidate list — the pattern `7ashraf/borsa` uses, and
which ADR 0039 rejected with evidence: Alpha Vantage's `SYMBOL_SEARCH` for
`COMI` returns a US commodity index fund and a Canadian REIT, so a
try-until-something-answers resolver binds CIB to a Canadian REIT and reports
success.

So an unverified mapping is `SYMBOL_UNSUPPORTED`, not an attempt. Raising the
number of usable providers means verifying mappings, not loosening the
resolver.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timezone
from typing import Any, Callable

import requests

from egxdata import symbols
from egxdata.providers.base import (
    DailyQuote,
    ProviderResult,
    ProviderStatus,
    now_utc,
)

EXCHANGE = "EGX"


def _unsupported(provider: str, canonical: str, error: Exception) -> ProviderResult:
    return ProviderResult(
        provider=provider,
        status=ProviderStatus.SYMBOL_UNSUPPORTED,
        detail=(
            f"no verified {provider} ticker for {canonical!r}: {error}. "
            "Register one in egxdata.symbols with its evidence; do not try "
            "candidate formats until one answers."
        ),
    )


def _security_id(canonical: str) -> str | None:
    try:
        return symbols.get(canonical).isin
    except symbols.UnknownSecurity:
        return None


# ------------------------------------------------------------------- Yahoo


class YahooProvider:
    """yfinance. No key, widest EGX coverage, weakest terms.

    `docs/data-sources/yahoo.md` records the terms position: the endpoint is
    undocumented and access is unofficial. It stays first in priority for
    coverage, not for authority.
    """

    name = "yahoo"

    def __init__(self, ticker_factory: Callable[[str], Any] | None = None) -> None:
        self._ticker_factory = ticker_factory

    @property
    def configured(self) -> bool:
        return True

    def _factory(self) -> Callable[[str], Any]:
        if self._ticker_factory is not None:
            return self._ticker_factory
        # Lazily imported: a heavy dependency on a path tests never take.
        import yfinance  # type: ignore[import-untyped]

        def make(symbol: str) -> Any:
            return yfinance.Ticker(symbol)

        return make

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        try:
            ticker = symbols.require(canonical, symbols.YAHOO)
        except (symbols.TickerNotVerified, symbols.UnknownSecurity) as error:
            return _unsupported(self.name, canonical, error)

        frame = self._factory()(ticker).history(
            start=start.isoformat(),
            end=date.fromordinal(end.toordinal() + 1).isoformat(),
            auto_adjust=False,
        )
        retrieved = now_utc()
        security_id = _security_id(canonical)
        quotes: list[DailyQuote] = []
        for index, row in frame.iterrows():
            on = index.date() if hasattr(index, "date") else index
            quotes.append(
                DailyQuote(
                    symbol=canonical,
                    security_id=security_id,
                    exchange=EXCHANGE,
                    on=on,
                    open=_float(row.get("Open")),
                    high=_float(row.get("High")),
                    low=_float(row.get("Low")),
                    close=_float(row.get("Close")),
                    adjusted_close=_float(row.get("Adj Close")),
                    volume=_float(row.get("Volume")),
                    turnover=None,   # Yahoo does not carry traded value
                    trades=None,     # nor trade counts
                    source=self.name,
                    retrieved_at=retrieved,
                )
            )
        if not quotes:
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.INCOMPLETE,
                detail=f"{ticker} returned no rows for {start}..{end}",
                requested=(start, end),
            )
        return ProviderResult(
            provider=self.name,
            status=ProviderStatus.OK,
            quotes=tuple(quotes),
            detail=f"{len(quotes)} rows for {ticker}",
            requested=(start, end),
        )


def _float(value: object) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if out != out else out  # NaN stays missing, never becomes 0.0


# ----------------------------------------------------------- Alpha Vantage


class AlphaVantageProvider:
    """Optional. 25 requests/day and 1/second on the free tier, measured
    2026-09-20 — which rules it out as a backfill source and leaves it useful
    as a corroborating spot-check."""

    name = "alpha_vantage"
    ENV_KEY = "ALPHAVANTAGE_API_KEY"
    URL = "https://www.alphavantage.co/query"

    def __init__(self, api_key: str | None = None, session: Any | None = None) -> None:
        self._api_key = api_key or os.environ.get(self.ENV_KEY)
        self._session = session or requests.Session()

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        if not self.configured:
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.NOT_CONFIGURED,
                detail=f"set {self.ENV_KEY} to enable this provider",
            )
        try:
            ticker = symbols.require(canonical, symbols.ALPHA_VANTAGE)
        except (symbols.TickerNotVerified, symbols.UnknownSecurity) as error:
            return _unsupported(self.name, canonical, error)

        response = self._session.get(
            self.URL,
            params={
                "function": "TIME_SERIES_DAILY",
                "symbol": ticker,
                "outputsize": "full",
                "apikey": self._api_key,
            },
            timeout=30,
        )
        payload = response.json()

        # Alpha Vantage answers 200 for failures; the body is the status.
        if "Error Message" in payload:
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.SYMBOL_UNSUPPORTED,
                detail=str(payload["Error Message"]),
            )
        if "Information" in payload or "Note" in payload:
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.RATE_LIMITED,
                detail=str(payload.get("Information") or payload.get("Note")),
            )
        series = payload.get("Time Series (Daily)")
        if not isinstance(series, dict):
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.INCOMPLETE,
                detail=f"unexpected payload keys: {sorted(payload)[:6]}",
            )

        retrieved = now_utc()
        security_id = _security_id(canonical)
        quotes = []
        for day, row in sorted(series.items()):
            on = date.fromisoformat(day)
            if not (start <= on <= end):
                continue
            quotes.append(
                DailyQuote(
                    symbol=canonical, security_id=security_id, exchange=EXCHANGE, on=on,
                    open=_float(row.get("1. open")), high=_float(row.get("2. high")),
                    low=_float(row.get("3. low")), close=_float(row.get("4. close")),
                    adjusted_close=None, volume=_float(row.get("5. volume")),
                    turnover=None, trades=None,
                    source=self.name, retrieved_at=retrieved,
                )
            )
        return ProviderResult(
            provider=self.name,
            status=ProviderStatus.OK if quotes else ProviderStatus.INCOMPLETE,
            quotes=tuple(quotes),
            detail=f"{len(quotes)} rows in window for {ticker}",
            requested=(start, end),
        )


# ------------------------------------------------------------------ Finnhub


class FinnhubProvider:
    """Optional. No verified EGX mapping exists yet, so this reports
    `SYMBOL_UNSUPPORTED` until one is registered — which is the correct
    answer, not a gap in the implementation."""

    name = "finnhub"
    ENV_KEY = "FINNHUB_API_KEY"
    URL = "https://finnhub.io/api/v1/stock/candle"
    VENDOR = "finnhub"

    def __init__(self, api_key: str | None = None, session: Any | None = None) -> None:
        self._api_key = api_key or os.environ.get(self.ENV_KEY)
        self._session = session or requests.Session()

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        if not self.configured:
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.NOT_CONFIGURED,
                detail=f"set {self.ENV_KEY} to enable this provider",
            )
        try:
            ticker = symbols.require(canonical, self.VENDOR)
        except (symbols.TickerNotVerified, symbols.UnknownSecurity) as error:
            return _unsupported(self.name, canonical, error)

        response = self._session.get(
            self.URL,
            params={
                "symbol": ticker,
                "resolution": "D",
                "from": int(datetime.combine(start, time.min, timezone.utc).timestamp()),
                "to": int(datetime.combine(end, time.max, timezone.utc).timestamp()),
                "token": self._api_key,
            },
            timeout=30,
        )
        if getattr(response, "status_code", 200) == 429:
            return ProviderResult(
                provider=self.name, status=ProviderStatus.RATE_LIMITED,
                detail="HTTP 429 from Finnhub",
            )
        payload = response.json()
        if payload.get("s") != "ok":
            return ProviderResult(
                provider=self.name, status=ProviderStatus.SYMBOL_UNSUPPORTED,
                detail=f"Finnhub status {payload.get('s')!r} for {ticker}",
            )

        retrieved = now_utc()
        security_id = _security_id(canonical)
        stamps = payload.get("t") or []
        quotes = []
        for i, stamp in enumerate(stamps):
            on = datetime.fromtimestamp(stamp, tz=timezone.utc).date()
            quotes.append(
                DailyQuote(
                    symbol=canonical, security_id=security_id, exchange=EXCHANGE, on=on,
                    open=_at(payload.get("o"), i), high=_at(payload.get("h"), i),
                    low=_at(payload.get("l"), i), close=_at(payload.get("c"), i),
                    adjusted_close=None, volume=_at(payload.get("v"), i),
                    turnover=None, trades=None,
                    source=self.name, retrieved_at=retrieved,
                )
            )
        return ProviderResult(
            provider=self.name,
            status=ProviderStatus.OK if quotes else ProviderStatus.INCOMPLETE,
            quotes=tuple(quotes), detail=f"{len(quotes)} rows for {ticker}",
            requested=(start, end),
        )


def _at(series: object, index: int) -> float | None:
    if not isinstance(series, list) or index >= len(series):
        return None
    return _float(series[index])


# --------------------------------------------------------------------- EGID


class EgidProvider:
    """EGID's authenticated feed — the interface, deliberately inert.

    EGID is EGX's wholly owned data subsidiary and "the sole authorized data
    provider for EGX market data". Its OpenAPI document declares Bearer
    security on all 119 paths, and `/api/Settings/GetToken` takes a username
    and password issued by EGID (ADR 0038).

    **This provider never authenticates without credentials and never guesses
    them.** Without `EGID_USERNAME` and `EGID_PASSWORD` it reports
    `NOT_CONFIGURED` and makes no request at all. The interface exists so
    enabling it later is configuration rather than design.

    The historical endpoints — `GetSymbolHistory`, `GetSymbolHistories`,
    `GetSymbolsChartByDateRange`, `GetIndexHistory` — are recorded here as the
    intended surface. None has been called; all returned 401 anonymously.
    """

    name = "egid"
    ENV_USERNAME = "EGID_USERNAME"
    ENV_PASSWORD = "EGID_PASSWORD"
    BASE_URL = "https://ticker.egidegypt.com"
    TOKEN_PATH = "/api/Settings/GetToken"
    HISTORY_PATHS = (
        "/api/Feed/GetSymbolHistory",
        "/api/Feed/GetSymbolHistories",
        "/api/Feed/GetSymbolsChartByDateRange",
        "/api/Feed/GetIndexHistory",
    )

    def __init__(self, username: str | None = None, password: str | None = None) -> None:
        self._username = username or os.environ.get(self.ENV_USERNAME)
        self._password = password or os.environ.get(self.ENV_PASSWORD)

    @property
    def configured(self) -> bool:
        return bool(self._username and self._password)

    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult:
        if not self.configured:
            return ProviderResult(
                provider=self.name,
                status=ProviderStatus.NOT_CONFIGURED,
                detail=(
                    f"set {self.ENV_USERNAME} and {self.ENV_PASSWORD} to enable. "
                    "Credentials are issued by EGID through a sales process; there "
                    "is no self-service registration (ADR 0038)."
                ),
            )
        return ProviderResult(
            provider=self.name,
            status=ProviderStatus.NOT_PERMITTED,
            detail=(
                "credentials are present but the EGID transport is intentionally "
                "unimplemented. No EGID endpoint has ever been called successfully "
                "by this project, so the request and response shapes are unverified "
                "and any implementation would be guesswork. Implement against the "
                f"published OpenAPI document once a credential exists: {self.TOKEN_PATH} "
                f"then one of {', '.join(self.HISTORY_PATHS)}."
            ),
        )
