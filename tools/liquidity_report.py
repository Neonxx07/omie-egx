"""Daily liquidity measures for the securities with checked corporate actions.

    .venv/bin/python tools/liquidity_report.py

Window: the last 250 CASE30 sessions in the warehouse. Prices are split- and
bonus-adjusted (gold_adjusted_prices) so an unadjusted action cannot pose as
bid-ask bounce. Traded value is close × volume — the long price history does
not publish value — and every Amihud figure says so.
"""

from __future__ import annotations

import json
import math

import polars as pl

from microstructure.liquidity import amihud, roll_spread, zero_trading_share

WINDOW = 250


def main() -> None:
    adj = pl.read_parquet("egx_data/gold/adjusted_prices/adjusted_prices.parquet").filter(pl.col("actions_checked"))
    names = dict(pl.read_parquet("egx_data/silver/securities/securities.parquet").select(["isin", "ticker"]).iter_rows())
    idx = pl.read_parquet("egx_data/silver/index_daily/index_daily.parquet").filter(pl.col("index_name") == "CASE30")
    sessions = sorted(idx["trade_date"].to_list())[-WINDOW:]
    start, end = sessions[0], sessions[-1]
    rows = []
    for isin in sorted(adj["isin"].unique().to_list()):
        s = adj.filter((pl.col("isin") == isin) & (pl.col("trade_date") >= start) & (pl.col("trade_date") <= end)).sort("trade_date")
        closes, vols, days = s["close"].to_list(), s["volume"].to_list(), s["trade_date"].to_list()
        rets = [math.log(b / a) for a, b in zip(closes, closes[1:])]
        values = [c * v for c, v in zip(closes[1:], vols[1:])]
        a = amihud(rets, values, value_basis="close × volume (approximation)")
        rows.append({"ticker": names.get(isin, isin), "isin": isin, "traded_sessions": len(days),
                     "zero_trading_share": round(zero_trading_share(days, sessions) or 0, 3),
                     "roll_spread_pct": None if (r := roll_spread(closes)) is None else round(r * 100, 3),
                     "amihud_per_EGP_m": None if a.value is None else round(a.value, 5),
                     "median_daily_value_EGP_m": round(sorted(values)[len(values) // 2] / 1e6, 2) if values else None})
    print(json.dumps({"window": f"{start}..{end}", "sessions": len(sessions),
                      "value_basis": "close × volume (approximation)", "securities": rows}, indent=1, default=str))


if __name__ == "__main__":
    main()
