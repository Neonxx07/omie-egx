"""The Macro agent: Egypt's monthly macro facts as findings, each dated by when it was public.

Why: macro figures sat in ``omie_egx.duckdb`` and the T-bill file, read only by studies. As
findings they are one dated record the brief, the advisor and later research read alike.

Facts only, no thresholds and no signals (ADR 0054): annual inflation, the real 3-month T-bill
yield, reserves, the pound, and the commodities Egypt imports or holds, each with its change.

**No look-ahead.** ``known_at`` is the observation's ``knowledge_date``, its publication date as
the store records it (conservative lags for IMF data), never the month it describes. A
comparison month is read as it was known on that same day, so a later revision never leaks in.
The real rate uses the latest T-bill auction on or before the inflation figure's date. Its
definition is the 2026-11-14 pilot's (``trader.cash_switch.signal_realrate``): yield minus
annual inflation, in points; the pilot's 5-point switch is not applied here.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from trader.findings import Finding

__all__ = ["MARKET", "SERIES", "Obs", "macro_findings"]

MARKET = "MARKET"   # findings about the whole market carry this in place of an ISIN


@dataclass(frozen=True)
class Obs:
    effective: date   # the month (end) the value describes
    known: date       # when it was public
    value: float


#: series id -> (check, plain name, unit word). Changes are month on month.
SERIES: dict[str, tuple[str, str, str]] = {
    "EGY_RESERVES_TOTAL_USD": ("reserves", "Egypt's international reserves (IMF)", "usd"),
    "EGY_FX_EOP": ("egp_per_usd", "EGP per US dollar at month end (IMF)", "egp"),
    "WB_BRENT_USD_BBL": ("brent", "Brent crude (World Bank), $ a barrel", "price"),
    "WB_WHEAT_US_HRW_USD_MT": ("wheat", "US wheat (World Bank), $ a tonne", "price"),
    "WB_GOLD_USD_TOZ": ("gold", "Gold (World Bank), $ an ounce", "price"),
}
CPI = "EGY_CPI_ALL_IX"


def _month(d: date, back: int) -> tuple[int, int]:
    m = d.year * 12 + d.month - 1 - back
    return m // 12, m % 12 + 1


def _as_known(obs: Sequence[Obs], month: tuple[int, int], on: date) -> float | None:
    """The value for ``month`` as it was known on ``on``: the latest vintage public by then."""
    vintages = [o for o in obs if (o.effective.year, o.effective.month) == month and o.known <= on]
    return max(vintages, key=lambda o: o.known).value if vintages else None


def _first_reports(obs: Sequence[Obs]) -> list[Obs]:
    """Each month once, as first published: a finding says what became known, and when."""
    first: dict[tuple[int, int], Obs] = {}
    for o in sorted(obs, key=lambda o: o.known):
        first.setdefault((o.effective.year, o.effective.month), o)
    return sorted(first.values(), key=lambda o: o.effective)


def _word(value: float, unit: str) -> str:
    if unit == "usd":
        return f"${value / 1e9:,.1f}bn"
    return f"{value:,.2f}"


def _finding(check: str, claim: str, figures: dict[str, float], o: Obs, source: str) -> Finding:
    return Finding(MARKET, "EGX", "macro", "macro", check, claim, figures, o.effective, o.known, source, "",
                   "indirect")


def macro_findings(series: Mapping[str, Sequence[Obs]], tbills: Sequence[tuple[date, float]]) -> list[Finding]:
    """Every month's facts that can be stated from the data passed in."""
    out: list[Finding] = []
    for sid, (check, name, unit) in SERIES.items():
        obs = series.get(sid, ())
        for o in _first_reports(obs):
            before = _as_known(obs, _month(o.effective, 1), o.known)
            if not before:
                continue
            change = o.value / before - 1
            out.append(_finding(check, f"{name}: {_word(o.value, unit)} at the end of {o.effective:%b %Y}, "
                                f"{change:+.1%} on the month", {"value": o.value, "change": change}, o, sid))

    cpi = series.get(CPI, ())
    auctions = sorted(tbills)
    days = [d for d, _ in auctions]
    for o in _first_reports(cpi):
        year_ago = _as_known(cpi, _month(o.effective, 12), o.known)
        if not year_ago:
            continue
        inflation = (o.value / year_ago - 1) * 100
        prior, prior_year = _as_known(cpi, _month(o.effective, 1), o.known), _as_known(cpi, _month(o.effective, 13),
                                                                                         o.known)
        was = f", from {(prior / prior_year - 1) * 100:.1f}% the month before" if prior and prior_year else ""
        out.append(_finding("inflation", f"Annual inflation (IMF CPI, all items) was {inflation:.1f}% in "
                            f"{o.effective:%b %Y}{was}", {"inflation_pct": inflation}, o, CPI))
        k = bisect_right(days, o.known)
        if k:
            auction_day, yield_pct = auctions[k - 1]
            real = yield_pct - inflation
            out.append(_finding("real_tbill_yield", f"Real 3-month T-bill yield {real:+.1f} points: the {auction_day} "
                                f"auction's {yield_pct:.2f}% minus {inflation:.1f}% annual inflation to "
                                f"{o.effective:%b %Y}", {"real_points": real, "yield_pct": yield_pct,
                                                         "inflation_pct": inflation},
                                o, f"{CPI}; CBE 91-day auctions (reference/tbill_91d.csv)"))
    return out
