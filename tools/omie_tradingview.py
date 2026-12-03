"""EGX bars from TradingView, egxpy-style (ADR 0056).

    .venv/bin/python tools/omie_tradingview.py COMI ETEL --interval Daily --bars 500
    .venv/bin/python tools/omie_tradingview.py COMI --interval "5 Minute" --bars 1000

Writes one parquet per symbol under ``egx_data/raw/tradingview/YYYY-MM-DD/`` and prints
the last bars. Bounded: 30 s per symbol at most, 1 s between symbols, low priority.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date
from pathlib import Path

from egxdata.tradingview import INTERVALS, PACE_SECONDS, TradingViewError, bars

ROOT = Path(__file__).resolve().parent.parent / "egx_data"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EGX bars from TradingView.")
    parser.add_argument("symbols", nargs="+")
    parser.add_argument("--interval", choices=list(INTERVALS), default="Daily")
    parser.add_argument("--bars", type=int, default=500)
    args = parser.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass

    folder = ROOT / "raw" / "tradingview" / date.today().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    for position, symbol in enumerate(dict.fromkeys(s.upper() for s in args.symbols)):
        if position:
            time.sleep(PACE_SECONDS)
        try:
            table = bars(symbol, args.interval, args.bars)
        except TradingViewError as error:
            failed.append(symbol)
            print(f"{symbol}: {error}")
            continue
        tag = args.interval.replace(" ", "").lower()
        path = folder / f"{symbol}_{tag}.parquet"
        table.write_parquet(path)
        last = table.tail(1).row(0, named=True)
        print(f"{symbol}: {table.height} bars, last {last['time']} close {last['close']} -> {path.name}")
    if failed:
        print(f"No bars for: {', '.join(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
