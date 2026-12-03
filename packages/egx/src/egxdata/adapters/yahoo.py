"""Yahoo Finance adapter for EGX (`.CA` suffix), via ``yfinance``.

A second, independent price source alongside EODHD — which is what finally
makes ``docs/BRIEF.md`` §4's two-source reconciliation possible.

**Yahoo does not publish a raw traded price.** Every price column it returns
is back-adjusted, which was verified rather than assumed (ADR 0029):

===================  ================  ==================
Column               splits adjusted?  dividends adjusted?
===================  ================  ==================
``Close``            **yes**           no
``Adj Close``        yes               **yes**
``Close`` (auto)     yes               yes
===================  ================  ==================

That matters for two reasons.

First, **back-adjusted series are not point-in-time stable.** When a new
split occurs, every historical value changes retroactively — the ``Close``
for 2020 that Yahoo returns today is not the one it returned last year. A
store whose whole purpose is recording what was true when cannot hold a
column that silently rewrites its own history.

Second, our EODHD adapter stores the **raw** traded close, because
``docs/BRIEF.md`` §3 requires corporate actions from a documented source
rather than a vendor's undisclosed adjustment. Storing Yahoo's adjusted
close beside EODHD's raw close would make the two sources look permanently
in disagreement when they are simply different quantities.

So this adapter **reconstructs the raw price** by inverting Yahoo's own
split adjustment: ``raw(t) = Close(t) × Π(split ratios strictly after t)``.
Yahoo publishes the ratios, so this uses its data rather than guessing. The
reconstruction was checked against EODHD's independently-sourced raw closes
and agreed to the cent on every overlapping date.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from core.domain import Bar, CorporateAction, CorporateActionType, ExperimentRun
from core.ingestion import CompletenessLedger
from core.runlog import run_bar_ingestion
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from egxdata.calendar import non_trading_days

YAHOO_SUFFIX = "CA"
VENUE = "EGX"
SOURCE = "YAHOO"

MODEL_ID = "egx.yahoo_price_adapter"
CORPORATE_ACTION_MODEL_ID = "egx.yahoo_corporate_actions"

#: Yahoo reports a split as a *ratio* (1.1 = a 10% bonus issue). A ratio of
#: exactly 1.0 is a no-op and is discarded rather than stored as an action.
_NO_OP_RATIO = 1.0


class TickerLike(Protocol):
    """The slice of ``yfinance.Ticker`` this adapter uses.

    Narrow on purpose: tests inject a fake, so the suite needs no network
    and no live Yahoo dependency.
    """

    def history(self, period: str = ..., auto_adjust: bool = ..., **kwargs: Any) -> Any: ...

    @property
    def actions(self) -> Any: ...


class TickerFactory(Protocol):
    def __call__(self, symbol: str) -> TickerLike: ...


class YahooError(Exception):
    """A Yahoo request failed or returned something unusable."""


@dataclass(frozen=True)
class YahooIngestion:
    """What one fetch produced, including what it refused to produce."""

    symbol: str
    bars: list[Bar]
    corporate_actions: list[CorporateAction]
    non_trading_day_dates: list[date] = field(default_factory=list)
    dropped_rows: list[str] = field(default_factory=list)
    split_ratios: dict[date, float] = field(default_factory=dict)
    completeness: dict[str, object] = field(default_factory=dict)
    """Row accounting (ADR 0034). Yahoo previously recorded drops as bare
    strings, which named neither the rule nor the row's content."""

    @property
    def raw_reconstruction_applied(self) -> bool:
        return bool(self.split_ratios)


def _row_content(effective: date, row: Any) -> dict[str, Any]:
    """A row rendered for the rejection record. Yahoo carries no credentials,
    but the content still has to be *recorded* -- a bare reason string names
    neither what arrived nor which rule fired (ADR 0034)."""
    fields = ("Open", "High", "Low", "Close", "Volume")
    rendered: dict[str, Any] = {"date": effective.isoformat()}
    for name in fields:
        try:
            rendered[name] = row.get(name)
        except Exception:  # noqa: BLE001 - a malformed row must still render
            rendered[name] = "<unreadable>"
    return rendered


def _to_date(value: Any) -> date:
    """Yahoo indexes are tz-aware timestamps; the store keys on trading
    dates. Converted via the timestamp's own date rather than by UTC
    normalisation, which would shift EET sessions across midnight."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


class YahooAdapter:
    """Fetches EGX bars and corporate actions from Yahoo Finance.

    No credential is required, which is itself worth noting: this is an
    undocumented endpoint accessed through a third-party library, not a
    licensed feed. See ``docs/data-sources/yahoo.md`` for the terms
    position, which is materially weaker than EODHD's.
    """

    def __init__(self, ticker_factory: TickerFactory | None = None) -> None:
        if ticker_factory is None:
            # yfinance ships no type information, so the concrete Ticker is
            # adapted to the narrow TickerLike Protocol at this one boundary
            # rather than letting Any leak through the module.
            import yfinance  # type: ignore[import-untyped]

            def _make(symbol: str) -> TickerLike:
                ticker: TickerLike = yfinance.Ticker(symbol)
                return ticker

            ticker_factory = _make
        self._ticker_factory = ticker_factory

    def _symbol(self, ticker: str) -> str:
        return f"{ticker}.{YAHOO_SUFFIX}"

    # ---- corporate actions ---------------------------------------------

    def fetch_corporate_actions(self, ticker: str) -> list[CorporateAction]:
        """Dividends and splits, as ``CorporateAction`` rows.

        This is the priority output of the adapter. Without corporate
        actions an adjusted price series cannot be built, and an event study
        on unadjusted prices reads a bonus issue as a violent price move
        that never happened.

        ``knowledge_date`` is set to the action's own effective date. Yahoo
        publishes no announcement date, so the date an action took effect is
        the earliest instant we can defend as "known" — an assumption
        recorded here and in ``docs/data-sources/yahoo.md`` rather than
        buried. It is conservative for ex-dividend dates (widely announced
        beforehand) and therefore *understates* what the market knew, which
        is the safe direction for a leakage guarantee.
        """
        entity = EntityRef(ticker=ticker, venue=VENUE)
        frame = self._ticker_factory(self._symbol(ticker)).actions
        if frame is None or len(frame) == 0:
            return []

        actions: list[CorporateAction] = []
        for index, row in frame.iterrows():
            effective = _to_date(index)
            knowledge = datetime.combine(effective, datetime.min.time())

            dividend = float(row.get("Dividends", 0.0) or 0.0)
            if dividend > 0.0:
                actions.append(
                    CorporateAction(
                        entity=entity,
                        action_type=CorporateActionType.REGULAR_DIVIDEND,
                        effective_date=effective,
                        knowledge_date=knowledge,
                        source=SOURCE,
                        ratio_or_amount=dividend,
                    )
                )

            ratio = float(row.get("Stock Splits", 0.0) or 0.0)
            if ratio > 0.0 and ratio != _NO_OP_RATIO:
                actions.append(
                    CorporateAction(
                        entity=entity,
                        # Yahoo reports bonus issues and stock splits through
                        # the same field and does not distinguish them. A
                        # ratio above 1 increases the share count either way,
                        # so the price adjustment is identical; the label is
                        # the honest limit of what the source supports.
                        action_type=(
                            CorporateActionType.STOCK_SPLIT
                            if ratio > _NO_OP_RATIO
                            else CorporateActionType.REVERSE_SPLIT
                        ),
                        effective_date=effective,
                        knowledge_date=knowledge,
                        source=SOURCE,
                        ratio_or_amount=ratio,
                    )
                )
        return sorted(actions, key=lambda a: (a.effective_date, a.action_type.value))

    # ---- prices ---------------------------------------------------------

    def fetch(self, ticker: str, period: str = "max") -> YahooIngestion:
        """Fetch bars, reconstructing the raw traded price.

        Raises ``YahooError`` rather than returning an adjusted series
        labelled as raw: silently storing a different quantity under the
        same name is the failure this whole module exists to avoid.
        """
        symbol = self._symbol(ticker)
        handle = self._ticker_factory(symbol)
        try:
            frame = handle.history(period=period, auto_adjust=False)
        except Exception as exc:  # noqa: BLE001
            raise YahooError(f"Yahoo history request failed for {symbol}: {exc}") from None

        if frame is None or len(frame) == 0:
            raise YahooError(f"Yahoo returned no rows for {symbol}")
        if "Close" not in frame.columns:
            raise YahooError(f"Yahoo response for {symbol} has no Close column")

        actions = self.fetch_corporate_actions(ticker)
        split_ratios = {
            a.effective_date: float(a.ratio_or_amount or 1.0)
            for a in actions
            if a.action_type in (CorporateActionType.STOCK_SPLIT, CorporateActionType.REVERSE_SPLIT)
        }

        entity = EntityRef(ticker=ticker, venue=VENUE)
        bars: list[Bar] = []
        dropped: list[str] = []
        ledger = CompletenessLedger(source=symbol)
        ledger.receive(len(frame))

        for index, row in frame.iterrows():
            effective = _to_date(index)
            try:
                close = float(row["Close"])
                volume = int(row.get("Volume", 0) or 0)
            except (TypeError, ValueError):
                dropped.append(f"{effective}: unparseable Close/Volume")
                ledger.reject(
                    "unparseable_close_or_volume",
                    f"{effective}: unparseable Close/Volume",
                    _row_content(effective, row),
                )
                continue
            if close <= 0.0:
                dropped.append(f"{effective}: non-positive Close {close!r}")
                ledger.reject(
                    "non_positive_close",
                    f"{effective}: non-positive Close {close!r}",
                    _row_content(effective, row),
                )
                continue

            factor = _cumulative_split_factor(effective, split_ratios)
            bars.append(
                Bar(
                    entity=entity,
                    effective_date=effective,
                    knowledge_date=effective,
                    open=_raw(row.get("Open"), close, factor),
                    high=_raw(row.get("High"), close, factor),
                    low=_raw(row.get("Low"), close, factor),
                    close=close * factor,
                    volume=volume,
                    currency=Currency.EGP,
                    # Yahoo publishes no halt or limit information. Zero
                    # volume is the observable signature of a session in
                    # which nothing traded; limit_hit is UNKNOWN, not
                    # known-false, exactly as for EODHD.
                    halt_flag=volume == 0,
                    limit_hit=False,
                    source=SOURCE,
                )
            )
            ledger.accept()

        ledger.verify()

        bars.sort(key=lambda b: b.effective_date)
        return YahooIngestion(
            symbol=symbol,
            bars=bars,
            corporate_actions=actions,
            non_trading_day_dates=non_trading_days([b.effective_date for b in bars]),
            dropped_rows=dropped,
            split_ratios=split_ratios,
            completeness=ledger.summary(),
        )

    # ---- run -------------------------------------------------------------

    def run(self, store: BitemporalStore, ticker: str, period: str = "max") -> ExperimentRun:
        """Fetch, seed bars **and corporate actions**, and log.

        Corporate actions are seeded in the same run as the prices they
        adjust. Ingesting prices without them would leave the store holding
        a series nothing can safely compute a return from.
        """
        holder: dict[str, YahooIngestion] = {}

        def fetch() -> list[Bar]:
            result = self.fetch(ticker, period=period)
            holder["result"] = result
            store.seed_corporate_actions(result.corporate_actions)
            return result.bars

        return run_bar_ingestion(
            store,
            model_id=MODEL_ID,
            parameters={
                "ticker": ticker,
                "venue": VENUE,
                "source": SOURCE,
                "period": period,
            },
            fetch=fetch,
            findings=lambda: _findings(holder.get("result")),
        )


def _raw(value: Any, fallback: float, factor: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = fallback
    if parsed <= 0.0:
        parsed = fallback
    return parsed * factor


def _cumulative_split_factor(day: date, split_ratios: dict[date, float]) -> float:
    """Product of split ratios taking effect strictly after ``day``.

    Multiplying a back-adjusted price by this recovers the price as it
    actually traded. Ratios *on* ``day`` are excluded: Yahoo's adjustment
    applies from the effective date onward, so that day's own price is
    already post-split.
    """
    factor = 1.0
    for effective, ratio in split_ratios.items():
        if effective > day:
            factor *= ratio
    return factor


def _findings(result: YahooIngestion | None) -> dict[str, Any]:
    if result is None:
        return {}
    return {
        "source": SOURCE,
        "corporate_actions_written": len(result.corporate_actions),
        "splits_applied": len(result.split_ratios),
        "raw_reconstruction": (
            "close multiplied by the product of split ratios after each date, inverting Yahoo's "
            "back-adjustment to recover the traded price"
        ),
        "non_trading_day_rows": len(result.non_trading_day_dates),
        "non_trading_day_dates": [d.isoformat() for d in result.non_trading_day_dates][:20],
        "rows_dropped": len(result.dropped_rows),
        "dropped_row_samples": result.dropped_rows[:10],
        "reconciliation": "not performed in this run; see egxdata.reconcile",
    }
