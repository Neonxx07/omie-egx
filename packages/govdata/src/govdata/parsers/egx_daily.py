"""Parse the EGX Daily Report PDF into structured records.

**Sections are located by their own headings, never by page index.** That is
the single most important decision in this module, and it is not stylistic.

The report's printed page numbers do not match the PDF's page indices: there
is a cover and a table of contents in front, so printed "Page 1" is PDF index
2. Worse, the offset is not constant — printed "Page 8" appears on *two*
consecutive PDF pages, and the annexes run across many PDF pages with no
printed number at all. In the 2026-08-24 issue, Annex 5 spans PDF indices
16 to 24. Any hardcoded index is wrong for some section, and silently wrong
for the rest as soon as the report gains or loses a page.

**Columns are located by header text, never by position.** Annex 5 has 24
columns. Reading it positionally is how you end up with the currency code in
the ``open`` field and the 52-week low in ``close`` — an error that does not
raise, does not look wrong, and puts fabricated prices into a database.

Two checks make a bad parse loud rather than quiet:

* every table row is accepted or explicitly rejected (``CompletenessLedger``,
  ADR 0034);
* parsed per-stock turnover is reconciled against the total the report states
  for itself. A parser that quietly drops half the rows still produces a
  plausible CSV; one that has to match a published total does not.

**Licensing.** The records this produces are derived from an EGX document.
``docs/data-sources/egx.md`` records that reproducing, creating derivative
works from, and distributing that content are prohibited. Parsing a copy the
operator already holds is theirs to decide; publishing the output is not.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from core.ingestion import CompletenessLedger

#: Sub-headings that mark which market the following tables describe.
#:
#: The numbered section banners ("Market Indices", "Annex(5)") are **images**
#: in this PDF -- ``extract_text`` never returns them, so any rule keyed on
#: them silently never fires. These sub-heading lines are real text.
SECTION_MARKERS: dict[str, str] = {
    "main market stocks indicators": "MAIN",
    "main indicators of smes": "SME",
}

#: Header cells that identify the Market Indices table, which has no text
#: heading above it either.
INDEX_HEADER_CELLS = {"index", "open", "high", "low", "close", "change"}

_REPORT_DATE = re.compile(r"Trading Date:\s*(\d{2}/\d{2}/\d{4})")
_ISSUED_AT = re.compile(r"Issued at\s*(\d{2}/\d{2}/\d{4})\s*(\d{2}:\d{2}:\d{2})")
_PAREN_NEG = re.compile(r"^\((.*)\)$")


class ReportParseError(Exception):
    """The document is not the report this parser understands."""


# ---- value normalisation ----------------------------------------------


def to_number(raw: str | None) -> float | None:
    """A cell to a float, or ``None`` when it is genuinely empty.

    Handles the three conventions this report mixes: thousands separators,
    trailing percent signs, and parenthesised negatives (``(48.3)`` is how the
    investor-flow tables write −48.3). ``None`` is returned for blanks rather
    than 0.0 — a stock with no P/E and a stock with a P/E of zero are
    different facts, and collapsing them silently invents data.
    """
    if raw is None:
        return None
    text = raw.strip().replace(",", "").replace("%", "").strip()
    if not text or text in {"-", "--", "N/A"}:
        return None
    negative = False
    match = _PAREN_NEG.match(text)
    if match:
        negative, text = True, match.group(1).strip()
    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


def to_date(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    try:
        return datetime.strptime(raw.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def clean(raw: str | None) -> str:
    return " ".join((raw or "").split())


# ---- records -----------------------------------------------------------


@dataclass(frozen=True)
class ReportProvenance:
    """Where these records came from, and what the document says it is."""

    source_path: str
    sha256: str
    trading_date: date
    issued_at: datetime | None
    pdf_pages: int

    def to_json(self) -> dict[str, object]:
        return {
            "source_path": self.source_path,
            "sha256": self.sha256,
            "trading_date": self.trading_date.isoformat(),
            "issued_at": self.issued_at.isoformat() if self.issued_at else None,
            "pdf_pages": self.pdf_pages,
        }


@dataclass(frozen=True)
class IndexQuote:
    page: int
    """PDF page index (0-based) this quote was read from. Carried on the
    record so a value can be walked back to the page, not to the document."""

    page_label: str | None
    """The page number as printed, which is not the PDF index -- printed
    "Page 1" is PDF page 2 here."""

    name: str
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    change_pct: float | None


@dataclass(frozen=True)
class StockRow:
    """One security's line in Annex 5. Fields named for what they are.

    ``currency`` exists because the report's ``CR`` column is real data — some
    securities quote in USD — and because a positional parser that ignores it
    shifts every subsequent field by one.
    """

    page: int
    page_label: str | None

    market: str
    """``MAIN`` or ``SME``. The two are separate boards with separate totals;
    merging them silently would break the turnover reconciliation and, worse,
    put SME microcaps into a main-market universe."""

    rank: int | None
    name: str
    currency: str
    open: float | None
    high: float | None
    low: float | None
    high_52w: float | None
    low_52w: float | None
    close: float | None
    change_pct: float | None
    value_traded: float | None
    volume_traded: float | None
    trades: float | None
    listed_shares: float | None
    market_cap: float | None
    paid_capital: float | None
    trailing_pe: float | None
    sector_pe: float | None
    dividend_yield: float | None
    net_profit: float | None
    net_profit_date: date | None

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {
            k: getattr(self, k) for k in self.__dataclass_fields__ if k != "net_profit_date"
        }
        out["net_profit_date"] = (
            self.net_profit_date.isoformat() if self.net_profit_date else None
        )
        return out


@dataclass(frozen=True)
class TurnoverCheck:
    """Parsed turnover against the total the report states for itself."""

    parsed_total: float
    stated_total: float | None
    relative_error: float | None
    passed: bool
    note: str

    def to_json(self) -> dict[str, object]:
        return {
            "parsed_total": self.parsed_total,
            "stated_total": self.stated_total,
            "relative_error": self.relative_error,
            "passed": self.passed,
            "note": self.note,
        }


@dataclass
class DailyReport:
    provenance: ReportProvenance
    indices: list[IndexQuote] = field(default_factory=list)
    stocks: list[StockRow] = field(default_factory=list)
    turnover_check: TurnoverCheck | None = None
    completeness: dict[str, object] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        return {
            "provenance": self.provenance.to_json(),
            "indices": [q.__dict__ for q in self.indices],
            "stocks": [s.to_json() for s in self.stocks],
            "turnover_check": self.turnover_check.to_json() if self.turnover_check else None,
            "completeness": self.completeness,
        }


# ---- header-driven column mapping -------------------------------------

#: Annex 5 columns, keyed by a distinctive fragment of the printed header.
#: Fragments rather than exact strings because the extractor folds the header's
#: line breaks unpredictably ("Volume Traded \n(Shares)").
ANNEX5_COLUMNS: dict[str, str] = {
    "#": "rank",
    "stock name": "name",
    "cr": "currency",
    "open price": "open",
    "max price": "high",
    "min price": "low",
    "max in 52": "high_52w",
    "min in 52": "low_52w",
    "close price": "close",
    "chg": "change_pct",
    "egp value": "value_traded",
    "volume traded": "volume_traded",
    "of trades": "trades",
    "listed shares": "listed_shares",
    "market capital": "market_cap",
    "paid capital": "paid_capital",
    "trailing": "trailing_pe",
    "sector": "sector_pe",
    "dy": "dividend_yield",
    "net profit date": "net_profit_date",
    "egp net profit": "net_profit",
}


def map_columns(header: Sequence[str | None]) -> dict[str, int]:
    """Field name to column index, from the header row's own text.

    Longest fragment wins, so ``"net profit date"`` is not captured by the
    ``"egp net profit"`` rule, and ``"dy"`` cannot swallow a wider header.
    """
    mapping: dict[str, int] = {}
    ordered = sorted(ANNEX5_COLUMNS.items(), key=lambda kv: -len(kv[0]))
    for position, cell in enumerate(header):
        # Trailing punctuation is stripped before matching. Without this the
        # header cell "DY%" never matched the fragment "dy", and every
        # dividend yield came back None -- indistinguishable from a document
        # that did not state one, which is the exact failure this module's
        # header-driven design exists to prevent.
        text = clean(cell).lower().strip("%.: ")
        if not text:
            continue
        for fragment, field_name in ordered:
            if field_name in mapping:
                continue
            if fragment == text or (len(fragment) > 2 and fragment in text):
                mapping[field_name] = position
                break
    return mapping


def _is_header(row: Sequence[str | None]) -> bool:
    joined = " ".join(clean(c).lower() for c in row)
    return "stock name" in joined and "close" in joined


def unmapped_columns(columns: dict[str, int]) -> list[str]:
    """Declared fields the header did not supply.

    Surfaced so a header change shows up as a named gap rather than as a
    column of silent ``None``.
    """
    return sorted(set(ANNEX5_COLUMNS.values()) - set(columns))


def is_stock_table(columns: dict[str, int]) -> bool:
    """Whether a mapped header identifies a per-security table.

    Requiring all three keeps the bond annexes out: they have an ISIN and a
    name, but no close and no traded value.
    """
    return all(k in columns for k in ("name", "close", "value_traded"))


def _row_to_stock(
    row: Sequence[str | None],
    columns: dict[str, int],
    market: str,
    page: int,
    page_label: str | None,
) -> StockRow | None:
    def cell(field_name: str) -> str | None:
        position = columns.get(field_name)
        if position is None or position >= len(row):
            return None
        return row[position]

    name = clean(cell("name"))
    if not name:
        return None

    rank_value = to_number(cell("rank"))
    return StockRow(
        page=page,
        page_label=page_label,
        market=market,
        rank=int(rank_value) if rank_value is not None else None,
        name=name,
        currency=clean(cell("currency")),
        open=to_number(cell("open")),
        high=to_number(cell("high")),
        low=to_number(cell("low")),
        high_52w=to_number(cell("high_52w")),
        low_52w=to_number(cell("low_52w")),
        close=to_number(cell("close")),
        change_pct=to_number(cell("change_pct")),
        value_traded=to_number(cell("value_traded")),
        volume_traded=to_number(cell("volume_traded")),
        trades=to_number(cell("trades")),
        listed_shares=to_number(cell("listed_shares")),
        market_cap=to_number(cell("market_cap")),
        paid_capital=to_number(cell("paid_capital")),
        trailing_pe=to_number(cell("trailing_pe")),
        sector_pe=to_number(cell("sector_pe")),
        dividend_yield=to_number(cell("dividend_yield")),
        net_profit=to_number(cell("net_profit")),
        net_profit_date=to_date(cell("net_profit_date")),
    )


def parse_index_table(
    rows: Iterable[Sequence[str | None]], page: int = 0, page_label: str | None = None
) -> list[IndexQuote]:
    """The Market Indices table: name, then OHLC and change.

    Most rows carry five numbers. ``EGX T Bonds`` carries three — it prints no
    high or low — so the count decides the mapping rather than the position.
    Shifting its close into ``high`` and its change into ``low`` is the same
    class of error as reading Annex 5 positionally, and just as quiet.
    """
    quotes: list[IndexQuote] = []
    for row in rows:
        name = clean(row[0] if row else None)
        if not name or name.lower() == "index":
            continue
        values = [to_number(c) for c in row[1:]]
        present = [v for v in values if v is not None]

        open_: float | None
        high: float | None
        low: float | None
        close: float | None
        change: float | None

        if len(present) >= 5:
            open_, high, low, close, change = present[:5]
        elif len(present) == 3:
            open_, close, change = present
            high = low = None
        else:
            # An unfamiliar shape. Recorded as a quote with a name and nothing
            # else rather than guessed at -- a wrong index level is worse than
            # an absent one, because everything is measured against it.
            open_ = high = low = close = change = None

        quotes.append(
            IndexQuote(
                page=page, page_label=page_label, name=name,
                open=open_, high=high, low=low, close=close, change_pct=change,
            )
        )
    return quotes


def check_turnover(
    stocks: Sequence[StockRow], stated_total: float | None, tolerance: float = 0.005
) -> TurnoverCheck:
    """Reconcile parsed turnover against the report's own stated total.

    This is the check that makes a silent partial parse impossible. Dropping
    rows, double-counting a continuation page, or reading the wrong column all
    move this number; none of them move a row count.
    """
    parsed = sum(s.value_traded or 0.0 for s in stocks)
    if stated_total is None:
        return TurnoverCheck(
            parsed_total=parsed,
            stated_total=None,
            relative_error=None,
            passed=False,
            note=(
                "the report's own turnover total was not found, so the parse could not be "
                "reconciled against it. Not a pass -- an unrun check is not a passed check"
            ),
        )
    error = abs(parsed - stated_total) / stated_total if stated_total else None
    passed = error is not None and error <= tolerance
    return TurnoverCheck(
        parsed_total=parsed,
        stated_total=stated_total,
        relative_error=error,
        passed=passed,
        note=(
            f"parsed {parsed:,.0f} against stated {stated_total:,.0f} "
            f"({error:.4%} apart, tolerance {tolerance:.2%})"
            if error is not None
            else "no stated total"
        ),
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


# ---- the parse ---------------------------------------------------------


def parse_daily_report(path: str | Path) -> DailyReport:
    """Parse one EGX Daily Report PDF."""
    import pdfplumber  # imported here so the rest of the package needs no PDF stack

    source = Path(path)
    with pdfplumber.open(str(source)) as pdf:
        pages = [(page.extract_text() or "", page.extract_tables()) for page in pdf.pages]
        page_count = len(pdf.pages)

    all_text = "\n".join(text for text, _ in pages)
    date_match = _REPORT_DATE.search(all_text)
    if not date_match:
        raise ReportParseError(
            f"{source.name} has no 'Trading Date:' line; this does not look like an EGX "
            "Daily Report. Refusing to guess at its structure."
        )
    trading_date = datetime.strptime(date_match.group(1), "%d/%m/%Y").date()

    issued_at = None
    issued_match = _ISSUED_AT.search(all_text)
    if issued_match:
        issued_at = datetime.strptime(
            f"{issued_match.group(1)} {issued_match.group(2)}", "%d/%m/%Y %H:%M:%S"
        )

    provenance = ReportProvenance(
        source_path=str(source.resolve()),
        sha256=sha256_file(source),
        trading_date=trading_date,
        issued_at=issued_at,
        pdf_pages=page_count,
    )

    ledger = CompletenessLedger(source=f"egx_daily:{trading_date.isoformat()}")

    # --- Market Indices: located by the table's own header cells ---
    indices: list[IndexQuote] = []
    for page_index, (text, tables) in enumerate(pages):
        for table in tables:
            cells = {clean(c).lower() for c in table[0]}
            if INDEX_HEADER_CELLS <= cells:
                indices = parse_index_table(
                    table[1:], page=page_index, page_label=page_label_of(text)
                )
                break
        if indices:
            break

    # --- Per-security tables ---
    #
    # Section is tracked from the sub-heading lines; columns from each table's
    # own header. Continuation pages carry the header again but no sub-heading,
    # so the section persists while the columns are re-derived per table. No
    # page index appears anywhere in this loop, by design.
    stocks: list[StockRow] = []
    section: str | None = None

    for page_index, (text, tables) in enumerate(pages):
        lowered = text.lower()
        for marker, name in SECTION_MARKERS.items():
            if marker in lowered:
                section = name
        if section is None:
            continue

        for table in tables:
            if not table:
                continue
            columns = map_columns(table[0])
            if not is_stock_table(columns):
                continue
            for row in table[1:]:
                if not any(clean(c) for c in row):
                    continue
                if _is_header(row):
                    continue
                ledger.receive(1)
                stock = _row_to_stock(
                    row, columns, section, page_index, page_label_of(text)
                )
                if stock is None:
                    ledger.reject("no_stock_name", "row has no name cell", list(row))
                    continue
                if stock.close is None and stock.value_traded is None:
                    ledger.reject(
                        "not_a_data_row",
                        f"{stock.name!r} carries neither a close nor a traded value",
                        list(row),
                    )
                    continue
                stocks.append(stock)
                ledger.accept()

    ledger.verify()

    stated = _stated_turnover(all_text)
    main_market = [s for s in stocks if s.market == "MAIN"]
    return DailyReport(
        provenance=provenance,
        indices=indices,
        stocks=stocks,
        turnover_check=check_turnover(main_market, stated),
        completeness=ledger.summary(),
    )


_PAGE_LABEL = re.compile(r"Page (\d+)\s+Trading Date")


def page_label_of(text: str) -> str | None:
    """The page number the report prints on itself, which is not the PDF
    index and is not even unique -- "Page 8" appears on two pages."""
    match = _PAGE_LABEL.search(text)
    return f"Page {match.group(1)}" if match else None


_TOTAL_LINE = re.compile(r"Total/Avg\.\s+([\d,]+)\s")


def _stated_turnover(text: str) -> float | None:
    """The turnover total Annex 2 states, used to reconcile Annex 5.

    Both are "excluding deals" over the same securities, so they must agree.
    Taken from the document rather than configured, so the check cannot be
    satisfied by a number somebody typed in.
    """
    match = _TOTAL_LINE.search(text)
    return to_number(match.group(1)) if match else None


def to_csv_rows(report: DailyReport) -> list[dict[str, Any]]:
    """Flat rows for a CSV, each carrying the report's date and hash.

    Provenance travels with every row. A CSV of prices whose origin lives only
    in a sibling file is one copy away from being unattributable.
    """
    return [
        {
            "trading_date": report.provenance.trading_date.isoformat(),
            "source_sha256": report.provenance.sha256,
            **stock.to_json(),
        }
        for stock in report.stocks
    ]
