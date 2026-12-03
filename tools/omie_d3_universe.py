"""D3: why each Mubasher ticker has no daily history, from the evidence on this laptop.

    .venv/bin/python tools/omie_d3_universe.py

The list is ``egx_data/reference/mubasher_tickers.txt`` (Mubasher's 264); a ticker "has
history" when ``silver/mubasher_daily`` holds it. For each one without, the newest raw
chartData capture says what Mubasher answered, and EGX's own data says what the security
is: traded in market-watch since 2026-10-07, its last trade on EGX's stock-info pages, its
ISIN (P in the ISIN's class letter: preferred), a rights line (``_r``). Categories:

* ``provider_gap``: trades on EGX now, Mubasher answered an error or was not captured;
* ``new_or_recent``: Mubasher has no history and EGX's last trade is 2025 or later;
* ``delisted_or_dormant``: no history and EGX's last trade is before 2025 (a D4 lead);
* ``rights_or_preferred``: not an ordinary share;
* ``unknown``: no EGX evidence either.

Writes ``egx_data/silver/universe_d3/d3_tickers_<date>.parquet``. No network.
"""

from __future__ import annotations

import gzip
import json
import sys
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
RECENT = date(2025, 1, 1)


def mubasher_answer(ticker: str) -> str:
    files = sorted((ROOT / "raw" / "mubasher_api" / ticker).glob("chartData_*.json.gz"),
                   key=lambda f: f.stat().st_mtime)
    if not files:
        return "no chart capture"
    try:
        body = json.loads(gzip.decompress(files[-1].read_bytes()))
    except (OSError, ValueError):
        return "unreadable capture"
    data = body.get("data") if isinstance(body, dict) else body
    if isinstance(data, list):
        return "history" if data else "empty history"
    message = body.get("message") if isinstance(body, dict) else None
    return f"error: {message}" if message else "error"


def main() -> int:
    tickers = [line.strip() for line in (ROOT / "reference" / "mubasher_tickers.txt").read_text().splitlines()
               if line.strip() and not line.startswith("#")]
    held = set(pl.read_parquet(ROOT / "silver" / "mubasher_daily" / "mubasher_daily.parquet",
                               columns=["ticker"])["ticker"].unique().to_list())
    eod = (pl.read_parquet(ROOT / "silver" / "eod_prices" / "eod_prices.parquet", columns=["ticker", "session"])
           .group_by("ticker").agg(pl.col("session").max().alias("last_market_watch"), pl.len().alias("mw_sessions")))
    info = (pl.read_parquet(ROOT / "silver" / "stock_info_history" / "stock_info_history.parquet",
                            columns=["reuters", "isin", "trade_date"])
            .with_columns(pl.col("reuters").str.split(".").list.first().str.to_uppercase().alias("ticker"))
            .sort("trade_date").group_by("ticker")
            .agg(pl.col("trade_date").max().alias("egx_last_trade"), pl.col("isin").last()))
    mw = {r["ticker"]: r for r in eod.iter_rows(named=True)}
    si = {r["ticker"]: r for r in info.iter_rows(named=True)}
    rows = []
    for ticker in tickers:
        if ticker in held:
            continue
        base = ticker.rstrip(".").upper()
        m, s = mw.get(base, {}), si.get(base, {})
        answer = mubasher_answer(ticker)
        isin, last = s.get("isin"), s.get("egx_last_trade")
        trading = m.get("last_market_watch") is not None
        if "_R" in base or (isin and len(isin) == 12 and isin[8] == "P"):
            category = "rights_or_preferred"
        elif trading and (answer.startswith("error") or answer == "no chart capture"):
            category = "provider_gap"
        elif last is None and not trading:
            category = "unknown"
        elif trading or (last is not None and last >= RECENT):
            category = "new_or_recent"
        else:
            category = "delisted_or_dormant"
        rows.append({"ticker": ticker, "isin": isin, "mubasher_answer": answer,
                     "market_watch_sessions": m.get("mw_sessions"), "last_market_watch": m.get("last_market_watch"),
                     "egx_last_trade": last, "category": category})
    out = pl.DataFrame(rows, infer_schema_length=None).sort("category", "ticker")
    folder = ROOT / "silver" / "universe_d3"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"d3_tickers_{date.today().isoformat()}.parquet"
    out.write_parquet(path)
    print(f"{len(tickers)} Mubasher tickers, {len(tickers) - out.height} with daily history, {out.height} without")
    for (category,), group in sorted(out.group_by("category")):
        print(f"  {category}: {group.height} - {', '.join(group['ticker'].to_list())}")
    print(f"written {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
