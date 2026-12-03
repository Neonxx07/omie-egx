"""D5: dividends from EGX's own notices, and a total-return series kept beside the price series.

EGX's "Corporate Actions" disclosures print one notice per dividend::

    ISIN Code: EGS691T1C010 ... Type of Dividend : Cash ... Dividend per Share: US $ 0.0305
    Payment Date : 26/07/2026 Dividend Date : 20/07/2026 Ex-Dividend Date : 21/07/2026

and, for bonus shares, ``Dividend: 0.8 Share for each Underlying Share``. ``parse_notice`` reads
one notice; it never guesses a missing field. Mubasher's closes are split-adjusted but not
dividend-adjusted (checked 2026-11-24 against EGX's raw closes at 88 dividend dates: no step),
so a dividend paid before a later split is divided by that split's factor (``adjusted_amount``)
and the total return is built from Mubasher's close plus the adjusted dividend on its ex-date.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

import polars as pl

__all__ = ["adjusted_amount", "parse_notice", "total_return"]

_TAG = re.compile(r"<[^>]+>|&nbsp;")
_ISIN = re.compile(r"ISIN Code\s*:\s*(EG[A-Z0-9]{10})")
_TICKER = re.compile(r"(?:Reuters Code|Stock Symbol \(ticker\))\s*:\s*([A-Z0-9_]+)(?:\.CA)?")
_CASH = re.compile(r"Dividend per Share\s*:\s*(US\s*\$|USD|EGP|L\.?E\.?)\s*([0-9]*\.?[0-9]+)", re.I)
_STOCK = re.compile(r"Dividend\s*:\s*([0-9]*\.?[0-9]+)\s*Shares?\s+for\s+each", re.I)
_COUPON = re.compile(r"Coupon No\.?\s*:\s*(\d+)")


def _day(label: str, text: str) -> date | None:
    m = re.search(label + r"\s*:\s*(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def parse_notice(item: Mapping[str, Any]) -> dict[str, Any] | None:
    """One EGX disclosure -> one dividend row, or None when it is not a share dividend notice."""
    heading = str(item.get("heading") or "")
    if not re.search(r"Declares\s+(a\s+)?(Cash|Stock)\s+Dividends?", heading, re.I):
        return None
    text = _TAG.sub(" ", str(item.get("content") or ""))
    isin = _ISIN.search(text)
    if not isin or not isin.group(1).startswith("EGS"):       # share ISINs only; bond coupons are elsewhere
        return None
    cash, stock = _CASH.search(text), _STOCK.search(text)
    if cash:
        kind, currency, amount = "cash", ("USD" if "US" in cash.group(1).upper() else "EGP"), float(cash.group(2))
    elif stock:
        kind, currency, amount = "stock", None, float(stock.group(1))
    else:
        return None
    ticker, coupon = _TICKER.search(text), _COUPON.search(text)
    return {
        "isin": isin.group(1), "ticker": ticker.group(1) if ticker else None, "kind": kind,
        "amount": amount, "currency": currency, "coupon": int(coupon.group(1)) if coupon else None,
        "dividend_date": _day(r"Dividend(?: \(Due\))? Date", text), "ex_date": _day("Ex-Dividend Date", text),
        "payment_date": _day("Payment Date", text) or _day("Distribution Date", text),
        "notice_code": int(item.get("code") or 0), "notice_day": date.fromisoformat(str(item["dateStamp"])[:10]),
    }


def adjusted_amount(amount: float, ex_date: date, splits: Iterable[tuple[date, float]]) -> float:
    """The amount on Mubasher's split-adjusted scale: divided by every split factor after ``ex_date``.

    ``splits`` are (ex_date, new shares per old share) of one ISIN, e.g. 1.15 for 15% bonus shares.
    """
    out = amount
    for day, factor in splits:
        if day > ex_date and factor > 0:
            out /= factor
    return out


def total_return(closes: pl.DataFrame, dividends: pl.DataFrame) -> pl.DataFrame:
    """Per ISIN and session: price index and total-return index, both 1.0 on the first session.

    ``closes``: isin, trade_date, close (split-adjusted). ``dividends``: isin, ex_session,
    amount_adj (cash, same currency and scale as the close). A dividend counts on its ex-session:
    r = (close + dividend) / previous close. Several dividends on one session are summed.
    """
    div = dividends.group_by("isin", "ex_session").agg(pl.col("amount_adj").sum().alias("dividend"))
    return (closes.sort("isin", "trade_date")
            .join(div, left_on=["isin", "trade_date"], right_on=["isin", "ex_session"], how="left")
            .with_columns(pl.col("dividend").fill_null(0.0))
            .with_columns(pl.col("close").shift(1).over("isin").alias("prev"))
            .with_columns(
                (pl.col("close") / pl.col("prev")).fill_null(1.0).cum_prod().over("isin").alias("price_index"),
                ((pl.col("close") + pl.col("dividend")) / pl.col("prev")).fill_null(1.0)
                .cum_prod().over("isin").alias("tr_index"))
            .select("isin", "trade_date", "close", "dividend", "price_index", "tr_index"))
