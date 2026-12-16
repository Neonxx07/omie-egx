"""EODHD adapter — the EGX price source (Phase 4a).

Scraping ``egx.com.eg`` is **prohibited** by its own terms
(``docs/data-sources/egx.md``), so EGX prices come from a licensed vendor.
EODHD permits subscribers to *store, manipulate and analyse* the data
locally but forbids redistributing or displaying it; the consequences for
this project are recorded in ``docs/data-sources/eodhd.md``.

Credential handling is the delicate part. EODHD takes the API token as a
**query parameter**, so it lands in ``response.url`` and therefore in the
text of any ``raise_for_status`` error. Every exception raised from here is
scrubbed through ``core.credentials.redact``, the token is wrapped in a
``Secret`` that refuses to print itself, and it is never placed in the
``parameters`` written to the immutable experiment log.
"""

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Protocol

import requests

from core.credentials import Secret, redact, resolve_secret
from core.domain import Bar, ExperimentRun
from core.ingestion import CompletenessLedger
from core.runlog import run_bar_ingestion
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from egxdata.benchmark import BenchmarkValidation, validate_benchmark
from egxdata.calendar import non_trading_days

EODHD_EOD_URL = "https://eodhd.com/api/eod"
EODHD_SPLITS_URL = "https://eodhd.com/api/splits"

EODHD_API_KEY = "EODHD_API_KEY"

#: EODHD's exchange suffix for the Egyptian Exchange, e.g. ``COMI.EGX``.
EGX_SUFFIX = "EGX"

#: EODHD files indices under a **virtual exchange**, not under the exchange
#: whose market they measure. The EGX 30 is ``EGX30.INDX``; ``EGX30.EGX``
#: returns 404, as does ``CASE30.INDX`` under the index's former name.
#:
#: This cost real time to find, because the symbol is *undiscoverable*:
#: ``/api/search/EGX30`` returns ``[]``, so the vendor's own search denies
#: the existence of a symbol the vendor's own EOD endpoint serves. Recorded
#: here and in ``docs/data-sources/eodhd.md`` so nobody repeats the search
#: and concludes, as ADR 0030 did, that no EGX index is available.
INDX_SUFFIX = "INDX"

#: The EGX 30 — the benchmark the event study needs.
BENCHMARK_TICKER = "EGX30"

#: Sessions the free tier returns for ``EGX30.INDX`` (2025-08-24 to
#: 2026-08-20), measured. The market model needs 250 for its estimation
#: window, so the symbol being resolved does not make the study runnable.
#: Recorded as a constant so the shortfall is stated by the code that has it
#: rather than by a comment somewhere else.
BENCHMARK_FREE_TIER_SESSIONS = 243

VENUE = "EGX"

#: Recorded on every Bar this adapter produces, so the store can tell one
#: vendor from another (ADR 0032).
SOURCE = "EODHD"

MODEL_ID = "egx.eodhd_price_adapter"

#: Separate model id for benchmark ingestion, so the experiment log can tell
#: a benchmark pull from an equity pull without parsing parameters.
BENCHMARK_MODEL_ID = "egx.eodhd_benchmark_adapter"


class HttpResponse(Protocol):
    def raise_for_status(self) -> None: ...
    def json(self) -> Any: ...


class HttpClient(Protocol):
    """Mirrors ``requests.Session.get``'s actual shape closely enough that a
    real ``Session`` satisfies it structurally.

    ``timeout`` is declared with ``requests``' own ``TimeoutType`` rather
    than a plain ``float``, and as keyword-only. In ``requests`` it lives
    inside an ``Unpack[GetKwargs]`` TypedDict (PEP 692); declaring
    ``**kwargs: Any`` here would be *stronger* than what ``Session`` accepts
    — it only takes that TypedDict's keys — and a real ``Session`` would
    then fail to satisfy this Protocol.
    """

    def get(
        self,
        url: str,
        params: dict[str, str] | None = None,
        *,
        timeout: float | tuple[float | None, float | None] | None = None,
    ) -> HttpResponse: ...


class EodhdError(Exception):
    """An EODHD request failed. The message is always redacted.

    ``not_found`` is True when EODHD answered 404: it holds no such symbol (AIHC.EGX, 2026-12-08),
    which a caller can record once instead of retrying every night.
    """

    def __init__(self, message: str | None, *, not_found: bool = False) -> None:
        super().__init__(message)
        self.not_found = not_found


#: Keys EODHD uses to return a message instead of data. A free-tier request
#: outside the entitled window returns
#: ``[{"warning": "Data is limited by one year as you have free subscription"}]``
#: — a well-formed response carrying no prices, not a malformed row.
_VENDOR_MESSAGE_KEYS = ("warning", "error", "message", "Error", "Warning")

#: Cap on retained dropped-row samples, so a wholly unexpected payload cannot
#: put an unbounded blob into the immutable experiment log.
_MAX_DROPPED_SAMPLES = 10

_MAX_SAMPLE_CHARS = 300


@dataclass(frozen=True)
class DroppedRow:
    """A row that did not become a ``Bar``, and why.

    Counting drops without keeping their content made a vendor message
    indistinguishable from corrupt data: a free-tier window warning showed up
    only as ``rows_missing_fields: 1``, with the actual explanation
    discarded. ``content`` is redacted and truncated.
    """

    reason: str
    content: str


@dataclass(frozen=True)
class IngestionReport:
    """What a run found, beyond the row count.

    ``non_trading_day_dates`` exists because two-source reconciliation is
    unavailable (only one licensed source is subscribed), so calendar
    validation is one of the few automated correctness checks left. See
    ``docs/data-sources/eodhd.md`` §5.
    """

    symbol: str
    bars: list[Bar]
    non_trading_day_dates: list[date]
    vendor_messages: list[str]
    dropped_rows: list[DroppedRow]

    completeness: dict[str, object] = field(default_factory=dict)
    """The row accounting from :class:`core.ingestion.CompletenessLedger`.

    Present on every report so the invariant's result reaches the experiment
    log rather than only being checked and forgotten."""

    @property
    def rows_missing_fields(self) -> int:
        """How many rows were rejected -- the count, not the retained sample.

        ``dropped_rows`` is capped at ``_MAX_DROPPED_SAMPLES`` so a malformed
        payload cannot put an unbounded blob in the immutable log. Returning
        its length under-reported: 25 bad rows read as 10. The ledger counts
        every one (ADR 0034).
        """
        by_rule = self.completeness.get("rejections_by_rule")
        if not isinstance(by_rule, dict):
            return len(self.dropped_rows)
        # A vendor message carrying no prices is a rejection but not a
        # malformed row. Conflating them is the Phase 4a defect: "your
        # subscription does not cover this window" reading as a parse failure.
        return sum(
            count
            for rule, count in by_rule.items()
            if rule != "vendor_message_only" and isinstance(count, int)
        )


class EodhdAdapter:
    """Fetches EGX end-of-day bars from EODHD.

    ``api_key`` is resolved via ``core.credentials`` (OS keyring →
    environment → interactive prompt) unless one is passed in. There is no
    default and no hardcoded fallback.
    """

    def __init__(
        self,
        api_key: Secret | None = None,
        session: HttpClient | None = None,
        base_url: str = EODHD_EOD_URL,
        allow_prompt: bool = True,
    ) -> None:
        self._api_key = api_key or resolve_secret(EODHD_API_KEY, allow_prompt=allow_prompt)
        resolved_session: HttpClient = requests.Session() if session is None else session
        self._session = resolved_session
        self._base_url = base_url

    def __repr__(self) -> str:
        # Explicit, so a debugger or log line cannot surface the token via
        # the default dataclass-style representation.
        return f"EodhdAdapter(base_url={self._base_url!r}, api_key=Secret(***REDACTED***))"

    # ---- fetch ---------------------------------------------------------

    def fetch(
        self, ticker: str, start: date, end: date, suffix: str = EGX_SUFFIX
    ) -> IngestionReport:
        """Fetch one EGX symbol's daily bars over ``[start, end]``.

        ``suffix`` selects the EODHD exchange. It defaults to the equity
        exchange; indices need ``INDX_SUFFIX`` because EODHD files them under
        a virtual exchange rather than under EGX.

        ``knowledge_date`` is set to the bar's own ``effective_date``: an
        end-of-day print is knowable at that day's close. This is the same
        imputation the fixtures use (ADR 0004) and is an *assumption about
        the vendor*, not something EODHD asserts — it publishes no vintage
        metadata, so a later correction to a historical bar would overwrite
        silently rather than arriving as a new vintage. Recorded in
        ``docs/data-sources/eodhd.md`` §4.
        """
        symbol = f"{ticker}.{suffix}"
        payload = self._get(
            {
                "api_token": self._api_key.reveal(),
                "fmt": "json",
                "from": start.isoformat(),
                "to": end.isoformat(),
                "period": "d",
            },
            path=symbol,
        )

        if not isinstance(payload, list):
            raise EodhdError(f"expected a JSON array of bars for {symbol}, got {type(payload).__name__}")

        entity = EntityRef(ticker=ticker, venue=VENUE)
        bars: list[Bar] = []
        vendor_messages: list[str] = []
        dropped: list[DroppedRow] = []

        # Taken from the payload length, not accumulated in the loop: a loop
        # that skips an element would skip incrementing a counter too, and the
        # tally would agree with itself while being wrong (ADR 0034).
        ledger = CompletenessLedger(source=symbol, secret=self._api_key)
        ledger.receive(len(payload))

        for row in payload:
            message = self._vendor_message(row)
            if message is not None:
                # Not corrupt data: the vendor answering in prose. Recorded
                # separately so "your subscription does not cover this
                # window" never again looks like a parse failure.
                vendor_messages.append(message)

                # ...but a message does NOT mean the row has no data. EODHD
                # attaches the free-tier warning to the *last price row*,
                # OHLCV and all. Treating any message-bearing row as prose
                # silently discarded that session from every pull this
                # adapter has ever done -- which is why this project recorded
                # 242 available trading days when the vendor served 243
                # (ADR 0033). So fall through and try to build the bar; only
                # skip if there is genuinely nothing to build from.
                if not self._has_price_fields(row):
                    ledger.reject("vendor_message_only", message, row)
                    continue
                ledger.note(f"{message} (row carried prices and was used)")

            bar, reason = self._to_bar(entity, row)
            if bar is None:
                detail = reason or "unknown"
                ledger.reject(_rule_for(detail), detail, row)
                # The sample list is capped; the ledger's count is not. Before
                # the ledger existed, `rows_missing_fields` was the length of
                # this capped list, so an eleventh malformed row went missing
                # from the accounting as well as from the store.
                if len(dropped) < _MAX_DROPPED_SAMPLES:
                    dropped.append(DroppedRow(reason=detail, content=self._sample(row)))
                continue
            ledger.accept()
            bars.append(bar)

        # Before returning anything. A report that has already been built is a
        # report somebody can use.
        ledger.verify()

        bars.sort(key=lambda b: b.effective_date)
        return IngestionReport(
            symbol=symbol,
            bars=bars,
            non_trading_day_dates=non_trading_days([b.effective_date for b in bars]),
            vendor_messages=vendor_messages,
            dropped_rows=dropped,
            completeness=ledger.summary(),
        )

    @staticmethod
    def _has_price_fields(row: Any) -> bool:
        """Whether a row carries the fields a bar needs at all.

        Kept separate from ``_to_bar``'s validation so that "this row is
        prose" and "this row is malformed" stay distinguishable: the first is
        the vendor talking, the second is a data problem, and conflating them
        is what hid the dropped session.
        """
        return isinstance(row, dict) and all(
            field in row for field in ("date", "close", "volume")
        )

    @staticmethod
    def _vendor_message(row: Any) -> str | None:
        if not isinstance(row, dict):
            return None
        for key in _VENDOR_MESSAGE_KEYS:
            value = row.get(key)
            if isinstance(value, str) and value.strip():
                return f"{key}: {value.strip()}"
        return None

    def _sample(self, row: Any) -> str:
        """A redacted, truncated rendering of a row, safe for the log."""
        try:
            rendered = json.dumps(row, default=str, sort_keys=True)
        except (TypeError, ValueError):
            rendered = repr(row)
        if len(rendered) > _MAX_SAMPLE_CHARS:
            rendered = rendered[:_MAX_SAMPLE_CHARS] + "…"
        return redact(rendered, self._api_key)

    def _to_bar(self, entity: EntityRef, row: Any) -> tuple[Bar | None, str | None]:
        """Returns the bar, or ``None`` plus the reason it could not be built.

        A row is never coerced into a bar: a fabricated ``0.0`` close would
        enter the store as a real price.
        """
        if not isinstance(row, dict):
            return None, f"row is {type(row).__name__}, expected an object"

        missing = [field for field in ("date", "close", "volume") if field not in row]
        if missing:
            return None, f"missing required field(s): {', '.join(missing)}"

        try:
            effective = date.fromisoformat(row["date"])
        except (TypeError, ValueError):
            return None, f"unparseable date: {row['date']!r}"

        try:
            close = float(row["close"])
            volume = int(row["volume"])
        except (TypeError, ValueError):
            return None, f"unparseable close/volume: close={row['close']!r}, volume={row['volume']!r}"

        return (
            self._build_bar(entity, effective, close, volume, row),
            None,
        )

    @staticmethod
    def _build_bar(
        entity: EntityRef, effective: date, close: float, volume: int, row: dict[str, Any]
    ) -> Bar:
        return Bar(
            entity=entity,
            effective_date=effective,
            knowledge_date=effective,
            open=float(row.get("open", close)),
            high=float(row.get("high", close)),
            low=float(row.get("low", close)),
            # Raw traded close, not EODHD's `adjusted_close`. The brief (§3)
            # requires corporate actions from MCDR for a correct adjusted
            # series; adopting a vendor's undisclosed adjustment methodology
            # instead would silently invalidate any event study built on it.
            close=close,
            volume=volume,
            currency=Currency.EGP,
            # EODHD end-of-day data carries no halt or limit information.
            # halt_flag is inferred from zero volume -- the observable
            # signature of a day on which nothing traded. limit_hit CANNOT be
            # determined from EOD data at all and is therefore UNKNOWN, not
            # known-false. See docs/data-sources/eodhd.md §4 -- downstream
            # event studies must not treat False here as evidence.
            halt_flag=volume == 0,
            limit_hit=False,
            source=SOURCE,
        )

    def _get(self, params: dict[str, str], path: str, base_url: str | None = None) -> Any:
        url = f"{base_url or self._base_url}/{path}"
        failure: str | None = None
        response: Any = None
        try:
            response = self._session.get(url, params=params, timeout=30)
            response.raise_for_status()
            return response.json()
        except Exception as exc:  # noqa: BLE001 -- re-raised redacted below
            # Only the redacted text escapes this block. The original
            # exception object is not retained.
            failure = redact(f"EODHD request failed for {path}: {exc}", self._api_key)
            not_found = getattr(response, "status_code", None) == 404

        # Raised *outside* the except block on purpose. `raise ... from None`
        # clears __cause__ but leaves __context__ pointing at the original
        # exception -- which still holds the unredacted URL, including the
        # api_token. Traceback printing hides it, but error-reporting SDKs
        # and debuggers walk the chain regardless. Raising here means there
        # is no active exception to attach, so __context__ is None and the
        # key is unreachable.
        raise EodhdError(failure, not_found=not_found)

    # ---- run -----------------------------------------------------------

    def run(self, store: BitemporalStore, ticker: str, start: date, end: date) -> ExperimentRun:
        """Fetch, seed and log. The credential is deliberately absent from
        ``parameters``, which is written verbatim into the immutable
        experiment log."""
        report_holder: dict[str, IngestionReport] = {}

        def fetch() -> list[Bar]:
            report = self.fetch(ticker, start, end)
            report_holder["report"] = report
            return report.bars

        run = run_bar_ingestion(
            store,
            model_id=MODEL_ID,
            parameters={
                "ticker": ticker,
                "venue": VENUE,
                "source": "EODHD",
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
            fetch=fetch,
            # A callable, evaluated after the fetch -- see run_bar_ingestion.
            findings=lambda: _quality_findings(report_holder.get("report")),
        )
        return run


    def fetch_benchmark(
        self, start: date, end: date, ticker: str = BENCHMARK_TICKER
    ) -> IngestionReport:
        """Fetch the EGX 30 index series from EODHD's ``INDX`` exchange.

        Two properties of index rows differ from equity rows and are recorded
        rather than smoothed over:

        * ``volume`` carries aggregate constituent turnover, not the index's
          own (an index does not trade). It is populated on every one of the
          243 sessions the free tier serves, so the ``halt_flag`` inference
          from zero volume never fires here — but if it ever did it would be
          wrong, and because the benchmark defines the trading grid a
          spurious halt would silently shrink the grid for every security.
        * ``close`` is an index *level* in points, not a price in EGP. It is
          stored with ``Currency.EGP`` because ``Bar`` requires a currency,
          which overstates what the number is. Harmless while the benchmark
          is only ever used to compute returns — a ratio of two levels is
          dimensionless — and wrong the moment anything sums or converts it.
        """
        return self.fetch(ticker, start, end, suffix=INDX_SUFFIX)

    def fetch_splits(self, ticker: str, suffix: str = EGX_SUFFIX) -> list[tuple[date, float]]:
        """EODHD's split calendar for one symbol: ``[(ex_date, new_per_old)]``.

        Measured 2026-08-24 on the free key: served in full, without the
        one-year cap on prices (``docs/data-sources/eodhd-tiers.md``). EGX
        bonus issues appear here as splits. Rights issues do not. 23% of
        audited events carry an artifact, so a caller checks each against the
        raw price step before applying it. One request.
        """
        payload = self._get({"api_token": self._api_key.reveal(), "fmt": "json"},
                            path=f"{ticker}.{suffix}", base_url=EODHD_SPLITS_URL)
        if not isinstance(payload, list):
            raise EodhdError(f"expected a JSON array of splits for {ticker}, got {type(payload).__name__}")
        out: list[tuple[date, float]] = []
        for row in payload:
            try:
                new, _, old = str(row["split"]).partition("/")
                factor = float(new) / float(old)
                out.append((date.fromisoformat(str(row["date"])[:10]), factor))
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                continue
        return sorted(out)

    def fetch_forex(self, symbol: str) -> IngestionReport:
        """Fetch a forex pair, e.g. ``USDEGP.FOREX``.

        EODHD files currency pairs under a ``FOREX`` virtual exchange, the
        same pattern as indices under ``INDX``. Forex rows carry no volume, so
        the zero-volume ``halt_flag`` inference fires on every one of them --
        harmless for a reference series nothing computes a session return
        from, and recorded here so it is not mistaken for a data problem.
        """
        pair, _, suffix = symbol.partition(".")
        return self.fetch(pair, date(1990, 1, 1), date.today(), suffix=suffix or "FOREX")

    def run_benchmark(
        self,
        store: BitemporalStore,
        start: date,
        end: date,
        ticker: str = BENCHMARK_TICKER,
    ) -> tuple[ExperimentRun, BenchmarkValidation]:
        """Fetch, validate, seed and log the benchmark.

        The validation runs on every ingestion and its outcome goes into the
        experiment log, so a series that fails an anchor leaves a permanent
        record rather than a console message somebody missed. Validation does
        **not** gate seeding: the bars are stored either way, because a
        quarantined series that can be inspected is more useful than one that
        was thrown away, and the log says what it is.
        """
        holder: dict[str, IngestionReport] = {}

        def fetch() -> list[Bar]:
            report = self.fetch_benchmark(start, end, ticker=ticker)
            holder["report"] = report
            return report.bars

        def findings() -> dict[str, Any]:
            report = holder.get("report")
            base = _quality_findings(report)
            bars = report.bars if report else []
            base["benchmark_validation"] = validate_benchmark(
                f"{ticker}.{INDX_SUFFIX}", bars
            ).summary()
            base["estimation_window_shortfall"] = _shortfall(len(bars))
            return base

        run = run_bar_ingestion(
            store,
            model_id=BENCHMARK_MODEL_ID,
            parameters={
                "ticker": ticker,
                "venue": VENUE,
                "source": SOURCE,
                "exchange_suffix": INDX_SUFFIX,
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
            fetch=fetch,
            findings=findings,
        )
        report = holder.get("report")
        validation = validate_benchmark(
            f"{ticker}.{INDX_SUFFIX}", report.bars if report else []
        )
        return run, validation


def _shortfall(sessions: int, required: int = 250) -> dict[str, Any]:
    """What the ingested length means for the estimation window.

    Stated as a computed record rather than prose so it cannot drift out of
    step with what was actually ingested.
    """
    return {
        "sessions_ingested": sessions,
        "sessions_required": required,
        "short_by": max(0, required - sessions),
        "sufficient": sessions >= required,
        "note": (
            "the symbol is resolved; the history is not. A paid tier is the remaining "
            "gap and is not worked around"
        ),
    }


def _rule_for(reason: str) -> str:
    """Map a human-readable rejection reason to a stable rule identifier.

    Counts grouped by prose drift as the prose is reworded; grouped by rule
    they stay comparable across runs.
    """
    if "missing required field" in reason:
        return "missing_required_field"
    if "unparseable date" in reason:
        return "unparseable_date"
    if "unparseable close/volume" in reason:
        return "unparseable_close_or_volume"
    if "expected an object" in reason:
        return "row_not_an_object"
    return "unclassified"


def _quality_findings(report: IngestionReport | None) -> dict[str, Any]:
    if report is None:
        return {}
    return {
        "non_trading_day_rows": len(report.non_trading_day_dates),
        "non_trading_day_dates": [d.isoformat() for d in report.non_trading_day_dates],
        "rows_dropped": report.rows_missing_fields,
        # The content, not just the count. A vendor message such as a
        # free-tier window limit previously showed up only as a number, with
        # the explanation discarded.
        "dropped_row_samples": [
            {"reason": r.reason, "content": r.content} for r in report.dropped_rows
        ],
        "vendor_messages": report.vendor_messages,
        "reconciliation": "single-source; no cross-vendor check performed",
        "completeness": report.completeness,
    }


def default_history_window(today: date, years: int = 15) -> tuple[date, date]:
    """A conservative default range for a first pull."""
    return today - timedelta(days=365 * years), today
