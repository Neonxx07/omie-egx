"""Read the owner's hand-exported Mubasher statement CSV and name its company.

Mubasher's ``robots.txt`` forbids automated access, so OMIE never fetches
these files: the owner exports a statement while signed in and drops the CSV
in an inbox. This module is the pure part -- it parses those bytes and decides
which listed company they belong to. It touches no files and no network.

The export is a small, fixed layout: a statement name, an optional
``Value in <Scale> (<CURRENCY>)`` line, four or five header rows and then line
items with one column per period. Numbers use thousands commas, parentheses
mean negative, and an empty cell means the period has no value. EPS rows are
per share and are never multiplied by the statement's scale.

The API answers task 007 captured carry the same numbers in a nested tree, so
this module also parses those: one function for the tree, one for the scale the
URL names, and one for the kind of statement the URL names.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlsplit

__all__ = [
    "QUARTERLY_SERIES",
    "STATEMENT_KINDS",
    "QuarterValue",
    "StatementValue",
    "identify",
    "is_quarterly_summary",
    "net_profit_by_period",
    "parse_api_tree",
    "parse_export",
    "parse_quarterly",
    "scale_from_url",
    "statement_kind",
]

#: The three statement answers the captured page loads, and their table names.
STATEMENT_KINDS = {
    "income-statement": "Income Statement",
    "balance-sheet": "Balance Sheet",
    "cash-flow": "Cash Flow",
}

#: The six series the quarterly summary carries; the others are ignored because
#: the ratios it also prints are ones OMIE computes itself.
QUARTERLY_SERIES = (
    "netIncome",
    "totalAssets",
    "totalEquity",
    "operatingIncomeRevenue",
    "cashFlowFromOperatingActivities",
    "cashFlowFromInvestingActivities",
)

_SCALES = {"thousands": 1_000.0, "millions": 1_000_000.0, "billions": 1_000_000_000.0}
_API_SCALES = {"ONE": 1.0, "THOUSAND": 1_000.0, "MILLION": 1_000_000.0}
_SCALE_RE = re.compile(r"^value\s+in\s*(?:(thousands|millions|billions)\s*)?\(([^)]*)\)$", re.I)
_MONTHS_RE = re.compile(r"^(\d+)\s*months?$", re.I)
_DATE_RE = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$")
_QUARTER_RE = re.compile(r"^Q([1-4])\s+(\d{4})$", re.I)
_QUARTERLY_PATH_RE = re.compile(r"/financials/\d+/?$")
_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_PERIOD_HEADERS = {"calendar year", "fiscal year"}
_AFTER_TAX = "net income (loss) after tax"
_NET_INCOME = "net income (loss)"
_BLANKS = {"", "-", "\u2013", "\u2014"}


@dataclass(frozen=True)
class StatementValue:
    """One number: one line item in one period column."""

    statement: str
    line: str
    period_from: date
    period_to: date
    months: int
    value: float
    currency: str
    disclosure_url: str | None
    #: The nesting the API answer used, top row first; "" for a flat export.
    path: str = ""


@dataclass(frozen=True)
class QuarterValue:
    """One quarterly figure: one series in one quarter of one year."""

    series: str
    year: int
    quarter: int
    value: float


def _key(cell: str) -> str:
    """Compare labels ignoring case and runs of whitespace."""
    return " ".join(cell.strip().lower().split())


def _number(cell: str) -> float | None:
    """A printed cell as a float, or None when the cell holds no value."""
    text = cell.replace("\u00a0", "").replace(",", "")
    text = re.sub(r"\s+", "", text)
    if text in _BLANKS:
        return None
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"unknown layout: {cell!r} is not a number") from None
    return -value if negative else value


def _date(cell: str, what: str) -> date:
    """``01-Jan-2025``. The month map is explicit so the machine's locale cannot change it."""
    match = _DATE_RE.match(cell.strip())
    if match is None:
        raise ValueError(f"unknown layout: {what} {cell!r} is not a date like 01-Jan-2025")
    month = _MONTH_NAMES.get(match.group(2).lower())
    if month is None:
        raise ValueError(f"unknown layout: {what} {cell!r} has an unknown month")
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        raise ValueError(f"unknown layout: {what} {cell!r} is not a real date") from None


def _months(cell: str) -> int:
    match = _MONTHS_RE.match(cell.strip())
    if match is None:
        raise ValueError(f"unknown layout: period length {cell!r} is not like '12 Months'")
    return int(match.group(1))


def _scale(cell: str) -> tuple[str, float]:
    """``Value in Millions (EGP)`` -> ``("EGP", 1e6)``; no scale word means units."""
    match = _SCALE_RE.match(" ".join(cell.split()))
    if match is None:
        raise ValueError(f"unknown layout: cannot read the value line {cell!r}")
    scale = _SCALES.get((match.group(1) or "").lower(), 1.0)
    return match.group(2).strip().upper(), scale


def _cells(row: Sequence[str], columns: int) -> list[str]:
    """Pad a short row with blanks and refuse one with more cells than periods."""
    if len(row) > columns + 1:
        raise ValueError(
            f"unknown layout: a row has {len(row)} cells but the header names {columns} periods"
        )
    return list(row) + [""] * (columns + 1 - len(row))


def _dated(values: Sequence[date | None], what: str) -> list[date]:
    if any(value is None for value in values):
        raise ValueError(f"unknown layout: missing or invalid {what} for a period column")
    return [value for value in values if value is not None]


def _counted(values: Sequence[int | None]) -> list[int]:
    if any(value is None for value in values):
        raise ValueError("unknown layout: missing or invalid Period Length for a period column")
    return [value for value in values if value is not None]


def parse_export(text: str) -> list[StatementValue]:
    """Every non-empty cell of a Mubasher export, in export order.

    A cell that is blank contributes no row: "no value" is not zero. A layout
    this function does not recognise raises ``ValueError`` rather than guessing,
    because a guessed number is worse than a missing one.
    """
    rows = [
        row
        for row in csv.reader(io.StringIO(text.lstrip("\ufeff")))
        if any(cell.strip() for cell in row)
    ]
    if len(rows) < 2:
        raise ValueError("unknown layout: not enough rows for a Mubasher statement export")
    statement = rows[0][0].strip()
    if not statement:
        raise ValueError("unknown layout: the first row does not name a statement")

    index = 1
    scale = 1.0
    currency = ""
    if rows[index][0].strip().lower().startswith("value in"):
        currency, scale = _scale(rows[index][0])
        index += 1

    if index >= len(rows):
        raise ValueError("unknown layout: the export has no period header")
    header = rows[index]
    if _key(header[0]) not in _PERIOD_HEADERS:
        raise ValueError(
            "unknown layout: expected a 'Calendar Year' or 'Fiscal Year' header, "
            f"got {header[0]!r}"
        )
    columns = len(header) - 1
    if columns < 1:
        raise ValueError("unknown layout: the period header names no period columns")

    from_dates: list[date | None] = [None] * columns
    to_dates: list[date | None] = [None] * columns
    lengths: list[int | None] = [None] * columns
    urls: list[str | None] = [None] * columns
    items: list[tuple[str, list[str]]] = []
    for raw in rows[index + 1:]:
        cells = _cells(raw, columns)
        label = cells[0].strip()
        key = _key(label)
        if key == "from date":
            from_dates = [_date(cell, "From Date") if cell.strip() else None for cell in cells[1:]]
        elif key == "to date":
            to_dates = [_date(cell, "To Date") if cell.strip() else None for cell in cells[1:]]
        elif key == "period length":
            lengths = [_months(cell) if cell.strip() else None for cell in cells[1:]]
        elif key == "disclosure url":
            urls = [cell.strip() or None for cell in cells[1:]]
        else:
            items.append((label, cells[1:]))

    periods_from = _dated(from_dates, "From Date")
    periods_to = _dated(to_dates, "To Date")
    month_counts = _counted(lengths)

    out: list[StatementValue] = []
    for label, values in items:
        per_share = "eps" in label.lower()
        for column, cell in enumerate(values):
            number = _number(cell)
            if number is None:
                continue
            out.append(
                StatementValue(
                    statement=statement,
                    line=label,
                    period_from=periods_from[column],
                    period_to=periods_to[column],
                    months=month_counts[column],
                    value=number if per_share else number * scale,
                    currency=currency,
                    disclosure_url=urls[column],
                )
            )
    return out


# ------------------------------------------------------------- API answers

#: The header rows of a statement answer, and the period each one supplies.
_API_HEADERS = {
    "from date": "from",
    "to date": "to",
    "period length": "months",
    "disclosure url": "url",
}


def statement_kind(url: str) -> str | None:
    """The kind a ``.../financials/{kind}`` URL names, else None.

    ``initialData`` sits in the same place but is not a statement, so only the
    three known kinds are answers this module can load.
    """
    path = urlsplit(url).path
    if "/financials/" not in path:
        return None
    segment = path.rsplit("/financials/", 1)[1].split("/", 1)[0].strip().lower()
    return segment if segment in STATEMENT_KINDS else None


def scale_from_url(url: str) -> float:
    """The multiplier ``amountScaleEnum`` names; a missing one means units."""
    values = parse_qs(urlsplit(url).query).get("amountScaleEnum")
    if not values or not values[0].strip():
        return 1.0
    scale = _API_SCALES.get(values[0].strip().upper())
    if scale is None:
        raise ValueError(
            f"unknown layout: amountScaleEnum {values[0]!r} is not ONE, THOUSAND or MILLION"
        )
    return scale


def _plain(cell: object) -> str:
    """A JSON cell as text: a number may arrive as a JSON string or as a number."""
    return "" if cell is None else str(cell)


def _values(row: Mapping[str, Any]) -> list[Any]:
    value = row.get("values")
    return list(value) if isinstance(value, list) else []


def _emit(
    row: Mapping[str, Any],
    parents: Sequence[str],
    *,
    statement: str,
    scale: float,
    periods: Sequence[tuple[date, date, int, str | None]],
    currency: str,
    out: list[StatementValue],
) -> None:
    """Append one row's values, then its children's, keeping the path down."""
    name = _plain(row.get("name")).strip()
    path = " > ".join([*parents, name]) if name else " > ".join(parents)
    cells = _values(row)
    if len(cells) != len(periods):
        raise ValueError(
            f"unknown layout: row {name!r} has {len(cells)} values but the header names "
            f"{len(periods)} periods"
        )
    per_share = "eps" in name.lower() or "per share" in name.lower()
    for (period_from, period_to, months, url), cell in zip(periods, cells):
        number = _number(_plain(cell))
        if number is None:
            continue  # "no value" is not zero
        out.append(
            StatementValue(
                statement=statement,
                line=name,
                period_from=period_from,
                period_to=period_to,
                months=months,
                value=number if per_share else number * scale,
                currency=currency,
                disclosure_url=url,
                path=path,
            )
        )
    children = row.get("children")
    if isinstance(children, list):
        for child in children:
            if not isinstance(child, dict):
                raise ValueError("unknown layout: a nested row is not a JSON object")
            _emit(
                child,
                [*parents, name],
                statement=statement,
                scale=scale,
                periods=periods,
                currency=currency,
                out=out,
            )


def parse_api_tree(payload: bytes, url: str, currency: str) -> list[StatementValue]:
    """Every non-empty value of a captured statement answer, in row order.

    The tree nests line items to any depth, so each value carries the path from
    the top row down ("Total Assets > Net loans"). A layout this function does
    not recognise raises ``ValueError`` rather than guessing, because a guessed
    number is worse than a missing one.
    """
    kind = statement_kind(url)
    if kind is None:
        raise ValueError("unknown layout: the URL does not name a statement kind")
    scale = scale_from_url(url)
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, ValueError):
        raise ValueError("unknown layout: the answer is not JSON") from None
    if not isinstance(document, dict):
        raise ValueError("unknown layout: the answer is not a JSON object")
    status = document.get("status")
    if status != 200:
        raise ValueError(f"the answer's status is {status!r}, not 200")
    data = document.get("data")
    if not isinstance(data, list):
        raise ValueError("unknown layout: the answer's data is not a list")

    rows: list[dict[str, Any]] = []
    for raw in data:
        if not isinstance(raw, dict):
            raise ValueError("unknown layout: a row is not a JSON object")
        rows.append(raw)

    header: dict[str, list[Any]] = {}
    for row in rows:
        key = _key(_plain(row.get("name")))
        if key in _PERIOD_HEADERS:
            header["period"] = _values(row)
        elif key in _API_HEADERS:
            header[_API_HEADERS[key]] = _values(row)

    missing = [name for name in ("period", "from", "to", "months", "url") if name not in header]
    if missing:
        raise ValueError(
            "unknown layout: the answer is missing its header row for "
            + ", ".join(sorted(missing))
        )
    columns = len(header["period"])
    if columns < 1:
        raise ValueError("unknown layout: the period header names no period columns")
    if any(len(header[name]) != columns for name in ("from", "to", "months", "url")):
        raise ValueError("unknown layout: the header rows name different numbers of periods")

    periods: list[tuple[date, date, int, str | None]] = []
    for column in range(columns):
        disclosure = _plain(header["url"][column]).strip()
        periods.append(
            (
                _date(_plain(header["from"][column]), "From Date"),
                _date(_plain(header["to"][column]), "To Date"),
                _months(_plain(header["months"][column])),
                disclosure or None,
            )
        )

    statement = STATEMENT_KINDS[kind]
    header_keys = _PERIOD_HEADERS | set(_API_HEADERS)
    out: list[StatementValue] = []
    for row in rows:
        if _key(_plain(row.get("name"))) in header_keys:
            continue
        _emit(
            row,
            [],
            statement=statement,
            scale=scale,
            periods=periods,
            currency=currency,
            out=out,
        )
    return out


def is_quarterly_summary(url: str) -> bool:
    """True for the one URL whose answer is the quarterly summary.

    The summary lives at ``/financials/<companyId>`` and is asked for with
    ``viewType=Q``. The same path answers other views too, and the statement
    answers sit beside it, so both the path and the view have to match.
    """
    parts = urlsplit(url)
    if _QUARTERLY_PATH_RE.search(parts.path) is None:
        return False
    views = parse_qs(parts.query).get("viewType")
    if not views:
        return False
    return views[0].strip().upper() == "Q"


def parse_quarterly(payload: bytes, url: str) -> list[QuarterValue]:
    """Every non-empty value of a captured quarterly summary, in series order.

    ``time`` is ``"Qn YYYY"``; a blank value means the quarter has no figure and
    contributes no row, while parentheses mean negative. The multiplier comes
    from the URL because the answer is printed in the scale the page asked for.
    A layout this function does not recognise raises ``ValueError`` rather than
    guessing, because a guessed number is worse than a missing one.
    """
    scale = scale_from_url(url)
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, ValueError):
        raise ValueError("unknown layout: the answer is not JSON") from None
    if not isinstance(document, dict):
        raise ValueError("unknown layout: the answer is not a JSON object")
    if "status" in document and document["status"] != 200:
        raise ValueError(f"the answer's status is {document['status']!r}, not 200")
    data = document.get("data")
    if not isinstance(data, dict):
        raise ValueError("unknown layout: the answer's data is not an object")

    out: list[QuarterValue] = []
    for series in QUARTERLY_SERIES:
        points = data.get(series)
        if points is None:
            continue
        if not isinstance(points, list):
            raise ValueError(f"unknown layout: {series} is not a list")
        for point in points:
            if not isinstance(point, dict):
                raise ValueError(f"unknown layout: a {series} point is not a JSON object")
            time = _plain(point.get("time")).strip()
            match = _QUARTER_RE.match(time)
            if match is None:
                raise ValueError(
                    f"unknown layout: {series} time {time!r} is not like 'Q2 2026'"
                )
            number = _number(_plain(point.get("value")))
            if number is None:
                continue  # "no value" is not zero
            out.append(
                QuarterValue(
                    series=series,
                    year=int(match.group(2)),
                    quarter=int(match.group(1)),
                    value=number * scale,
                )
            )
    return out


def net_profit_by_period(rows: Sequence[StatementValue]) -> dict[tuple[date, date], float]:
    """The after-tax profit per period, falling back to ``Net income (loss)``.

    The after-tax line is the one that matched EGX's filed figure for COMI, so
    it is preferred whenever the export carries it.
    """
    chosen: dict[tuple[date, date], tuple[int, float]] = {}
    for row in rows:
        key = _key(row.line)
        rank = 0 if key == _AFTER_TAX else 1 if key == _NET_INCOME else None
        if rank is None:
            continue
        period = (row.period_from, row.period_to)
        if period not in chosen or rank < chosen[period][0]:
            chosen[period] = (rank, row.value)
    return {period: value for period, (_, value) in chosen.items()}


def _close(left: float, right: float, tolerance: float) -> bool:
    """Relative closeness, with exact equality for the zero case."""
    if left == right:
        return True
    denominator = max(abs(left), abs(right))
    return denominator > 0 and abs(left - right) <= tolerance * denominator


def identify(
    rows: Sequence[StatementValue],
    candidates: Mapping[str, Mapping[tuple[date, date], Sequence[float]]],
    *,
    tolerance: float = 0.001,
    min_years: int = 2,
) -> str | None:
    """The one ISIN whose EGX filings the export reproduces, else None.

    Either net-profit line may match: the after-tax line and ``Net income
    (loss)`` are both tried, because a company's export may carry one and not
    the other. Two ISINs matching is ambiguity, not a tie to break.
    """
    exported: dict[tuple[date, date], list[float]] = {}
    for row in rows:
        if _key(row.line) in (_AFTER_TAX, _NET_INCOME):
            exported.setdefault((row.period_from, row.period_to), []).append(row.value)

    matches: list[str] = []
    for isin, periods in candidates.items():
        matched = 0
        for period, values in exported.items():
            filed = periods.get(period)
            if not filed:
                continue
            if any(_close(value, other, tolerance) for value in values for other in filed):
                matched += 1
        if matched >= min_years:
            matches.append(isin)
    return matches[0] if len(matches) == 1 else None
