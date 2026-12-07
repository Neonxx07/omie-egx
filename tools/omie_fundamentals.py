"""Research ranking from company fundamentals: value, quality, safety, growth, liquidity, confidence.

    .venv/bin/python tools/omie_fundamentals.py            # as of the latest EGX session held
    .venv/bin/python tools/omie_fundamentals.py --top 30

Rules: ``trader.fundamental_score``. A research view, not a buy signal (ADR 0054). Inputs, all
point in time: ``fundamentals_annual`` (the latest year whose ``known_at`` date, D7, is on or
before the session), Mubasher statement lines for that same fiscal year (EBIT, EBITDA, debt,
current assets and liabilities, finance cost, gross profit), EGX stock-info for market value
(EGP), sector and dividend yield, and 60 sessions of value traded (Mubasher, then EGX's nightly
end of day). Dollar figures are put in pounds at EGX's rate on the session (D8). No network.
Writes ``egx_data/research/fundamentals/ranking_<session>.parquet`` and ``.md``.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / "egx_data" / "silver"
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src"), str(ROOT / "packages" / "warehouse" / "src")]

from trader.fundamental_score import Company, Scored, score_companies  # noqa: E402
from trader.paper import fx_on  # noqa: E402
from trader.value_quality import known_date  # noqa: E402
from warehouse.currency import egp_per_usd  # noqa: E402

LINES = {"Operating income (EBIT)": "ebit", "EBITDA": "ebitda", "Gross profit": "gross_profit",
         "Finance cost": "finance_cost", "Total current assets": "current_assets",
         "Total current liabilities": "current_liabilities", "Total long-term debt": "lt_debt",
         "Total short-term debt": "st_debt"}
SESSIONS = 60


def _value_traded(t: date) -> dict[str, float]:
    """ISIN -> median EGP value traded over the last 60 sessions up to ``t`` (EGX's figure where held)."""
    mub = (pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "trade_date", "turnover"])
           .rename({"trade_date": "session", "turnover": "value"}))
    eod = pl.read_parquet(S / "eod_prices" / "eod_prices.parquet", columns=["isin", "session", "value"])
    both = (pl.concat([mub.with_columns(pl.lit(1).alias("p")), eod.with_columns(pl.lit(0).alias("p"))])
            .filter(pl.col("session") <= t).sort("p").unique(["isin", "session"], keep="first"))
    sessions = sorted(both["session"].unique().to_list())[-SESSIONS:]
    window = both.filter(pl.col("session").is_in(sessions))
    out = {}
    for (isin,), g in window.group_by("isin"):
        vals = dict(zip(g["session"].to_list(), g["value"].to_list()))
        out[str(isin)] = median(float(vals.get(d) or 0.0) for d in sessions)   # a session it did not trade counts 0
    return out


def history_market(t: date, fx: float) -> dict[str, dict[str, Any]]:
    """Market data for a past date: Mubasher's market cap on the last session within 10 days
    of ``t`` (dollar listings x the EGX rate, D8), the sector EGX gives today, no EGX P/E."""
    from warehouse.currency import quote_currencies

    mub = (pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "trade_date", "market_cap"])
           .filter((pl.col("trade_date") <= t) & (pl.col("trade_date") > t - timedelta(days=10)))
           .drop_nulls().sort("trade_date").group_by("isin").last())
    sectors = dict(pl.read_parquet(S / "stock_info_history" / "stock_info_history.parquet", columns=["isin", "sector", "trade_date"])
                   .sort("trade_date").group_by("isin").last().select("isin", "sector").iter_rows())
    usd = {k for k, v in quote_currencies(ROOT / "egx_data").items() if v == "USD"}
    return {i: {"market_cap": float(c) * (fx if i in usd else 1.0), "sector": sectors.get(i), "pe": None,
                "dividend_yield": None} for i, c in mub.select("isin", "market_cap").iter_rows()}


def companies(t: date, *, history: bool = False) -> list[Company]:
    """Companies with filings known on ``t``. ``history``: market data from Mubasher (any date)
    instead of EGX stock-info (held from 2026-10 only)."""
    rates = egp_per_usd(pl.read_parquet(S / "index_daily" / "index_daily.parquet"))
    fx = fx_on(rates, t)
    if fx is None:
        raise SystemExit(f"no EGX dollar rate within 5 days of {t}")
    if history:
        market = history_market(t, fx)
    else:
        info = (pl.read_parquet(S / "stock_info_history" / "stock_info_history.parquet")
                .filter(pl.col("trade_date") <= t).sort("trade_date").group_by("isin").last())
        market = {r["isin"]: r for r in info.iter_rows(named=True)}
    fund = pl.read_parquet(S / "fundamentals_annual" / "fundamentals_annual.parquet")
    known: dict[str, list[dict[str, Any]]] = {}
    for r in fund.iter_rows(named=True):
        if r["known_at"] is not None and known_date(r["known_at"], str(r["known_at_source"] or ""),
                                                    r["fiscal_year_end"]) <= t:
            known.setdefault(r["isin"], []).append(r)
    stm = (pl.read_parquet(S / "mubasher_statements" / "mubasher_statements.parquet",
                           columns=["isin", "line", "period_to", "value", "currency"])
           .filter(pl.col("line").is_in(list(LINES))))
    lines: dict[tuple[str, date], dict[str, float]] = {}
    for isin, line, end, v, cur in stm.iter_rows():
        if v is not None:
            lines.setdefault((isin, end), {})[LINES[line]] = float(v) * (fx if cur == "USD" else 1.0)
    traded = _value_traded(t)
    out = []
    for isin, rows in known.items():
        if isin not in market:
            continue                                     # not on EGX's list on t
        rows.sort(key=lambda r: r["fiscal_year_end"])
        cur, prev = rows[-1], (rows[-2] if len(rows) > 1 else None)
        k = fx if cur["currency"] == "USD" else 1.0
        kp = fx if prev and prev["currency"] == "USD" else 1.0

        def amt(row: dict[str, Any] | None, name: str, f: float) -> float | None:
            return None if row is None or row.get(name) is None else float(row[name]) * f

        ln = lines.get((isin, cur["fiscal_year_end"]), {})
        debt = (None if "lt_debt" not in ln and "st_debt" not in ln
                else ln.get("lt_debt", 0.0) + ln.get("st_debt", 0.0))
        last5 = rows[-5:]
        m = market[isin]
        out.append(Company(
            isin=isin, ticker=str(cur["ticker"] or m.get("reuters") or isin), sector=str(m.get("sector") or ""),
            months_old=(t - cur["fiscal_year_end"]).days / 30.44,
            market_cap=m.get("market_cap"), median_value_traded=traded.get(isin),
            net_income=amt(cur, "net_income", k), equity=amt(cur, "parent_equity", k) or amt(cur, "total_equity", k),
            revenue=amt(cur, "revenue", k), total_assets=amt(cur, "total_assets", k), cfo=amt(cur, "cfo", k), capex=amt(cur, "capex", k),
            cash=amt(cur, "cash", k), debt=debt, ebit=ln.get("ebit"), ebitda=ln.get("ebitda"),
            gross_profit=ln.get("gross_profit"), finance_cost=ln.get("finance_cost"),
            current_assets=ln.get("current_assets"), current_liabilities=ln.get("current_liabilities"),
            dividend_yield=m.get("dividend_yield"),
            prior_net_income=amt(prev, "net_income", kp), prior_revenue=amt(prev, "revenue", kp),
            prior_shares=amt(prev, "shares_est", 1.0), shares=amt(cur, "shares_est", 1.0),
            profitable_years=sum(1 for r in last5 if (r["net_income"] or 0) > 0), years_held=len(last5),
            known_by_announcement=cur["known_at_source"] != "own_lag", exchange_pe=m.get("pe")))
    return out


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.0f}"


def page(t: date, rows: list[Scored], top: int) -> str:
    ranked = [r for r in rows if r.status == "ranked"]
    excluded = [r for r in rows if r.status == "excluded"]
    out = [f"# Fundamental ranking, {t}", "",
           "A research view from company filings, **not a buy signal** (ADR 0054). Scores are percentiles "
           "within banks, other financials or companies (100 = best); a missing figure scores 0. "
           "Overall = mean of value, quality and safety. Rules: `trader.fundamental_score`.", "",
           f"{len(ranked)} ranked, {len(excluded)} excluded, of {len(rows)} companies with filings known by {t}.", "",
           "| # | stock | sector | overall | value | quality | safety | growth | liquidity | data | why |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in ranked[:top]:
        out.append(f"| {r.rank} | {r.ticker} | {r.sector} | {_pct(r.overall)} | {_pct(r.value)} | {_pct(r.quality)} | "
                   f"{_pct(r.safety)} | {_pct(r.growth)} | {_pct(r.liquidity)} | {_pct(r.confidence)} | "
                   f"{' / '.join(r.reasons)} |")
    reasons: dict[str, int] = {}
    for r in excluded:
        for x in r.reasons:
            key = x.split(" (")[0].split(" ")[0:3]
            reasons[" ".join(key)] = reasons.get(" ".join(key), 0) + 1
    out += ["", "## Excluded, and why", "", "| stock | reasons |", "|---|---|"]
    out += [f"| {r.ticker} | {'; '.join(r.reasons)} |" for r in excluded]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    top = int(argv[argv.index("--top") + 1]) if "--top" in argv else 25
    t = pl.read_parquet(S / "stock_info_history" / "stock_info_history.parquet", columns=["trade_date"])["trade_date"].max()
    assert isinstance(t, date)
    rows = score_companies(companies(t))
    folder = ROOT / "egx_data" / "research" / "fundamentals"
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame([{"isin": r.isin, "ticker": r.ticker, "sector": r.sector, "group": r.group, "status": r.status,
                   "rank": r.rank, "overall": r.overall, "value": r.value, "quality": r.quality, "safety": r.safety,
                   "growth": r.growth, "liquidity": r.liquidity, "confidence": r.confidence,
                   "reasons": " | ".join(r.reasons), **{f"m_{k}": v for k, v in r.metrics.items()}} for r in rows],
                 infer_schema_length=None).write_parquet(folder / f"ranking_{t}.parquet")
    (folder / f"ranking_{t}.md").write_text(page(t, rows, top), encoding="utf-8")
    ranked = [r for r in rows if r.status == "ranked"]
    print(f"{t}: {len(ranked)} ranked, {len(rows) - len(ranked)} excluded -> {folder / f'ranking_{t}.md'}")
    for r in ranked[:top]:
        print(f"{r.rank:3d} {r.ticker:6s} {r.group:9s} overall {_pct(r.overall):>3s}  V {_pct(r.value):>3s} "
              f"Q {_pct(r.quality):>3s} S {_pct(r.safety):>3s}  {' / '.join(r.reasons)[:110]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
