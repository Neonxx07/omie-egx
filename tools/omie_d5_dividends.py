"""D5: dividends from EGX's notices, checked, and a total-return series beside the price series.

    .venv/bin/python tools/omie_d5_dividends.py

No network. Reads every EGX disclosure on this laptop (``raw/bff/egx/news-search-history`` and
the year archive ``raw/bff/egx/listing-archive``, which holds section 4 "Corporate Actions" back
to 2010 as it downloads), parses the dividend notices (``warehouse.dividends``) and writes:

* ``silver/dividends/dividends_<date>.parquet``: one row per cash dividend: amount as EGX printed
  it, the ex-session it lands on (EGX's ex-date, or the first session after the dividend date,
  flagged ``ex_inferred``), currency conversion to the quote currency (D8), the amount on
  Mubasher's split-adjusted scale, its yield on the previous close, and ``use`` (False when the
  yield is over 30% or no price exists: listed for a person to check, never used);
* ``silver/total_returns/total_return_daily.parquet``: isin, trade_date, close, dividend,
  price_index, tr_index (``warehouse.dividends.total_return``). Price return stays the default
  everywhere; nothing reads the total return until a registered rule says so.

Two checks are printed: amounts against EGX's stock pages (``last_cash_dividend``), and the split
scaling against EGX's raw closes (``daily_prices``, 54 stocks).
"""

from __future__ import annotations

import glob
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "warehouse" / "src")]

from warehouse.currency import egp_per_usd, quote_currencies, rate_on  # noqa: E402
from warehouse.dividends import adjusted_amount, parse_notice, total_return  # noqa: E402

DATA = ROOT / "egx_data"
S = DATA / "silver"
MAX_YIELD, SAME_EVENT_DAYS = 0.30, 5


def notices() -> list[dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for pattern in ("news-search-history/*/*.json", "listing-archive/*/*.json"):
        for f in glob.glob(str(DATA / "raw" / "bff" / "egx" / pattern)):
            rows.update({r["code"]: r for r in json.loads(Path(f).read_text()).get("data") or []})
    return list(rows.values())


def splits(stock_dividends: pl.DataFrame) -> dict[str, list[tuple[date, float]]]:
    """Checked split/bonus events per ISIN; a parsed stock dividend only where no event is within 5 days."""
    ca = S / "corporate_actions"
    frames = [pl.read_parquet(ca / f).filter((pl.col("kind") == "split_or_bonus") & pl.col("apply"))
              .select("isin", "ex_date", "factor") for f in ("corporate_actions.parquet", "eodhd_actions.parquet")]
    doc = DATA / "reference" / "documented_corporate_actions.csv"
    if doc.exists():
        frames.append(pl.read_csv(doc, try_parse_dates=True, infer_schema_length=None)
                      .filter((pl.col("kind") == "split_or_bonus") & pl.col("factor").is_not_null())
                      .select("isin", pl.col("ex_date").cast(pl.Date), pl.col("factor").cast(pl.Float64)))
    frames.append(stock_dividends.filter(pl.col("ex_date").is_not_null())
                  .select("isin", "ex_date", (1.0 + pl.col("amount")).alias("factor")))
    out: dict[str, list[tuple[date, float]]] = {}
    for isin, day, factor in pl.concat(frames).sort("isin", "ex_date").iter_rows():
        events = out.setdefault(isin, [])
        if not any(abs((day - d).days) <= SAME_EVENT_DAYS for d, _ in events):
            events.append((day, float(factor)))
    return out


def main() -> int:
    parsed = [r for r in (parse_notice(n) for n in notices()) if r]
    if not parsed:
        print("no dividend notices on this laptop yet")
        return 0
    allrows = pl.DataFrame(parsed, infer_schema_length=None)
    # A corrected notice repeats the event: keep the latest notice per (isin, kind, dividend date, coupon).
    allrows = (allrows.sort("notice_day", "notice_code")
               .unique(["isin", "kind", "dividend_date", "coupon"], keep="last", maintain_order=True))
    cash = allrows.filter(pl.col("kind") == "cash")
    split_map = splits(allrows.filter(pl.col("kind") == "stock"))

    closes = pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "trade_date", "close"]) \
        .drop_nulls().sort("isin", "trade_date")
    sessions = {isin: g["trade_date"].to_list() for (isin,), g in closes.group_by("isin")}
    close_of = {(i, d): c for i, d, c in closes.iter_rows()}
    quote = quote_currencies(DATA)
    rates = egp_per_usd(pl.read_parquet(S / "index_daily" / "index_daily.parquet"))

    out = []
    for r in cash.iter_rows(named=True):
        days = sessions.get(r["isin"], [])
        anchor, inferred = (r["ex_date"], False) if r["ex_date"] else (
            (r["dividend_date"] + timedelta(days=1), True) if r["dividend_date"] else (None, True))
        ex_session = next((d for d in days if anchor and d >= anchor), None)
        prev = next((d for d in reversed(days) if ex_session and d < ex_session), None)
        q = quote.get(r["isin"], "EGP")
        amount, converted = r["amount"], r["currency"] != q
        if converted and ex_session:
            rate = rate_on(rates, ex_session)
            amount = None if rate is None else (amount * rate if q == "EGP" else amount / rate)
        adj = None if amount is None or ex_session is None else \
            adjusted_amount(amount, ex_session, split_map.get(r["isin"], []))
        yld = adj / close_of[(r["isin"], prev)] if adj is not None and prev else None
        out.append({**r, "quote_currency": q, "converted": converted, "ex_inferred": inferred,
                    "ex_session": ex_session, "amount_quote": amount, "amount_adj": adj, "yield": yld,
                    "use": yld is not None and 0 < yld <= MAX_YIELD})
    div = pl.DataFrame(out, infer_schema_length=None)

    tr = total_return(closes, div.filter(pl.col("use")).select("isin", "ex_session", "amount_adj"))
    tag = date.today().isoformat()
    (S / "dividends").mkdir(parents=True, exist_ok=True)
    (S / "total_returns").mkdir(parents=True, exist_ok=True)
    div.write_parquet(S / "dividends" / f"dividends_{tag}.parquet")
    tr.write_parquet(S / "total_returns" / "total_return_daily.parquet")

    first, last = min(div['notice_day'].to_list()), max(div['notice_day'].to_list())
    span = f"{first} → {last}"
    print(f"{len(parsed)} dividend notices parsed ({span}); {cash.height} cash dividends on "
          f"{cash['isin'].n_unique()} stocks, {allrows.height - cash.height} stock dividends")
    print(f"used in total return: {div['use'].sum()}; not used: "
          f"{div.filter(~pl.col('use')).height} (no price {div['yield'].is_null().sum()}, "
          f"yield over {MAX_YIELD:.0%} {div.filter(pl.col('yield') > MAX_YIELD).height}); "
          f"ex-date inferred {div['ex_inferred'].sum()}, currency converted {div['converted'].sum()}")

    # Check 1: EGX's stock page shows each stock's latest cash dividend and pay date.
    page = (pl.read_parquet(S / "stock_info_history" / "stock_info_history.parquet",
                            columns=["isin", "last_cash_dividend", "last_dividend_pay_date"])
            .filter(pl.col("last_cash_dividend") > 0).unique(["isin", "last_dividend_pay_date"]))
    joined = page.join(div.select("isin", "payment_date", pl.col("amount_quote").alias("amount")), on="isin") \
        .filter((pl.col("payment_date") - pl.col("last_dividend_pay_date")).dt.total_days().abs() <= 10)
    same = joined.filter(((pl.col("amount") / pl.col("last_cash_dividend")) - 1).abs() <= 0.01)
    print(f"check 1, against EGX stock pages: {joined.height} dividends on both, amount equal (1%) on {same.height}")

    # Check 2: on stocks with EGX raw closes, Mubasher close / raw close at the ex-session is the split scale.
    raw = pl.read_parquet(S / "daily_prices" / "daily_prices.parquet", columns=["isin", "trade_date", "close"])
    scale = (div.filter(pl.col("use") & ~pl.col("converted"))
             .join(raw.rename({"close": "raw"}), left_on=["isin", "ex_session"], right_on=["isin", "trade_date"])
             .join(closes, left_on=["isin", "ex_session"], right_on=["isin", "trade_date"])
             .with_columns(((pl.col("amount_adj") / pl.col("amount")) / (pl.col("close") / pl.col("raw")) - 1)
                           .abs().alias("gap")))
    print(f"check 2, split scale against EGX raw closes: {scale.height} dividends, "
          f"within 2% on {scale.filter(pl.col('gap') <= 0.02).height}")
    print(f"written silver/dividends/dividends_{tag}.parquet and silver/total_returns/total_return_daily.parquet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
