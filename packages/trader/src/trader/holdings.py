"""The owner's holdings, valued on OMIE's own prices where it has them.

Read from ``egx_data/reference/holdings.json`` (private, gitignored; entered by
the owner from their broker's screen). Stocks are valued at the latest EGX
close OMIE holds; funds are not traded on EGX, so they keep the price the owner
entered and say so. Each stock carries what OMIE can say about it — its own
trend against the 200-day average, the last 20 sessions, today's signals —
or states plainly that the history is not yet held.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from trader.data import Series, _market_watch
from trader.regime import _average
from trader.scan import ScanResult
from trader.sizing import Limits

__all__ = ["HOLDINGS_FILE", "Holding", "Portfolio", "load_portfolio"]

HOLDINGS_FILE = Path("reference") / "holdings.json"
TREND_WINDOW = 200


@dataclass(frozen=True)
class Holding:
    ticker: str
    kind: str                      # "stock" | "fund"
    units: float
    cost: float
    price: float
    price_basis: str
    sessions_held: int             # price history OMIE holds for it (0 for funds)
    above_trend: bool | None       # close above its own 200-day average; None without the history
    change_20: float | None
    signals: tuple[str, ...]
    fund_type: str = ""          # money_market | gold | equity | fixed_income, as recorded
    pays_out: bool = False       # pays its income to the wallet, so the price gain understates the return

    @property
    def value(self) -> float:
        return self.units * self.price

    @property
    def gain(self) -> float:
        return self.units * (self.price - self.cost)

    @property
    def gain_pct(self) -> float:
        return self.price / self.cost - 1


@dataclass(frozen=True)
class Portfolio:
    source: str
    as_of: date
    cash: float
    holdings: tuple[Holding, ...]
    index_fund: str = ""         # the owner's EGX 30 index fund, for the trend rule's "in the market"
    cash_fund: str = ""          # the money-market fund for its "cash"

    @property
    def total(self) -> float:
        return self.cash + sum(h.value for h in self.holdings)

    def share(self, kind: str) -> float:
        return sum(h.value for h in self.holdings if h.kind == kind) / self.total

    @property
    def limits(self) -> Limits:
        return Limits(capital=self.total)

    def over_cap(self) -> list[Holding]:
        """Positions above the one-position cap; a money-market fund is cash-like and exempt."""
        cap = self.limits.position_cap_fraction * self.total
        return [h for h in self.holdings if h.value > cap and h.fund_type != "money_market"]

    def exposure(self) -> dict[str, float]:
        """Share of the whole by what the money is exposed to."""
        out = {"shares": 0.0, "equity funds": 0.0, "gold": 0.0, "money market": 0.0, "other funds": 0.0,
               "cash": self.cash}
        for h in self.holdings:
            key = ("shares" if h.kind == "stock" else {"equity": "equity funds", "gold": "gold",
                   "money_market": "money market"}.get(h.fund_type, "other funds"))
            out[key] += h.value
        return {k: v / self.total for k, v in out.items() if v}


def _resolve(root: Path) -> dict[str, str]:
    """Ticker → ISIN from the latest market-watch capture."""
    captures = sorted((root / "raw" / "daily").glob("*/market-watch.json"))
    if not captures:
        return {}
    rows = json.loads(captures[-1].read_text(encoding="utf-8"))["data"]["data"]
    return {str(r.get("reuters") or r["isin"]).removesuffix(".CA"): str(r["isin"]) for r in rows}


def load_portfolio(root: Path, market: list[Series], signals: list[ScanResult]) -> Portfolio | None:
    path = root / HOLDINGS_FILE
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    as_of = date.fromisoformat(raw["as_of"])
    isins = _resolve(root)
    live = _market_watch(root)
    series = {s.isin: s for s in market}
    firing: dict[str, list[str]] = {}
    for r in signals:
        firing.setdefault(r.signal.ticker, []).append(
            f"{r.signal.direction.value} {r.signal.setup} ({r.signal.status.value})")

    out: list[Holding] = []
    for p in raw["positions"]:
        ticker, kind = str(p["ticker"]), str(p["kind"])
        units, cost = float(p["units"]), float(p["cost"])
        isin = isins.get(ticker)
        if kind == "stock" and isin and (isin in series or isin in live):
            s = series.get(isin)
            if s is not None:
                close, days = s.close, s.dates
            else:
                days = sorted(live[isin])
                close = np.asarray([live[isin][d][0] for d in days])
            k = len(close) - 1
            avg = _average(s.close, TREND_WINDOW)[k] if s is not None and k + 1 >= TREND_WINDOW else None
            out.append(Holding(ticker, kind, units, cost, float(close[k]), f"EGX close {days[k]}", k + 1,
                               None if avg is None else bool(close[k] > avg),
                               float(close[k] / close[k - 20] - 1) if k >= 20 else None,
                               tuple(firing.get(ticker, ()))))
        else:
            basis = f"your broker, {as_of}" if kind == "fund" else f"your broker, {as_of} (not found on EGX)"
            out.append(Holding(ticker, kind, units, cost, float(p.get("price") or cost), basis, 0, None, None, (),
                               str(p.get("fund_type") or ""), bool(p.get("pays_dividends"))))
    switch = raw.get("switch") or {}
    cash_fund = str(switch.get("cash_fund") or next((h.ticker for h in out if h.fund_type == "money_market"), ""))
    return Portfolio(str(raw.get("source") or ""), as_of, float(raw.get("cash_egp") or 0), tuple(out),
                     str(switch.get("index_fund") or ""), cash_fund)
