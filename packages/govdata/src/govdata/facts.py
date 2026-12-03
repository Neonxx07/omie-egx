"""Turn a parsed document into ``ExtractedFact`` rows the store can hold.

This is the seam between the document pipeline and the research engines, and
it is deliberately thin. Everything upstream reads bytes; everything
downstream reasons about numbers; this converts one to the other and attaches
the provenance that makes the number citable.

**Three dates, kept apart.** ``effective_date`` is the trading day the report
describes. ``knowledge_date`` is when the report was issued — the timestamp
printed on every page, which is when the market could act on it, not when we
downloaded it. ``retrieval_date`` is ours. Collapsing any pair would lose a
real distinction; the gap between the last two is our own coverage lag and is
the only thing that reveals a backfill.

**Confidence is not invented.** A value lifted from a ruled table in an
embedded text layer is 1.0. Anything read by OCR carries the engine's own mean
confidence rescaled to 0–1. There is no default: a fact whose confidence
nobody measured has no business claiming one.

**Nothing here is EGX-specific except the field names.** The same converter
shape applies to a CBE bulletin or a CAPMAS release once either is permitted.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from dataclasses import dataclass

from core.domain import ExtractedFact
from core.types import EntityRef

from govdata.parsers.egx_daily import DailyReport, IndexQuote, StockRow

#: Read from a ruled table in an embedded text layer. Not a guess about the
#: number's *correctness* — a confidence of 1.0 says the characters are the
#: document's own, not that the document is right.
TEXT_LAYER_CONFIDENCE = 1.0

EXTRACTION_TABLE = "table"

#: The venue every security in this report belongs to.
VENUE = "EGX"

#: The report prints "Issued at 24/08/2026 15:06:22" with no timezone. It is
#: exchange-local time, and Egypt observes DST, so the offset is not a
#: constant. ``zoneinfo`` is standard library and gets this right; assuming
#: UTC would place every fact two or three hours before it existed, which is
#: precisely the direction that manufactures look-ahead.
EXCHANGE_TZ = ZoneInfo("Africa/Cairo")


def to_utc(naive_local: datetime) -> datetime:
    """A naive exchange-local timestamp as timezone-aware UTC.

    Every timestamp entering the store is aware. Mixing naive and aware
    datetimes raises ``TypeError`` on comparison -- the same defect the
    2026-08-26 review found in the experiment log -- and a store that cannot
    compare its own timestamps cannot answer an ``asof`` query.
    """
    if naive_local.tzinfo is not None:
        return naive_local.astimezone(timezone.utc)
    return naive_local.replace(tzinfo=EXCHANGE_TZ).astimezone(timezone.utc)


def _entity(name: str) -> EntityRef | None:
    """The report prints company names, not tickers.

    Returning ``None`` rather than guessing a ticker from a name: "Commercial
    International Bank-Egypt (CIB)" is `COMI`, and no rule that produces that
    also survives "Egyptian Transport & Commercial Services Co. -EGYTRANS
    NOSCO". Mapping names to tickers needs the exchange's own symbol list and
    belongs in a step that can be checked, not in a converter.
    """
    del name
    return None


def _fact(
    report: DailyReport,
    page: int,
    page_label: str | None,
    label: str,
    value: float,
    unit: str,
    entity: EntityRef | None = None,
    note: str | None = None,
) -> ExtractedFact:
    provenance = report.provenance
    issued = to_utc(
        provenance.issued_at
        or datetime.combine(provenance.trading_date, datetime.min.time())
    )
    return ExtractedFact(
        source="EGX",
        document_url=f"file://{provenance.source_path}",
        document_sha256=provenance.sha256,
        page=page,
        page_label=page_label,
        label=label,
        value=value,
        unit=unit,
        entity=entity,
        effective_date=provenance.trading_date,
        knowledge_date=issued,
        retrieval_date=datetime.now(timezone.utc),
        publication_date=provenance.trading_date,
        extraction_method=EXTRACTION_TABLE,
        confidence=TEXT_LAYER_CONFIDENCE,
        note=note,
    )


def index_facts(report: DailyReport) -> list[ExtractedFact]:
    """One fact per index level. Units are ``points``, not a currency.

    An index level is dimensionless — it is not EGP, and labelling it so would
    invite somebody to sum it with a market capitalisation.
    """
    facts: list[ExtractedFact] = []
    for quote in report.indices:
        if quote.close is None:
            continue
        facts.append(
            _fact(
                report,
                quote.page,
                quote.page_label,
                f"{quote.name} close",
                quote.close,
                "points",
            )
        )
    return facts


#: Per-security fields worth storing as facts, with their units. Deliberately
#: not every column: a fact is something a research engine would cite, and
#: rank or "% of total" are artifacts of the report's own presentation.
STOCK_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("close", "close", "EGP"),
    ("value_traded", "value traded", "EGP"),
    ("volume_traded", "volume traded", "shares"),
    ("listed_shares", "listed shares", "shares"),
    ("market_cap", "market capitalisation", "EGP"),
    ("trailing_pe", "trailing P/E", "ratio"),
    ("dividend_yield", "dividend yield", "percent"),
)


def stock_facts(report: DailyReport) -> list[ExtractedFact]:
    """Facts for every security on both boards.

    A field that is ``None`` produces **no fact**. That is the whole point:
    "the report stated no dividend yield for this security" and "we recorded
    zero" are different claims, and only one of them is true.
    """
    facts: list[ExtractedFact] = []
    for stock in report.stocks:
        for attribute, label, unit in STOCK_FIELDS:
            value = getattr(stock, attribute)
            if value is None:
                continue
            facts.append(
                _fact(
                    report,
                    stock.page,
                    stock.page_label,
                    f"{stock.name} {label}",
                    float(value),
                    unit if stock.currency in ("EGP", "") or unit != "EGP" else stock.currency,
                    entity=_entity(stock.name),
                    note=f"board={stock.market}; currency={stock.currency}",
                )
            )
    return facts


def facts_from_report(report: DailyReport) -> list[ExtractedFact]:
    """Every citable number in one daily report.

    Refuses to convert a report whose turnover did not reconcile. A parse that
    failed its own check is not evidence, and letting it through would put
    numbers into the store that the parser itself does not stand behind.
    """
    check = report.turnover_check
    if check is None or not check.passed:
        detail = check.note if check else "no turnover check was run"
        raise ValueError(
            "refusing to convert a report whose turnover reconciliation did not "
            f"pass: {detail}. A parse that fails its own check is not evidence."
        )
    return index_facts(report) + stock_facts(report)


def coverage(facts: list[ExtractedFact]) -> "Coverage":
    """What a batch of facts actually covers, for a run report."""
    if not facts:
        return Coverage(0, 0, 0, 0, None, None, [], None)
    dates = sorted({f.effective_date for f in facts})
    return Coverage(
        facts=len(facts),
        documents=len({f.document_sha256 for f in facts}),
        distinct_labels=len({f.label for f in facts}),
        pages=len({f.page for f in facts}),
        first_effective_date=dates[0],
        last_effective_date=dates[-1],
        units=sorted({f.unit for f in facts}),
        min_confidence=min(f.confidence for f in facts),
    )

@dataclass(frozen=True)
class Coverage:
    """What a batch of facts actually covers. A typed record rather than a
    loose dict so a caller can read a field without a cast."""

    facts: int
    documents: int
    distinct_labels: int
    pages: int
    first_effective_date: date | None
    last_effective_date: date | None
    units: list[str]
    min_confidence: float | None

    def to_json(self) -> dict[str, object]:
        return {
            "facts": self.facts,
            "documents": self.documents,
            "distinct_labels": self.distinct_labels,
            "pages": self.pages,
            "first_effective_date": (
                self.first_effective_date.isoformat() if self.first_effective_date else None
            ),
            "last_effective_date": (
                self.last_effective_date.isoformat() if self.last_effective_date else None
            ),
            "units": self.units,
            "min_confidence": self.min_confidence,
        }


def as_of_today(facts: list[ExtractedFact]) -> date:
    """Latest effective date in a batch — for a caller reporting coverage."""
    return max(f.effective_date for f in facts)
