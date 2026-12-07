"""Explainable fundamental scores: value, quality, safety, growth, liquidity and data confidence.

A research ranking, not a buy signal (ADR 0054): it says why a company looks cheap, sound,
risky or excluded, from figures a reader can check. Pure functions; the caller passes each
company's latest annual figures known on the date (``known_at``, D7) and its market data.

Rules (fixed in this module, the same for every date):

* **Groups.** Banks, other financials ("Non-bank financial services") and everything else are
  ranked separately; for financials, debt, EV, margins and cash-flow metrics do not apply.
* **Percentiles.** Each metric is ranked within its group, 0 (worst) to 1 (best). A metric that
  applies but is missing scores **0**: missing data never helps a company.
* **Pillars.** The mean of a pillar's metric percentiles. **Overall** = mean of value, quality
  and safety. Growth, liquidity and data confidence are shown, not in the overall.
* **Excluded** (listed with the reason, never ranked): a loss or negative equity in the latest
  year, figures older than 18 months, median value traded under EGP 1m a session, under half of
  the applicable metrics present, or (non-financials) interest cover under 1.5 or net debt over
  4 x EBITDA.
* **Data checks** (excluded, reason "data check"): our earnings yield more than 3x away from
  the one EGX's own P/E implies (a unit or currency slip in one of the two), or a figure no real
  company shows: earnings yield over 100%, book/price over 10x, gross margin over 100%,
  operating margin over 150%, ROE over 200%.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

__all__ = ["Company", "Scored", "METRICS", "score_companies"]

MIN_VALUE_TRADED = 1_000_000.0
MIN_CONFIDENCE = 0.5
MIN_INTEREST_COVER = 1.5
MAX_NET_DEBT_TO_EBITDA = 4.0
STALE_MONTHS = 18
TAX_RATE = 0.225              # Egypt's corporate rate, for ROIC's after-tax EBIT


@dataclass(frozen=True)
class Company:
    """One company's latest known annual year (amounts in EGP) and today's market data."""

    isin: str
    ticker: str
    sector: str
    months_old: float                       # months from fiscal year end to the scoring date
    market_cap: float | None
    median_value_traded: float | None       # EGP, last 60 sessions
    net_income: float | None
    equity: float | None
    revenue: float | None = None
    total_assets: float | None = None
    cfo: float | None = None
    capex: float | None = None              # any sign; its size is used
    cash: float | None = None
    debt: float | None = None               # long-term + short-term
    ebit: float | None = None
    ebitda: float | None = None
    gross_profit: float | None = None
    finance_cost: float | None = None       # any sign; its size is used
    current_assets: float | None = None
    current_liabilities: float | None = None
    dividend_yield: float | None = None     # shown only
    prior_net_income: float | None = None   # the year before
    prior_revenue: float | None = None
    prior_shares: float | None = None
    shares: float | None = None
    profitable_years: int | None = None     # of the last five held
    years_held: int | None = None
    known_by_announcement: bool = True      # False: dated by the D7 fallback rule
    exchange_pe: float | None = None        # EGX's own P/E on the date, for the cross-check


@dataclass
class Scored:
    isin: str
    ticker: str
    sector: str
    group: str
    status: str                             # "ranked" or "excluded"
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, float | None] = field(default_factory=dict)
    value: float | None = None
    quality: float | None = None
    safety: float | None = None
    growth: float | None = None
    liquidity: float | None = None
    confidence: float | None = None
    overall: float | None = None
    rank: int | None = None


def _div(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b == 0 else a / b


def _group(sector: str) -> str:
    return "bank" if sector == "Banks" else "financial" if sector == "Non-bank financial services" else "company"


def _metrics(c: Company, group: str) -> dict[str, float | None]:
    """name -> value (higher is better) for the metrics that apply to ``group``."""
    fin = group != "company"
    m: dict[str, float | None] = {
        "earnings_yield": _div(c.net_income, c.market_cap),
        "book_to_price": _div(c.equity, c.market_cap),
        "roe": _div(c.net_income, c.equity),
        "profitable_years": _div(float(c.profitable_years) if c.profitable_years is not None else None,
                                 float(c.years_held) if c.years_held else None),
        "revenue_growth": _div(c.revenue, c.prior_revenue),
        "profit_growth": (None if c.net_income is None or not c.prior_net_income or c.prior_net_income <= 0
                          else c.net_income / c.prior_net_income),
        "no_dilution": None if not c.shares or not c.prior_shares else -(c.shares / c.prior_shares),
    }
    if fin:
        m["capital_ratio"] = _div(c.equity, c.total_assets)          # a financial's cushion against losses
        return m
    fcf = None if c.cfo is None or c.capex is None else c.cfo - abs(c.capex)
    ev = None if c.market_cap is None or c.debt is None or c.cash is None else c.market_cap + c.debt - c.cash
    net_debt = None if c.debt is None or c.cash is None else c.debt - c.cash
    invested = None if c.equity is None or net_debt is None else c.equity + net_debt
    m |= {
        "fcf_yield": _div(fcf, c.market_cap),
        "ebitda_to_ev": _div(c.ebitda, ev) if ev and ev > 0 else None,
        "roic": _div(None if c.ebit is None else c.ebit * (1 - TAX_RATE), invested) if invested and invested > 0 else None,
        "gross_margin": _div(c.gross_profit, c.revenue),
        "operating_margin": _div(c.ebit, c.revenue),
        "cash_conversion": None if (r := _div(c.cfo, c.net_income)) is None else min(r, 2.0),
        "interest_cover": (None if c.ebit is None or c.finance_cost is None
                           else 100.0 if c.finance_cost == 0 else c.ebit / abs(c.finance_cost)),
        "low_net_debt": (None if net_debt is None or c.ebitda is None or c.ebitda <= 0
                         else -(net_debt / c.ebitda)),
        "current_ratio": _div(c.current_assets, c.current_liabilities),
    }
    return m


#: pillar -> metric names (only those applying to the group are used)
METRICS: dict[str, tuple[str, ...]] = {
    "value": ("earnings_yield", "book_to_price", "fcf_yield", "ebitda_to_ev"),
    "quality": ("roe", "roic", "gross_margin", "operating_margin", "cash_conversion", "profitable_years"),
    # no_dilution is shown, not scored: shares_est is profit / EPS, too noisy until listed-share history is held
    "safety": ("interest_cover", "low_net_debt", "current_ratio", "capital_ratio"),
    "growth": ("revenue_growth", "profit_growth"),
}

_LABEL = {"earnings_yield": "earnings yield", "book_to_price": "book/price", "fcf_yield": "free-cash-flow yield",
          "ebitda_to_ev": "EBITDA/EV", "roe": "ROE", "roic": "ROIC", "gross_margin": "gross margin",
          "operating_margin": "operating margin", "cash_conversion": "cash conversion",
          "profitable_years": "profitable years", "interest_cover": "interest cover",
          "low_net_debt": "net debt/EBITDA", "capital_ratio": "equity/assets", "current_ratio": "current ratio", "no_dilution": "share count",
          "revenue_growth": "revenue growth", "profit_growth": "profit growth"}


#: metric -> the most a real company shows (above: a data error, not a bargain)
PLAUSIBLE_MAX = {"earnings_yield": 1.0, "book_to_price": 10.0, "gross_margin": 1.0, "operating_margin": 1.5, "roe": 2.0}
PE_TOLERANCE = 3.0


def _data_checks(c: Company, m: dict[str, float | None]) -> list[str]:
    out = [f"data check: {_LABEL[k]} {_fmt(k, v)} is not plausible" for k, top in PLAUSIBLE_MAX.items()
           if (v := m.get(k)) is not None and v > top]
    ey = m.get("earnings_yield")
    if ey and ey > 0 and c.exchange_pe and c.exchange_pe > 0:
        ratio = ey * c.exchange_pe
        if not 1 / PE_TOLERANCE <= ratio <= PE_TOLERANCE:
            out.append(f"data check: earnings yield {ey:.1%} disagrees with EGX's P/E {c.exchange_pe:.1f} "
                       f"({1 / c.exchange_pe:.1%})")
    return out


_PLURAL = {"bank": "banks", "financial": "other financials", "company": "companies"}


def _exclusions(c: Company, m: dict[str, float | None], group: str, confidence: float) -> list[str]:
    out = _data_checks(c, m)
    if c.net_income is None or c.net_income <= 0:
        out.append("loss (or no profit figure) in the latest year")
    if c.equity is None or c.equity <= 0:
        out.append("negative (or missing) equity")
    if c.months_old > STALE_MONTHS:
        out.append(f"latest figures {c.months_old:.0f} months old")
    if c.median_value_traded is None or c.median_value_traded < MIN_VALUE_TRADED:
        out.append("trades under EGP 1m a session")
    if c.market_cap is None or c.market_cap <= 0:
        out.append("no market value")
    if confidence < MIN_CONFIDENCE:
        out.append(f"only {confidence:.0%} of the figures held")
    if group == "company":
        cover, nd = m.get("interest_cover"), m.get("low_net_debt")
        if cover is not None and cover < MIN_INTEREST_COVER:
            out.append(f"interest cover {cover:.1f}x (under {MIN_INTEREST_COVER}x)")
        if nd is not None and -nd > MAX_NET_DEBT_TO_EBITDA:
            out.append(f"net debt {-nd:.1f}x EBITDA (over {MAX_NET_DEBT_TO_EBITDA:.0f}x)")
    return out


def _percentiles(values: dict[str, float | None]) -> dict[str, float]:
    """isin -> 0..1 among the present values (ties share the mean rank); missing -> 0."""
    present = sorted((v, k) for k, v in values.items() if v is not None)
    out = {k: 0.0 for k in values}
    n = len(present)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and present[j + 1][0] == present[i][0]:
            j += 1
        p = 1.0 if n == 1 else ((i + j) / 2) / (n - 1)
        for k in range(i, j + 1):
            out[present[k][1]] = p
        i = j + 1
    return out


def _fmt(name: str, v: float) -> str:
    if name in ("cash_conversion", "interest_cover", "current_ratio", "revenue_growth", "profit_growth"):
        return f"{v:.2f}x"
    if name == "low_net_debt":
        return f"{-v:.1f}x"
    if name == "no_dilution":
        return f"{-v - 1:+.0%}"
    return f"{v:.1%}"


def score_companies(companies: Sequence[Company]) -> list[Scored]:
    """Score, exclude and rank; ranked companies first (best overall first), then the excluded."""
    rows: list[Scored] = []
    metrics: dict[str, dict[str, float | None]] = {}
    for c in companies:
        group = _group(c.sector)
        m = _metrics(c, group)
        applicable = [k for k in m if k != "no_dilution"]
        confidence = sum(m[k] is not None for k in applicable) / len(applicable)
        confidence *= 1.0 if c.known_by_announcement else 0.8
        s = Scored(c.isin, c.ticker, c.sector, group, "ranked", metrics=m, confidence=confidence)
        s.reasons = _exclusions(c, m, group, confidence)
        if s.reasons:
            s.status = "excluded"
        rows.append(s)
        metrics[c.isin] = m
    liquidity = {c.isin: c.median_value_traded for c in companies}
    for group in ("bank", "financial", "company"):
        members = [s for s in rows if s.group == group and s.status == "ranked"]
        if not members:
            continue
        ranks: dict[str, dict[str, float]] = {}
        for name in {k for s in members for k in s.metrics}:
            ranks[name] = _percentiles({s.isin: s.metrics.get(name) for s in members})
        liq = _percentiles({s.isin: liquidity[s.isin] for s in members})
        for s in members:
            for pillar, names in METRICS.items():
                used = [ranks[n][s.isin] for n in names if n in s.metrics]
                setattr(s, pillar, sum(used) / len(used) if used else None)
            s.liquidity = liq[s.isin]
            parts = [p for p in (s.value, s.quality, s.safety) if p is not None]
            s.overall = sum(parts) / len(parts)
            scored = sorted(((ranks[n][s.isin], n) for n in s.metrics if n in ranks and n in
                             {x for v in METRICS.values() for x in v}), reverse=True)
            best = [f"{_LABEL[n]} {_fmt(n, v)} (top {max(1 - p, 0.01):.0%} of {_PLURAL[group]})" for p, n in scored[:2]
                    if (v := s.metrics[n]) is not None and p >= 0.7]
            worst = [f"{_LABEL[n]} " + ("missing" if s.metrics[n] is None else _fmt(n, s.metrics[n] or 0.0))
                     for p, n in scored[-2:] if p <= 0.3]
            s.reasons = ([f"strong: {'; '.join(best)}"] if best else []) + ([f"weak: {'; '.join(worst)}"] if worst else [])
    ranked = sorted((s for s in rows if s.status == "ranked"), key=lambda s: (-(s.overall or 0.0), s.ticker))
    for i, s in enumerate(ranked, 1):
        s.rank = i
    return ranked + sorted((s for s in rows if s.status == "excluded"), key=lambda s: s.ticker)
