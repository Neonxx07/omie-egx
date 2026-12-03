"""D8: the quote currency of each EGX security, and a daily EGP-per-USD rate from EGX itself.

Found 2026-11-18: about ten EGX listings are quoted in US dollars (MOIL, EGSA, EGBE, ...).
For them EGX's market-watch and Mubasher give the **price and Mubasher's market cap in USD**
while **traded value / turnover is in EGP** and EGX's own market cap is in EGP. Their
statements are in USD for some (MOIL, EGSA, CFGH, NAHO, VLMR) and in EGP for others (EGBE,
FAITA, TRTO). Anything that divides EGP profit by a USD market cap, or compares a USD
return with an EGP benchmark, is wrong for them. This module names them and gives the rate
to put them in pounds.

The rate: EGX publishes EGX30 in EGP (CASE30) and in USD (CASE30USD), both started at 1000
on 1998-01-01, so EGP per USD on a session = ``BASE_EGP_PER_USD`` x CASE30 / CASE30USD.
``BASE_EGP_PER_USD`` = 3.4015 is EGX's own conversion: the median over 30 sessions of
market cap / (price x listed shares) for the USD listings in ``stock_info_history``, divided
by the index ratio (checked 2026-11-21: the derived month-end rate is within 2% of the IMF
end-of-month rate in 94% of 342 months, median difference 0.4%).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

import polars as pl

__all__ = ["BASE_EGP_PER_USD", "egp_per_usd", "quote_currencies", "rate_on", "to_egp_return"]

BASE_EGP_PER_USD = 3.4015


def quote_currencies(root: Path) -> dict[str, str]:
    """ISIN -> ``"USD"`` or ``"EGP"``: the securities master, then EGX's stock-info pages
    (``US$``) for securities the master does not hold. Unknown ISINs are absent (callers
    treat absent as EGP and should say so)."""
    out: dict[str, str] = {}
    info = root / "silver" / "stock_info_history" / "stock_info_history.parquet"
    if info.exists():
        frame = (pl.read_parquet(info, columns=["isin", "currency", "trade_date"])
                 .sort("trade_date").group_by("isin").last())
        for isin, cur in frame.select("isin", "currency").iter_rows():
            if cur:
                out[str(isin)] = "USD" if "US" in str(cur).upper() else "EGP"
    master = root / "silver" / "securities" / "securities.parquet"
    if master.exists():
        for isin, cur in pl.read_parquet(master, columns=["isin", "currency"]).iter_rows():
            if cur:
                out[str(isin)] = "USD" if str(cur).upper().startswith("USD") else "EGP"
    return out


def egp_per_usd(index_daily: pl.DataFrame) -> dict[date, float]:
    """Session -> EGP per USD, from EGX's CASE30 and CASE30USD closes (sessions with both)."""
    pair = (index_daily.filter(pl.col("index_name").is_in(["CASE30", "CASE30USD"]))
            .pivot(on="index_name", index="trade_date", values="close").drop_nulls())
    if "CASE30" not in pair.columns or "CASE30USD" not in pair.columns:
        return {}
    pair = pair.filter(pl.col("CASE30USD") > 0)
    return {d: BASE_EGP_PER_USD * float(egp) / float(usd)
            for d, egp, usd in pair.select("trade_date", "CASE30", "CASE30USD").iter_rows()}


def rate_on(rates: Mapping[date, float], day: date) -> float | None:
    """The rate of ``day`` or, if EGX published none that day, of the latest session before."""
    if day in rates:
        return rates[day]
    earlier = [d for d in rates if d <= day]
    return rates[max(earlier)] if earlier else None


def to_egp_return(usd_return: float, rate_start: float, rate_end: float) -> float:
    """A return on a USD price, as an EGP holder lives it."""
    return (1.0 + usd_return) * (rate_end / rate_start) - 1.0
