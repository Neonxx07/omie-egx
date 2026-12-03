"""Value screen v2: EGX stocks ranked on the earnings they FILED, not on EGX's P/E.

Why a v2 (``docs/research/paper_portfolio_v2_rules.md``): v1 ranks on EGX's
P/E, which does not say which year it uses and mixes years across
companies. LCSW ranked first in November on P/E 3.1 (FY2024 profit); on
its filed twelve months it is 9.0. Jensen-Kelly-Pedersen's ``ni_me``, the
Egypt factor with t = 4.6, is defined on the latest *filed* twelve months.

v2 changes one thing on purpose, the earnings behind the ranking, and
repairs what had to change with it:

* rank = filed trailing-twelve-month net profit (``trader.filed_earnings``,
  point in time on the data date) / EGX's market capitalisation;
* a company without fresh filed twelve months, or with a loss, is not ranked;
* v1's trap flags, each with a fixed window where v1's drifted (v1's price
  fall ran from the first snapshot ever held);
* liquidity as Batch 2's pre-registered universe (2026-10-30).

Everything else (ten slots, equal weight, monthly, entry the session after
the decision, costs, dividends, share changes) is v1's ``trader.paper``.

**The rules (``RULES_V2``) are frozen by their SHA-256.** A change is a v3,
never an edit. No ESTHMR input; nothing here places an order.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from statistics import median
from typing import Any

from trader.filed_earnings import STALE_DAYS, filed_earnings
from trader.paper import RULES as RULES_V1
from trader.value import ValueRow, _pct_rank, _results_flags

__all__ = ["LEDGER_FILE_V2", "RULES_V2", "RULES_V2_SHA256", "filed_value_screen"]

WINDOW = 60                      # market sessions for liquidity, price fall and corporate actions
MIN_VALUE_TRADED = 1_000_000.0   # EGP, median daily value traded over the window
MIN_TRADED_SHARE = 0.80          # of the window's sessions
STALE_TRADE_DAYS = 10            # last trade this many days before the data date or more: flagged
SUSPICIOUSLY_CHEAP = 3.0         # P/E on filed earnings below this: flagged
STEEP_FALL = -0.25               # close vs the window's first close
MIN_SESSION_ROWS = 50            # a trade date with fewer stock-info rows is a straggler, not a session
MIN_SECTOR_PEERS = 4

RULES_V2: dict[str, Any] = {
    **{k: RULES_V1[k] for k in ("slots", "weighting", "entry", "untraded_selection", "untraded_sale",
                                "min_adjustment", "costs", "dividend_tax", "share_change_applied_if",
                                "initial_capital_egp", "benchmarks")},
    "name": "value top 10 on filed earnings, monthly, equal weight",
    "version": 2,
    "data_date": "T = the latest market session held (a trade date with >= 50 stock-info rows); only results "
                 "forms announced on or before T are seen",
    "universe": "EGX stock-info securities at T with a market cap, last traded within 30 days of T; over the last "
                "60 market sessions held up to T (all held if fewer): median daily value traded >= EGP 1m and "
                "traded on >= 80% of those sessions",
    "earnings": "trader.filed_earnings at T: filed trailing-twelve-month net profit, group basis first, never a "
                "group judged on its own-company accounts, fiscal year as the company files it, US-dollar forms at "
                "the CBE rate on T; not ranked if it cannot be built, is <= 0, or its latest period ended more "
                "than 400 days before T",
    "rank": "filed earnings yield = filed TTM net profit / EGX market cap at T, highest first",
    "exclude": "any of: filed P/E below 3; the latest results period (announced within 200 days before T, group "
               "figure first) is a loss or below its own comparative; the latest fiscal year's profit is above 3x "
               "the median of the up to four profitable years before it, or follows losses in 2 or more of the 4 "
               "years before it; last trade 10 or more days before T; close 25% or more below the close at the "
               "start of the 60-session window; a corporate-action quarantine dated within that window",
    "fewer_than_10": "the empty slots stay in cash until the next formation",
    "formation": "the first run in each calendar month, from T; the first formation is the first run in the "
                 "calendar month after the owner's written approval of this rule set's SHA-256",
    "reported_also": "returns in US dollars at the CBE rate; the same sessions as v1 (paired comparison)",
}
RULES_V2_SHA256 = hashlib.sha256(json.dumps(RULES_V2, sort_keys=True).encode()).hexdigest()
LEDGER_FILE_V2 = Path("paper") / "value_filed_top10_v2.jsonl"


def filed_value_screen(root: Path, *, as_of: date | None = None,
                       quarantined_since: dict[str, date] | None = None) -> list[ValueRow]:
    """Every eligible security ranked by filed earnings yield, cheapest first, flags attached (RULES_V2)."""
    import polars as pl

    path = root / "silver" / "stock_info_history" / "stock_info_history.parquet"
    if not path.exists():
        return []
    hist = pl.read_parquet(path)
    if as_of is not None:
        hist = hist.filter(pl.col("trade_date") <= as_of)
    counts = hist.group_by("trade_date").len()
    sessions = sorted(counts.filter(pl.col("len") >= MIN_SESSION_ROWS)["trade_date"].to_list())
    if not sessions:
        return []
    t: date = sessions[-1]
    window = sessions[-WINDOW:]
    start = window[0]
    in_window = hist.filter(pl.col("trade_date").is_in(window))
    stats = in_window.group_by("isin").agg(
        pl.col("value_traded").median().alias("mvt"), pl.col("trade_date").n_unique().alias("traded"))
    first = in_window.sort("trade_date").group_by("isin").first().select("isin", pl.col("close").alias("c0"))
    latest = (hist.sort(["isin", "trade_date"]).group_by("isin").last()
              .join(stats, on="isin", how="left").join(first, on="isin", how="left"))

    earnings = filed_earnings(root, as_of=t)
    results = _results_flags(root, as_of=t)
    rows: list[dict[str, Any]] = []
    for r in latest.iter_rows(named=True):
        isin = str(r["isin"])
        if not r["market_cap"] or (t - r["trade_date"]).days > 30:
            continue
        if (r["mvt"] or 0) < MIN_VALUE_TRADED or (r["traded"] or 0) < MIN_TRADED_SHARE * len(window):
            continue
        e = earnings.get(isin)
        if e is None or e.ttm_egp is None or e.ttm_egp <= 0 or e.ytd_end is None \
                or (t - e.ytd_end).days > STALE_DAYS:
            continue
        rows.append({**r, "ey": e.ttm_egp / float(r["market_cap"]), "e": e})

    by_sector: dict[str, list[float]] = {}
    for r in rows:
        by_sector.setdefault(str(r["sector"] or "unknown"), []).append(r["ey"])
    everyone = [r["ey"] for r in rows]
    out = []
    for r in rows:
        isin, ey, e = str(r["isin"]), float(r["ey"]), r["e"]
        pe = 1 / ey
        sector = str(r["sector"] or "unknown")
        peers = by_sector[sector]
        flags = []
        if pe < SUSPICIOUSLY_CHEAP:
            flags.append(f"P/E {pe:.1f} on filed earnings is suspiciously low: check for a one-off gain")
        if (t - r["trade_date"]).days >= STALE_TRADE_DAYS:
            flags.append(f"last traded {r['trade_date']}: the price may be stale")
        if r["c0"] and r["close"] / r["c0"] - 1 <= STEEP_FALL:
            flags.append(f"price {r['close'] / r['c0'] - 1:+.0%} since {start}: find out why")
        q = (quarantined_since or {}).get(isin)
        if q is not None and q >= start:
            flags.append(f"corporate action or unexplained jump on {q}")
        flags += results.get(isin, [])
        out.append(ValueRow(
            isin=isin, ticker=str(r["reuters"] or isin).replace(".CA", ""), sector=sector, trade_date=r["trade_date"],
            close=float(r["close"]), pe=pe, earnings_yield=ey,
            dividend_yield=float(r["dividend_yield"]) if r["dividend_yield"] else None,
            market_cap=float(r["market_cap"]), median_value_traded=float(r["mvt"]),
            sector_median_pe=median(1 / x for x in peers) if len(peers) >= MIN_SECTOR_PEERS else None,
            sector_percentile=_pct_rank(peers, ey) if len(peers) >= MIN_SECTOR_PEERS else None,
            market_percentile=_pct_rank(everyone, ey), flags=tuple(flags),
            notes=(f"EGX P/E {r['pe']}" if r["pe"] else "EGX shows no P/E",
                   f"filed TTM EGP {e.ttm_egp / 1e6:,.1f}m ({e.basis}; {e.scope} basis)")))
    return sorted(out, key=lambda x: -x.earnings_yield)


