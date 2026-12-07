"""Volume-by-price support zones on daily candles (S21).

Each session's volume is spread over its [low, high] in log price, on a fixed grid of 2%-wide
price bins, and fades with a 20-session half-life (as the volume heatmap draws it). The zone
on day t is the bin, wholly below day t-1's low, holding the most faded volume up to t-1.
An event is day t touching it: low(t) at or under the zone's top, close(t) at or over its
bottom. Pure functions; no network.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date

__all__ = ["BIN", "HALF_LIFE", "MIN_TURNOVER", "SPACING", "WARM_UP", "support_touches"]

BIN = 1.02                # bin k holds prices in [BIN**k, BIN**(k+1))
HALF_LIFE = 20            # sessions
MIN_TURNOVER = 100_000.0  # EGP traded on day t
SPACING = 10              # sessions after an event before the same stock can give another
WARM_UP = 4 * HALF_LIFE   # sessions of profile before a zone counts


def support_touches(dates: Sequence[date], highs: Sequence[float | None], lows: Sequence[float | None],
                    closes: Sequence[float | None], volumes: Sequence[float | None],
                    turnover: Sequence[float | None], bad: Sequence[bool],
                    min_turnover: float = MIN_TURNOVER, spacing: int = SPACING,
                    warm_up: int = WARM_UP) -> list[tuple[date, float]]:
    """(day t, the zone's bottom price) for each touch of the heaviest zone below, in date order."""
    step = math.log(BIN)
    grow = 0.5 ** (-1 / HALF_LIFE)
    acc: dict[int, float] = {}
    out: list[tuple[date, float]] = []
    last = -10**9
    for t in range(len(dates)):
        hi, lo, c = highs[t], lows[t], closes[t]
        prev_lo = lows[t - 1] if t else None
        if (t >= warm_up and acc and hi and lo and c and prev_lo and not bad[t] and not bad[t - 1]
                and (turnover[t] or 0.0) >= min_turnover and t - last > spacing):
            below = [k for k in acc if k + 1 <= math.log(prev_lo) / step]
            if below:
                k = max(below, key=acc.__getitem__)
                if lo <= BIN ** (k + 1) and c >= BIN ** k:
                    out.append((dates[t], BIN ** k))
                    last = t
        # Volume is added growing by grow**t instead of fading every bin each day: same ranking, less work.
        # shortcut: grow**t overflows past ~20,000 sessions; fine for decades of daily data.
        v = volumes[t]
        if hi and lo and v and v > 0 and not bad[t]:
            a, b = math.log(min(lo, hi)) / step, math.log(max(lo, hi)) / step
            w = v * grow ** t
            if b - a < 1e-9:
                acc[math.floor(a)] = acc.get(math.floor(a), 0.0) + w
            else:
                for k in range(math.floor(a), math.floor(b) + 1):
                    ov = min(b, k + 1) - max(a, k)
                    if ov > 0:
                        acc[k] = acc.get(k, 0.0) + w * ov / (b - a)
    return out
