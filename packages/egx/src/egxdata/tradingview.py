"""EGX bars from TradingView: egxpy's functions, rebuilt bounded and on polars (ADR 0056).

egxpy (github.com/omar-Abouyoussef/egxpy, MIT; the original repository is gone, forks
remain) is a thin layer over ``tvDatafeed``. This module keeps egxpy's function names
and arguments so its examples work, and fixes what made it unsafe to run unattended:

* egxpy waited with ``timeout=-1`` and retried 20 times. Here one request has a hard
  deadline (the socket is closed when it passes) and there is no retry storm.
* egxpy swallowed every error with a bare ``except`` and stopped at the first bad
  ticker. Here a ticker that fails is left out and named; the rest are still fetched.
* egxpy imported Streamlit and Plotly to download prices. Nothing here does.

Data is TradingView's: split-adjusted, not dividend-adjusted, no login (public bars).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from typing import Any

import numpy as np
import polars as pl

__all__ = [
    "DEADLINE_SECONDS",
    "INTERVALS",
    "MAX_BARS",
    "PACE_SECONDS",
    "TradingViewError",
    "bars",
    "closes",
    "get_EGX_intraday_data",
    "get_EGXdata",
    "get_OHLCV_data",
]

#: egxpy's interval names -> tvDatafeed ``Interval`` member names.
INTERVALS = {
    "Daily": "in_daily", "Weekly": "in_weekly", "Monthly": "in_monthly",
    "1 Minute": "in_1_minute", "5 Minute": "in_5_minute", "15 Minute": "in_15_minute",
    "30 Minute": "in_30_minute", "1 Hour": "in_1_hour",
}
MAX_BARS = 5000                 # TradingView's own limit per request
DEADLINE_SECONDS = 30.0         # one symbol, whole download
PACE_SECONDS = 1.0              # between symbols
BAR_COLUMNS = ("symbol", "time", "open", "high", "low", "close", "volume")

#: (symbol, exchange, interval name, n_bars) -> pandas frame or None. Injected in tests.
Download = Callable[[str, str, str, int], Any]


class TradingViewError(RuntimeError):
    """TradingView returned no bars for a symbol, or the deadline passed."""


def _download(symbol: str, exchange: str, interval: str, n_bars: int) -> Any:
    from tvDatafeed import Interval, TvDatafeed

    client = TvDatafeed()
    out: dict[str, Any] = {}

    def work() -> None:
        try:
            out["frame"] = client.get_hist(symbol=symbol, exchange=exchange,
                                           interval=getattr(Interval, INTERVALS[interval]),
                                           n_bars=n_bars)
        except Exception as error:  # noqa: BLE001 - reported below
            out["error"] = error

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(DEADLINE_SECONDS)
    timed_out = worker.is_alive()
    socket = getattr(client, "ws", None)
    if socket is not None:
        try:
            socket.close()       # ends a stuck receive, and never leaves a socket open
        except Exception:  # noqa: BLE001 - already closed
            pass
    if timed_out:
        worker.join(5.0)
        raise TradingViewError(f"{exchange}:{symbol}: no answer within {DEADLINE_SECONDS:.0f} s")
    if "error" in out:
        raise TradingViewError(f"{exchange}:{symbol}: {out['error']}")
    return out.get("frame")


def bars(symbol: str, interval: str = "Daily", n_bars: int = 500, *, exchange: str = "EGX",
         download: Download | None = None) -> pl.DataFrame:
    """OHLCV bars for one symbol, oldest first: symbol, time, open, high, low, close, volume."""
    if interval not in INTERVALS:
        raise ValueError(f"interval must be one of {sorted(INTERVALS)}, not {interval!r}")
    n_bars = max(1, min(int(n_bars), MAX_BARS))
    frame = (download or _download)(symbol, exchange, interval, n_bars)
    if frame is None or len(frame) == 0:
        raise TradingViewError(f"{exchange}:{symbol}: no bars")
    table = pl.from_pandas(frame.reset_index())
    table = table.rename({table.columns[0]: "time"})
    return (table.with_columns(pl.lit(symbol).alias("symbol"))
            .select(BAR_COLUMNS).sort("time"))


def closes(stock_list: Iterable[str], interval: str, start: date, end: date, *,
           n_bars: int | None = None, download: Download | None = None,
           sleep: Callable[[float], None] = time.sleep) -> tuple[pl.DataFrame, list[str]]:
    """Wide close prices (``time`` + one column per stock) and the stocks that failed."""
    if n_bars is None:
        n_bars = int(np.busday_count(start, end, weekmask="Sun Mon Tue Wed Thu")) + 10
    frames: list[pl.DataFrame] = []
    failed: list[str] = []
    for position, stock in enumerate(dict.fromkeys(stock_list)):
        if position:
            sleep(PACE_SECONDS)
        try:
            one = bars(stock, interval, n_bars, download=download)
        except TradingViewError:
            failed.append(stock)
            continue
        frames.append(one.select("time", pl.col("close").alias(stock)))
    if not frames:
        return pl.DataFrame({"time": []}, schema={"time": pl.Datetime}), failed
    wide = frames[0]
    for other in frames[1:]:
        wide = wide.join(other, on="time", how="full", coalesce=True)
    daily = interval in ("Daily", "Weekly", "Monthly")
    if daily:
        wide = wide.with_columns(pl.col("time").dt.date().alias("time"))
        wide = wide.filter((pl.col("time") >= start) & (pl.col("time") <= end))
    else:
        wide = wide.filter((pl.col("time").dt.date() >= start) & (pl.col("time").dt.date() <= end))
    return wide.sort("time"), failed


# ---------------------------------------------------------------- egxpy's names


def get_OHLCV_data(symbol: str, exchange: str = "EGX", interval: str = "Daily",
                   n_bars: int = 500) -> pl.DataFrame:
    """egxpy: OHLCV bars for one ticker."""
    return bars(symbol, interval, n_bars, exchange=exchange)


def get_EGXdata(stock_list: Sequence[str], interval: str, start: date, end: date) -> pl.DataFrame:
    """egxpy: daily, weekly or monthly closes for several EGX stocks."""
    return closes(stock_list, interval, start, end)[0]


def get_EGX_intraday_data(stock_list: Sequence[str], interval: str, start: date,
                          end: date) -> pl.DataFrame:
    """egxpy: intraday closes (exchange time) for several EGX stocks, up to 5000 bars."""
    return closes(stock_list, interval, start, end, n_bars=MAX_BARS)[0]
