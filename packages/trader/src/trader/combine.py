"""The combine table: one row per company and fiscal year, dated by when the market could know it.

Why this exists: every later rule and every stock card needs the same few annual
figures, and needs to know the day they became public. Without that date a
backtest happily buys on a year that had not been announced yet. This module
joins Mubasher's annual statements to EGX's results announcements and records,
for each company-year, the earliest announcement date (or the fallback of a
hundred days after the year end), so downstream code can ask what was visible
on a given day.

Nothing is filled forward and nothing is estimated: a missing figure stays
null. ``shares_est`` is the one deliberate estimate, and it says so in its name.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl

__all__ = ["FALLBACK_LAG_DAYS", "FIELDS", "as_of", "combine"]

#: Output column -> (statement, exact line name in the Mubasher table).
FIELDS: dict[str, tuple[str, str]] = {
    "net_income": ("Income Statement", "Net income (loss)"),
    "revenue": ("Income Statement", "Total revenue"),
    "eps": ("Income Statement", "Reported EPS, basic"),
    "cfo": ("Cash Flow", "Cash flow from operations CFO"),
    "capex": ("Cash Flow", "Purchase of property, plant & equip."),
    "total_assets": ("Balance Sheet", "Total Assets"),
    "total_liabilities": ("Balance Sheet", "Total liabilities"),
    "total_equity": ("Balance Sheet", "Total equity"),
    "parent_equity": ("Balance Sheet", "Parent equity"),
    "cash": ("Balance Sheet", "Cash & cash balances, total"),
}

#: A year's figures are assumed public this long after its end when EGX has no announcement.
FALLBACK_LAG_DAYS = 100
ANNUAL_MONTHS = 12
#: An announcement's period start may sit this many days either side of the year start.
SPAN_SLACK_DAYS = 10
#: Full-year results cannot be out sooner than this after the year end, so such a date is mislabelled.
MIN_ANNOUNCE_LAG_DAYS = 14
MATCH_TOLERANCE = 0.02
#: EGX filings are often in thousands or millions; a figure this close after scaling matches.
SCALES = (1.0, 1e3, 1e6)
#: Which scope to trust first when EGX's own net profit is compared with Mubasher's.
SCOPE_ORDER: dict[str | None, int] = {"consolidated": 0, None: 1, "standalone": 2}

SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "fiscal_year_end": pl.Date,
    "currency": pl.Utf8,
    **{name: pl.Float64 for name in FIELDS},
    "shares_est": pl.Float64,
    "known_at": pl.Date,
    "known_at_source": pl.Utf8,
    "egx_net_profit": pl.Float64,
    "egx_match": pl.Boolean,
    "source_sha256": pl.Utf8,
})

_ANNOUNCEMENT_COLUMNS = {"isin", "announced_at", "shape", "scope", "period_start", "period_end", "net_profit"}


@dataclass(frozen=True)
class _Line:
    value: float | None
    sha: str
    ticker: str
    currency: str


@dataclass(frozen=True)
class _Announcement:
    announced: datetime
    period_start: date
    scope: str | None
    net_profit: float | None


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _moment(value: object) -> datetime | None:
    """A stored timestamp as a naive datetime, so two of them compare."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
    return None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _year_back(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:                          # 29 February
        return day.replace(year=day.year - 1, day=28)


def _year_start(fiscal_year_end: date) -> date:
    """The first day of the year that ends on ``fiscal_year_end``."""
    return _year_back(fiscal_year_end) + timedelta(days=1)


def _latest_annual_lines(statements: pl.DataFrame) -> dict[tuple[str, str, str, date], _Line]:
    """Twelve-month lines, one per (isin, statement, line, period end): the latest import wins.

    Mubasher restates figures, so the same line for the same period can appear
    more than once. The newest import is the copy the market was reading.
    """
    chosen: dict[tuple[str, str, str, date], tuple[datetime, _Line]] = {}
    for row in statements.filter(pl.col("months") == ANNUAL_MONTHS).iter_rows(named=True):
        isin, statement, line = row.get("isin"), row.get("statement"), row.get("line")
        period_to = _as_date(row.get("period_to"))
        if not isin or not statement or not line or period_to is None:
            continue
        imported = _moment(row.get("imported_at")) or datetime.min
        key = (str(isin), str(statement), str(line), period_to)
        current = chosen.get(key)
        if current is not None and current[0] > imported:
            continue
        chosen[key] = (imported, _Line(_as_float(row.get("value")), str(row.get("file_sha256") or ""),
                                       str(row.get("ticker") or ""), str(row.get("currency") or "")))
    return {key: line for key, (_, line) in chosen.items()}


def _results_announcements(announcements: pl.DataFrame) -> dict[tuple[str, date], list[_Announcement]]:
    """Results announcements by (isin, period end); any other shape is not a results form."""
    if announcements.is_empty() or not _ANNOUNCEMENT_COLUMNS <= set(announcements.columns):
        return {}
    out: dict[tuple[str, date], list[_Announcement]] = {}
    for row in announcements.filter(pl.col("shape") == "results").iter_rows(named=True):
        isin = row.get("isin")
        end = _as_date(row.get("period_end"))
        start = _as_date(row.get("period_start"))
        announced = _moment(row.get("announced_at"))
        if not isin or end is None or start is None or announced is None:
            continue
        scope = row.get("scope")
        out.setdefault((str(isin), end), []).append(_Announcement(
            announced, start, scope if scope in ("consolidated", "standalone") else None,
            _as_float(row.get("net_profit"))))
    return out


def _matching(by_end: dict[tuple[str, date], list[_Announcement]], isin: str, end: date) -> list[_Announcement]:
    """Announcements for this year whose period spans twelve months from its start.

    An announcement dated within days of the year end cannot be that year's full
    results, so it is ignored: using it would leak future figures into the past.
    """
    start = _year_start(end)
    return [a for a in by_end.get((isin, end), [])
            if abs((a.period_start - start).days) <= SPAN_SLACK_DAYS
            and (a.announced.date() - end).days >= MIN_ANNOUNCE_LAG_DAYS]


def _matches_egx(net_income: float, egx_net_profit: float) -> bool:
    """Whether the two figures agree, allowing EGX's thousands or millions."""
    return any(abs(net_income - egx_net_profit * scale) <= MATCH_TOLERANCE * abs(egx_net_profit * scale)
               for scale in SCALES)


def combine(statements: pl.DataFrame, announcements: pl.DataFrame) -> pl.DataFrame:
    """One row per (isin, fiscal year end) with the figures and the day the market could know them."""
    if statements.is_empty():
        return pl.DataFrame(schema=SCHEMA)
    by_end = _results_announcements(announcements)
    lines = _latest_annual_lines(statements)

    yearly: dict[tuple[str, date], dict[tuple[str, str], _Line]] = {}
    for (isin, statement, line, end), figure in lines.items():
        yearly.setdefault((isin, end), {})[(statement, line)] = figure

    records: list[dict[str, Any]] = []
    for (isin, end), figures in sorted(yearly.items()):
        matched = _matching(by_end, isin, end)
        if matched:
            known_at = max(min(a.announced for a in matched).date(), end)
            known_at_source = "egx_announcement"
        else:
            known_at = end + timedelta(days=FALLBACK_LAG_DAYS)
            known_at_source = "fallback_100d"

        preferred = sorted(matched, key=lambda a: (SCOPE_ORDER.get(a.scope, len(SCOPE_ORDER)), a.announced))
        egx_net_profit = preferred[0].net_profit if preferred else None

        net_line = figures.get(FIELDS["net_income"])
        net_income = net_line.value if net_line else None
        eps_line = figures.get(FIELDS["eps"])
        eps = eps_line.value if eps_line else None
        shares_est: float | None = None
        if net_income is not None and eps is not None and eps != 0:
            estimate = net_income / eps
            shares_est = estimate if estimate > 0 else None

        egx_match: bool | None = None
        if net_income is not None and egx_net_profit is not None:
            egx_match = _matches_egx(net_income, egx_net_profit)

        ordered = sorted(figures.items())
        ticker = (net_line.ticker if net_line and net_line.ticker
                  else next((line.ticker for _, line in ordered if line.ticker), ""))
        currency = (net_line.currency if net_line and net_line.currency
                    else next((line.currency for _, line in ordered if line.currency), ""))

        records.append({
            "isin": isin,
            "ticker": ticker,
            "fiscal_year_end": end,
            "currency": currency,
            **{name: figures[key].value if key in figures else None for name, key in FIELDS.items()},
            "shares_est": shares_est,
            "known_at": known_at,
            "known_at_source": known_at_source,
            "egx_net_profit": egx_net_profit,
            "egx_match": egx_match,
            "source_sha256": net_line.sha if net_line else "",
        })
    return pl.DataFrame(records, schema=SCHEMA)


def as_of(table: pl.DataFrame, day: date) -> pl.DataFrame:
    """What an investor could see on ``day``: each company's latest year known by then."""
    return (table.filter(pl.col("known_at") <= day)
                 .filter(pl.col("fiscal_year_end") == pl.col("fiscal_year_end").max().over("isin"))
                 .sort(["isin", "fiscal_year_end"]))
