"""Fair value gaps (FVG) on daily candles (S20).

A bullish FVG completes on day t when its low is above the high of day t-2: the middle
candle moved so fast that no trade happened in between. Pure functions; no network.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

__all__ = ["MIN_GAP", "MIN_TURNOVER", "SPACING", "bullish_fvgs"]

MIN_GAP = 0.01            # the gap is at least 1% of the middle candle's close
MIN_TURNOVER = 100_000.0  # EGP traded on day t, so a ghost trade cannot make a gap
SPACING = 10              # sessions after an event before the same stock can give another


def bullish_fvgs(dates: Sequence[date], highs: Sequence[float | None], lows: Sequence[float | None],
                 closes: Sequence[float | None], turnover: Sequence[float | None], bad: Sequence[bool],
                 min_gap: float = MIN_GAP, min_turnover: float = MIN_TURNOVER,
                 spacing: int = SPACING) -> list[tuple[date, float]]:
    """(day t, gap as a share of the middle close) for each bullish FVG, in date order."""
    out: list[tuple[date, float]] = []
    last = -10**9
    for t in range(2, len(dates)):
        h0, lo2, mid = highs[t - 2], lows[t], closes[t - 1]
        if h0 is None or lo2 is None or not mid or any(bad[t - 2:t + 1]) or (turnover[t] or 0.0) < min_turnover:
            continue
        gap = (lo2 - h0) / mid
        if gap >= min_gap and t - last > spacing:
            out.append((dates[t], gap))
            last = t
    return out
