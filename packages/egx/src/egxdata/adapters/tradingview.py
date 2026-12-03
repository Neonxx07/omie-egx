"""TradingView daily EGX history through the unofficial ``tvDatafeed`` package.

Owner decision 2026-11-14 allows this as an exception to ADR 0046: TradingView
is the free source behind EGXPy, needs no login, and serves daily bars back
further than EGX's own endpoint. The safeguards are part of the decision and
must not be weakened:

* bars are stored apart under ``external/tv_bars/`` and are never mixed into
  OMIE's warehouse until the trial in ``tools/tv_trial.py`` passes;
* one request at a time, at least ``PACE_SECONDS`` apart;
* three consecutive failures stop the run -- a refusal is a stop, never a
  retry loop.

``tvDatafeed`` (a dependency since ADR 0056) is imported only inside
:func:`tv_loader`, so importing this module costs nothing. Every test injects a fake loader and
makes no request.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

TV_SOURCE = "TradingView via tvDatafeed (unofficial, no login; owner decision 2026-11-14)"
PACE_SECONDS = 3.0
MAX_BARS = 5000
MAX_CONSECUTIVE_FAILURES = 3
TV_DIR = Path("external") / "tv_bars"

#: day, open, high, low, close, volume
Bar = tuple[date, float, float, float, float, float]
BarLoader = Callable[[str], list[Bar]]

_SCHEMA: dict[str, Any] = {
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
    "source": pl.Utf8,
}


def tv_loader() -> BarLoader:
    """Lazy-imports tvDatafeed; returns ticker -> daily bars from exchange "EGX".

    Interval is daily and ``n_bars`` is ``MAX_BARS``. A ``None`` or empty frame
    is no data, not an error. The frame's index is a datetime, so its date is
    taken directly rather than through a UTC normalisation that could move an
    EET session across midnight.
    """
    from tvDatafeed import Interval, TvDatafeed

    client = TvDatafeed()

    def load(ticker: str) -> list[Bar]:
        frame = client.get_hist(
            symbol=ticker, exchange="EGX", interval=Interval.in_daily, n_bars=MAX_BARS
        )
        if frame is None or len(frame) == 0:
            return []
        bars: list[Bar] = []
        for index, row in frame.iterrows():
            day = (
                index.date()
                if isinstance(index, datetime)
                else date.fromisoformat(str(index)[:10])
            )
            bars.append(
                (
                    day,
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    float(row["volume"]),
                )
            )
        return bars

    return load


def collect_bars(
    root: Path,
    securities: Sequence[tuple[str, str]],
    *,
    load: BarLoader,
    sleep: Callable[[float], None] = time.sleep,
    pace: float = PACE_SECONDS,
) -> dict[str, Any]:
    """Fetches one parquet per ``(isin, ticker)``, paced and stopping on refusals.

    Returns ``{"fetched": [...], "empty": [...], "failed": {...}, "stopped": bool}``.
    An empty answer is a success for the failure count: the security exists but
    TradingView has no bars for it, which is a result rather than a refusal.
    """
    fetched: list[str] = []
    empty: list[str] = []
    failed: dict[str, str] = {}
    stopped = False
    consecutive = 0

    for position, (isin, ticker) in enumerate(securities):
        if position:
            sleep(pace)
        try:
            bars = load(ticker)
        except Exception as exc:  # noqa: BLE001 - one bad ticker must not end the run
            failed[isin] = type(exc).__name__
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                stopped = True
                break
            continue

        consecutive = 0
        if not bars:
            empty.append(isin)
            continue
        _write_bars(root, isin, bars)
        fetched.append(isin)

    return {"fetched": fetched, "empty": empty, "failed": failed, "stopped": stopped}


def _write_bars(root: Path, isin: str, bars: list[Bar]) -> None:
    """Writes one security's bars atomically, deduplicated to one row per day."""
    latest: dict[date, Bar] = {}
    for bar in bars:
        # Keep the last row for a day: a later answer for the same session is
        # the more recent state of that session.
        latest[bar[0]] = bar
    ordered = [latest[day] for day in sorted(latest)]

    frame = pl.DataFrame(
        {
            "isin": [isin] * len(ordered),
            "trade_date": [bar[0] for bar in ordered],
            "open": [float(bar[1]) for bar in ordered],
            "high": [float(bar[2]) for bar in ordered],
            "low": [float(bar[3]) for bar in ordered],
            "close": [float(bar[4]) for bar in ordered],
            "volume": [float(bar[5]) for bar in ordered],
            "source": [TV_SOURCE] * len(ordered),
        },
        schema=_SCHEMA,
    )

    target = root / TV_DIR / f"{isin}.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    frame.write_parquet(temporary)
    temporary.replace(target)
