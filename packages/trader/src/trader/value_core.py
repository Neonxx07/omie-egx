"""The v2 ranking as a pure function on a panel, shared by the live screen and the Batch 2 backtest.

``value_v2.filed_value_screen`` reads the warehouse itself; a backtest has to hand the rule the
data as it stood on each date instead. This module takes the panel and two point-in-time
callables and reads nothing, so the live screen and the backtest can run one implementation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from statistics import median
from typing import Any

import polars as pl

from trader.filed_earnings import STALE_DAYS, FiledEarnings
from trader.value import ValueRow, _pct_rank
from trader.value_v2 import (
    MIN_SECTOR_PEERS,
    MIN_SESSION_ROWS,
    MIN_TRADED_SHARE,
    MIN_VALUE_TRADED,
    STALE_TRADE_DAYS,
    STEEP_FALL,
    SUSPICIOUSLY_CHEAP,
    WINDOW,
)

__all__ = ["REQUIRED_COLUMNS", "filed_value_from_panel"]

REQUIRED_COLUMNS: tuple[str, ...] = (
    "isin", "reuters", "sector", "trade_date", "close", "value_traded",
    "market_cap", "pe", "dividend_yield",
)


def filed_value_from_panel(
    hist: pl.DataFrame,
    *,
    earnings_at: Callable[[date], Mapping[str, FiledEarnings]],
    results_at: Callable[[date], Mapping[str, Sequence[str]]],
    quarantined_since: Mapping[str, date] | None = None,
) -> list[ValueRow]:
    """Every eligible security ranked by filed earnings yield, cheapest first, flags attached (RULES_V2)."""
    missing = [c for c in REQUIRED_COLUMNS if c not in hist.columns]
    if missing:
        raise ValueError(f"the panel is missing the required columns: {', '.join(missing)}")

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

    earnings = earnings_at(t)
    results = results_at(t)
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
        flags: list[str] = []
        if pe < SUSPICIOUSLY_CHEAP:
            flags.append(f"P/E {pe:.1f} on filed earnings is suspiciously low: check for a one-off gain")
        if (t - r["trade_date"]).days >= STALE_TRADE_DAYS:
            flags.append(f"last traded {r['trade_date']}: the price may be stale")
        if r["c0"] and r["close"] / r["c0"] - 1 <= STEEP_FALL:
            flags.append(f"price {r['close'] / r['c0'] - 1:+.0%} since {start}: find out why")
        q = (quarantined_since or {}).get(isin)
        if q is not None and q >= start:
            flags.append(f"corporate action or unexplained jump on {q}")
        flags += list(results.get(isin, []))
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
