"""The internal API: what the rest of OMIE calls, without knowing the source.

`MarketDataService` is the whole public surface of the acquisition layer.
Callers ask for a symbol and a window; which providers exist, which are
configured, which disagreed and which failed is this module's problem.

**Storage is the existing bitemporal store, not a new Parquet tree.** The
store already enforces the properties this data needs — append-only,
`knowledge_date` separate from `effective_date`, an `asof` query API, a
leakage suite and an immutable run log. A parallel analytical layer would
duplicate all of that and be exempt from none of it. Bars that are already
stored are what makes backfill resumable: the store *is* the checkpoint,
which is why there is no separate progress file to corrupt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Sequence

from core.domain import Bar
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from egxdata.providers.base import (
    ProviderRegistry,
    ProviderResult,
    missing_dates,
)
from egxdata.providers.reconcile import (
    DEFAULT_TOLERANCE,
    ReconciledBar,
    ReconciliationStatus,
    ValidationIssue,
    reconcile,
    validate,
)

EXCHANGE = "EGX"

#: Presentation order when providers disagree. Yahoo first for coverage, not
#: for authority -- see ``reconcile`` on why this never decides correctness.
DEFAULT_PRIORITY: tuple[str, ...] = ("egid", "yahoo", "alpha_vantage", "finnhub")


@dataclass
class AcquisitionResult:
    """One symbol, one window, and everything that happened."""

    symbol: str
    requested: tuple[date, date] | None
    skipped: bool = False
    skip_reason: str = ""
    provider_results: tuple[ProviderResult, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()
    reconciled: tuple[ReconciledBar, ...] = ()
    stored: int = 0
    unstorable: int = 0
    run_id: str | None = None

    @property
    def disputed(self) -> int:
        return sum(1 for b in self.reconciled if b.disputed)

    @property
    def ok(self) -> bool:
        return self.skipped or self.stored > 0

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "requested": (
                [self.requested[0].isoformat(), self.requested[1].isoformat()]
                if self.requested else None
            ),
            "skipped": self.skipped,
            "skip_reason": self.skip_reason,
            "providers": [r.summary() for r in self.provider_results],
            "rows_reconciled": len(self.reconciled),
            "rows_stored": self.stored,
            "rows_unstorable": self.unstorable,
            "rows_disputed": self.disputed,
            "validation_issues": [i.summary() for i in self.issues[:25]],
            "n_validation_issues": len(self.issues),
            "run_id": self.run_id,
        }


class MarketDataService:
    def __init__(
        self,
        store: BitemporalStore,
        registry: ProviderRegistry,
        priority: Sequence[str] = DEFAULT_PRIORITY,
        tolerance: float = DEFAULT_TOLERANCE,
        currency: Currency = Currency.EGP,
    ) -> None:
        self._store = store
        self._registry = registry
        self._priority = tuple(priority)
        self._tolerance = tolerance
        self._currency = currency

    # --------------------------------------------------------------- state

    def _entity(self, canonical: str) -> EntityRef:
        return EntityRef(ticker=canonical, venue=EXCHANGE)

    def stored_dates(self, canonical: str) -> tuple[date, ...]:
        bars = self._store.bars_asof(self._entity(canonical), asof=date.max)
        return tuple(sorted({b.effective_date for b in bars}))

    def latest_stored(self, canonical: str) -> date | None:
        dates = self.stored_dates(canonical)
        return dates[-1] if dates else None

    # ------------------------------------------------------------ acquire

    def acquire(
        self, canonical: str, start: date, end: date, force: bool = False
    ) -> AcquisitionResult:
        """Fetch, validate, reconcile and store one window for one symbol.

        Resumable by construction: unless ``force``, dates already stored are
        removed from the request window, and a fully-covered window makes no
        provider call at all.
        """
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")

        held = self.stored_dates(canonical)
        if not force:
            wanted = missing_dates(held, start, end)
            if not wanted:
                return AcquisitionResult(
                    symbol=canonical, requested=(start, end), skipped=True,
                    skip_reason=(
                        f"every weekday in {start.isoformat()}..{end.isoformat()} is "
                        f"already stored ({len(held)} bars held); pass force to refetch"
                    ),
                )
            start, end = wanted[0], wanted[-1]

        results = tuple(self._registry.fetch_all(canonical, start, end))
        quotes = [q for r in results if r.ok for q in r.quotes]
        clean, issues = validate(quotes, today=date.today())
        reconciled = reconcile(clean, self._priority, self._tolerance)

        bars, unstorable = self._to_bars(canonical, reconciled)
        run_id: str | None = None
        if bars:
            from core.runlog import run_bar_ingestion

            run = run_bar_ingestion(
                self._store,
                model_id="egxdata.market_data_service",
                parameters={
                    "symbol": canonical,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "providers": list(self._registry.names()),
                    "priority": list(self._priority),
                    "tolerance": self._tolerance,
                },
                fetch=lambda: bars,
                findings=lambda: {
                    "rows_disputed": sum(1 for b in reconciled if b.disputed),
                    "rows_unstorable": unstorable,
                    "validation_issues": len(issues),
                    "provider_status": {r.provider: r.status.value for r in results},
                    "disputes": [
                        b.summary() for b in reconciled if b.disputed
                    ][:20],
                },
            )
            run_id = run.run_id

        return AcquisitionResult(
            symbol=canonical, requested=(start, end), provider_results=results,
            issues=issues, reconciled=reconciled, stored=len(bars),
            unstorable=unstorable, run_id=run_id,
        )

    def _to_bars(
        self, canonical: str, reconciled: Sequence[ReconciledBar]
    ) -> tuple[list[Bar], int]:
        """Only complete rows become bars.

        ``Bar`` requires all four prices. A row missing one is **not** filled
        from a neighbouring provider or a neighbouring day; it is counted as
        unstorable and reported. The reconciliation record keeps it either
        way, so nothing is lost -- it simply does not become a price series.
        """
        entity = self._entity(canonical)
        bars: list[Bar] = []
        unstorable = 0
        for row in reconciled:
            if None in (row.open, row.high, row.low, row.close):
                unstorable += 1
                continue
            assert row.open is not None and row.high is not None
            assert row.low is not None and row.close is not None
            bars.append(
                Bar(
                    entity=entity,
                    effective_date=row.on,
                    knowledge_date=row.on,
                    open=row.open, high=row.high, low=row.low, close=row.close,
                    volume=int(row.volume) if row.volume is not None else 0,
                    currency=self._currency,
                    halt_flag=False,
                    limit_hit=False,
                    source=row.presented_source,
                )
            )
        return bars, unstorable

    # ------------------------------------------------------------ commands

    def backfill(
        self, symbols_: Sequence[str], start: date, end: date, force: bool = False
    ) -> list[AcquisitionResult]:
        """Many symbols. One failing never stops the rest."""
        out: list[AcquisitionResult] = []
        for canonical in symbols_:
            try:
                out.append(self.acquire(canonical, start, end, force))
            except Exception as error:  # noqa: BLE001
                out.append(AcquisitionResult(
                    symbol=canonical, requested=(start, end), skipped=True,
                    skip_reason=f"{type(error).__name__}: {error}",
                ))
        return out

    def update(
        self, symbols_: Sequence[str], through: date | None = None, lookback: int = 5
    ) -> list[AcquisitionResult]:
        """Fetch only what is missing since the last stored date per symbol.

        ``lookback`` re-requests a few days either side of the boundary. A
        provider that published a correction, or a day that was thin when
        first fetched, is then seen again -- and because reconciliation keeps
        every source, a changed value shows up as a dispute rather than
        silently replacing what is stored.
        """
        through = through or date.today()
        out: list[AcquisitionResult] = []
        for canonical in symbols_:
            latest = self.latest_stored(canonical)
            start = (
                date.fromordinal(max(latest.toordinal() - lookback, 1))
                if latest else date.fromordinal(through.toordinal() - 365)
            )
            if start > through:
                out.append(AcquisitionResult(
                    symbol=canonical, requested=None, skipped=True,
                    skip_reason=f"stored through {latest}, nothing newer than {through}",
                ))
                continue
            out.append(self.acquire(canonical, start, through))
        return out

    def status(self, symbols_: Sequence[str]) -> "StatusReport":
        """What is configured and what is held. Makes no network call."""
        return StatusReport(
            providers=tuple(
                ProviderStatusRow(name=p.name, configured=p.configured)
                for p in self._registry.providers
            ),
            priority=self._priority,
            tolerance=self._tolerance,
            symbols=tuple(
                SymbolStatusRow(
                    symbol=canonical,
                    bars=len(self.stored_dates(canonical)),
                    earliest=(self.stored_dates(canonical) or (None,))[0],
                    latest=self.latest_stored(canonical),
                    sources=tuple(self._store.sources_for(self._entity(canonical))),
                )
                for canonical in symbols_
            ),
        )


@dataclass(frozen=True)
class ProviderStatusRow:
    name: str
    configured: bool


@dataclass(frozen=True)
class SymbolStatusRow:
    symbol: str
    bars: int
    earliest: date | None
    latest: date | None
    sources: tuple[str, ...]


@dataclass(frozen=True)
class StatusReport:
    """Typed rather than a bare dict, so callers and the CLI share a shape."""

    providers: tuple[ProviderStatusRow, ...]
    priority: tuple[str, ...]
    tolerance: float
    symbols: tuple[SymbolStatusRow, ...]

    def summary(self) -> dict[str, object]:
        return {
            "providers": [{"name": p.name, "configured": p.configured} for p in self.providers],
            "priority": list(self.priority),
            "tolerance": self.tolerance,
            "symbols": [
                {
                    "symbol": s.symbol, "bars": s.bars,
                    "earliest": s.earliest.isoformat() if s.earliest else None,
                    "latest": s.latest.isoformat() if s.latest else None,
                    "sources": list(s.sources),
                }
                for s in self.symbols
            ],
        }
