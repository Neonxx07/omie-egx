"""The fundamentals agent: fixed checks over the Mubasher statements, written as findings.

It reads twelve-month rows only, takes the latest filed copy of a line, and says
what it sees with the figures it used. No score, no ranking and no advice: the
blend and the journal decide what a finding is worth. ``known_at`` is the period
end plus 100 days until EGX announcement dates are joined (a later task).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import polars as pl

from trader.findings import Finding

__all__ = ["KNOWN_LAG_DAYS", "fundamental_findings"]

#: Until EGX announcement dates are joined, a year's figures are assumed knowable this long after its end.
KNOWN_LAG_DAYS = 100
SOURCE = "silver/mubasher_statements"

#: The exact line and statement names the agent reads; anything else is left alone.
_LINES = {
    ("Income Statement", "Net income (loss)"): "net_income",
    ("Cash Flow", "Cash flow from operations CFO"): "cfo",
    ("Balance Sheet", "Total equity"): "total_equity",
    ("Balance Sheet", "Total Assets"): "total_assets",
    ("Balance Sheet", "Total liabilities"): "total_liabilities",
}
_REQUIRED = {"isin", "ticker", "statement", "line", "period_to", "months", "value", "file_sha256"}


@dataclass(frozen=True)
class _Figure:
    period_to: date
    value: float
    file_sha256: str


@dataclass(frozen=True)
class _Row:
    isin: str
    ticker: str
    statement: str
    line: str
    period_to: date
    value: float
    file_sha256: str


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


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _annual_rows(statements: pl.DataFrame) -> dict[tuple[str, str, str, date], _Row]:
    """Twelve-month rows, one per (isin, statement, line, period): the last copy given wins."""
    if not _REQUIRED <= set(statements.columns):
        return {}
    chosen: dict[tuple[str, str, str, date], _Row] = {}
    for row in statements.filter(pl.col("months") == 12).iter_rows(named=True):
        isin, ticker = row.get("isin"), row.get("ticker")
        statement, line = row.get("statement"), row.get("line")
        period_to, value = _as_date(row.get("period_to")), _as_float(row.get("value"))
        if not isin or not ticker or not statement or not line or period_to is None or value is None:
            continue
        sha = str(row.get("file_sha256") or "")
        key = (str(isin), str(statement), str(line), period_to)
        chosen[key] = _Row(str(isin), str(ticker), str(statement), str(line), period_to, value, sha)
    return chosen


def _known(period_to: date) -> date:
    return period_to + timedelta(days=KNOWN_LAG_DAYS)


def _sha(*figures: _Figure) -> str:
    """The newest row used: the latest period's file, or the first copy that names one."""
    return next((f.file_sha256 for f in figures if f.file_sha256), "")


def fundamental_findings(statements: pl.DataFrame) -> list[Finding]:
    """Every check that holds, one finding per company per year, with the figures used."""
    tickers: dict[str, str] = {}
    series: dict[str, dict[str, dict[int, _Figure]]] = {}
    for row in _annual_rows(statements).values():
        name = _LINES.get((row.statement, row.line))
        if name is None:
            continue
        tickers[row.isin] = row.ticker
        by_year = series.setdefault(row.isin, {}).setdefault(name, {})
        year = row.period_to.year
        current = by_year.get(year)
        if current is None or row.period_to > current.period_to:
            by_year[year] = _Figure(row.period_to, row.value, row.file_sha256)

    findings: list[Finding] = []
    for isin in sorted(series):
        ticker = tickers[isin]
        lines = series[isin]
        net, cfo = lines.get("net_income", {}), lines.get("cfo", {})
        equity, assets, liabilities = (lines.get("total_equity", {}), lines.get("total_assets", {}),
                                       lines.get("total_liabilities", {}))
        years = sorted(set(net) | set(cfo) | set(equity) | set(assets) | set(liabilities))
        for year in years:
            this_net, prior_net = net.get(year), net.get(year - 1)

            # 1. Two years of profit that operating cash flow did not confirm.
            this_cfo, prior_cfo = cfo.get(year), cfo.get(year - 1)
            if (this_net is not None and prior_net is not None and this_cfo is not None
                    and prior_cfo is not None
                    and this_net.value > 0 and prior_net.value > 0
                    and this_cfo.value < this_net.value and prior_cfo.value < prior_net.value):
                findings.append(Finding(
                    isin, ticker, "fundamentals", "fundamental", "cfo_below_net_income_2y",
                    f"Operating cash flow was below net income in {year - 1} and {year}.",
                    {"net_income": this_net.value, "cfo": this_cfo.value,
                     "prior_net_income": prior_net.value, "prior_cfo": prior_cfo.value},
                    this_net.period_to, _known(this_net.period_to), SOURCE,
                    _sha(this_net, this_cfo, prior_net, prior_cfo), "direct"))

            # 2. Liabilities have eaten the equity.
            this_equity = equity.get(year)
            if this_equity is not None and this_equity.value < 0:
                findings.append(Finding(
                    isin, ticker, "fundamentals", "fundamental", "negative_equity",
                    f"Total equity was negative at the end of {year}.",
                    {"total_equity": this_equity.value},
                    this_equity.period_to, _known(this_equity.period_to), SOURCE,
                    _sha(this_equity), "direct"))

            # 3. A profit turning into a loss, or the other way round.
            if this_net is not None and prior_net is not None:
                if prior_net.value <= 0 < this_net.value:
                    findings.append(Finding(
                        isin, ticker, "fundamentals", "fundamental", "profit_turn_up",
                        f"Net income turned to profit in {year}.",
                        {"net_income": this_net.value, "prior_net_income": prior_net.value},
                        this_net.period_to, _known(this_net.period_to), SOURCE,
                        _sha(this_net, prior_net), "direct"))
                elif prior_net.value > 0 >= this_net.value:
                    findings.append(Finding(
                        isin, ticker, "fundamentals", "fundamental", "profit_turn_down",
                        f"Net income turned to loss in {year}.",
                        {"net_income": this_net.value, "prior_net_income": prior_net.value},
                        this_net.period_to, _known(this_net.period_to), SOURCE,
                        _sha(this_net, prior_net), "direct"))

            # 4. Assets do not equal liabilities plus equity: a data-quality flag, not a verdict.
            this_assets, this_liabilities = assets.get(year), liabilities.get(year)
            if (this_assets is not None and this_liabilities is not None and this_equity is not None
                    and abs(this_assets.value - (this_liabilities.value + this_equity.value))
                    > 0.01 * this_assets.value):
                findings.append(Finding(
                    isin, ticker, "fundamentals", "fundamental", "balance_sheet_gap",
                    f"The balance sheet does not add up in {year}.",
                    {"total_assets": this_assets.value, "total_liabilities": this_liabilities.value,
                     "total_equity": this_equity.value},
                    this_assets.period_to, _known(this_assets.period_to), SOURCE,
                    _sha(this_assets, this_liabilities, this_equity), "direct"))
    return findings
