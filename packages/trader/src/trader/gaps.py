"""Performance gaps, move episodes and point-in-time features on one session grid (S23).

Pure numpy: the caller passes a matrix of total-return closes in EGP (stocks x sessions,
carried forward over sessions a stock did not trade, NaN before its first), the matching
``traded`` mask, value traded and the benchmark series on the same grid. Nothing is read.

* **Same dates.** Every return, stock or benchmark, is taken between the same two grid
  sessions. A stock's window counts only if it traded on at least half of its sessions.
* **Equal-weighted market / sector.** Each session's return is the mean over the stocks that
  traded on both that session and the one before, chain-linked; a carried-forward close is
  never a return.
* **Episodes.** ``trader.discovery.find_moves`` on the stock's total return *relative to the
  equal-weighted market*: the largest non-overlapping windows whose relative move clears the
  threshold and twice the stock's own trailing volatility. Each episode is one case, however
  many days it spans.
* **Features at session t** use sessions up to and including t only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from trader.discovery import Aligned, find_moves

__all__ = ["LOOKBACKS", "Episode", "PRICE_FEATURES", "S23_FLAGS", "action_factors", "glitches", "bh_qvalues", "episodes", "ew_index", "independent_runs", "s23_flags",
           "price_features", "window_return"]

Array = npt.NDArray[np.float64]
Mask = npt.NDArray[np.bool_]

#: name -> sessions back (YTD is computed from the calendar by the caller)
LOOKBACKS = {"1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": 250}
MIN_TRADED_SHARE = 0.5
PRICE_FEATURES = ("rs_6m", "rs_1m", "vol_60", "turnover_trend", "off_high")


ACTION_GAP = 0.08            # EGX's previous close this far from ours: a split or bonus, not a dividend


def action_factors(closes: list[float], prev_closes: list[float | None], dividends: list[float]) -> list[float]:
    """Back-adjustment factor per session from EGX's own adjusted previous close.

    On the first session after a split or bonus issue EGX quotes ``prev_close`` already adjusted
    (GTWL 2026-12-06: last close about 120, prev_close 41.42). Where it differs from the last close
    held by more than 8% and a cash dividend that session does not explain it, the ratio is a
    corporate action: every earlier price is multiplied by it. Returns the factor to apply to each
    session's price (1 for the latest sessions).
    """
    n = len(closes)
    step = [1.0] * n
    for i in range(1, n):
        prev, last = prev_closes[i], closes[i - 1]
        if not prev or not last:
            continue
        ratio = prev / last
        own = abs(math.log(closes[i] / prev)) if closes[i] > 0 and prev > 0 else math.inf
        raw = abs(math.log(closes[i] / last)) if closes[i] > 0 else 0.0
        # the session's close must fit EGX's adjusted reference better than our last close: else the
        # reference itself is wrong (seen in Mubasher rows) and nothing is adjusted
        if abs(ratio - 1) > ACTION_GAP and abs((last - dividends[i]) / last - ratio) > 0.01 and own < raw / 2:
            step[i] = ratio
    out = [1.0] * n
    for i in range(n - 2, -1, -1):
        out[i] = out[i + 1] * step[i + 1]
    return out


def glitches(closes: list[float]) -> list[bool]:
    """A one-session print that jumps over 50% and is undone the next session (within 10%):
    UBEE 2025-08-28, 14.06 -> 0.037 -> 14.03. Such sessions are dropped, never adjusted."""
    out = [False] * len(closes)
    for i in range(1, len(closes) - 1):
        a, b, c = closes[i - 1], closes[i], closes[i + 1]
        if a > 0 and b > 0 and c > 0 and abs(math.log(b / a)) > math.log(1.5) and abs(c / a - 1) < 0.10:
            out[i] = True
    return out


def ew_index(closes: Array, traded: Mask) -> Array:
    """Chain-linked equal-weighted index (starts at 1) from stocks that traded on both sessions."""
    n = closes.shape[1]
    out = np.ones(n)
    for t in range(1, n):
        ok = traded[:, t] & traded[:, t - 1] & np.isfinite(closes[:, t]) & np.isfinite(closes[:, t - 1])
        r = closes[ok, t] / closes[ok, t - 1] - 1 if ok.any() else np.array([0.0])
        out[t] = out[t - 1] * (1 + float(np.mean(r)))
    return out


def window_return(series: Array, i0: int, i1: int, traded: Mask | None = None) -> float | None:
    """Simple return from session i0 to i1; None without prices or (for a stock) too few trades."""
    if i0 < 0 or i1 >= len(series) or i1 <= i0:
        return None
    a, b = series[i0], series[i1]
    if not (np.isfinite(a) and np.isfinite(b) and a > 0):
        return None
    if traded is not None and float(traded[i0 + 1: i1 + 1].mean()) < MIN_TRADED_SHARE:
        return None
    return float(b / a - 1)


@dataclass(frozen=True)
class Episode:
    start: int                   # last session before the move
    end: int                     # session that completes it
    horizon: int
    relative: float              # stock total return / market total return - 1, over the episode


def episodes(stock: Array, traded: Mask, market: Array, horizon: int, threshold: float) -> list[Episode]:
    """Non-overlapping moves of the stock against the equal-weighted market (see the module doc)."""
    rel = stock / market
    a = Aligned(rel, traded.astype(float), traded, np.zeros(len(rel), dtype=bool))
    return [Episode(m.start, m.end, horizon, m.ret) for m in find_moves(a, horizon, threshold)]


def price_features(stock: Array, traded: Mask, value: Array, market: Array, t: int) -> dict[str, float | None]:
    """Price and trading features known at the close of session t (sessions <= t only).

    rs_6m / rs_1m: return over 126 / 21 sessions less the equal-weighted market's;
    vol_60: daily volatility of traded sessions (annualised);
    turnover_trend: median value traded over 20 sessions / over 120 (> 1: rising interest);
    off_high: close / highest close of 250 sessions - 1 (0 at a high).
    """
    def rs(k: int) -> float | None:
        s, m = window_return(stock, t - k, t, traded), window_return(market, t - k, t)
        return None if s is None or m is None else s - m

    out: dict[str, float | None] = {"rs_6m": rs(126), "rs_1m": rs(21)}
    lo = max(0, t - 60)
    seg, tr = stock[lo: t + 1], traded[lo: t + 1]
    rets = np.diff(np.log(seg))[tr[1:] & tr[:-1]]
    rets = rets[np.isfinite(rets)]
    out["vol_60"] = float(np.std(rets, ddof=1) * math.sqrt(250)) if len(rets) >= 30 else None
    v20, v120 = value[max(0, t - 19): t + 1], value[max(0, t - 119): t + 1]
    out["turnover_trend"] = (float(np.median(v20) / np.median(v120))
                             if t >= 119 and np.median(v120) > 0 else None)
    hist = stock[max(0, t - 249): t + 1]
    hist = hist[np.isfinite(hist)]
    out["off_high"] = float(stock[t] / hist.max() - 1) if t >= 249 and len(hist) and np.isfinite(stock[t]) else None
    return out


def bh_qvalues(p: list[float]) -> list[float]:
    """Benjamini–Hochberg q-values, in the input order."""
    n = len(p)
    order = sorted(range(n), key=lambda i: p[i])
    q = [0.0] * n
    best = 1.0
    for rank, i in reversed(list(enumerate(order, 1))):
        best = min(best, p[i] * n / rank)
        q[i] = best
    return q


def independent_runs(members: list[tuple[str, object]], dates: list[object]) -> int:
    """Count runs: one stock in a pattern on consecutive formation dates is one case, not several."""
    pos = {d: i for i, d in enumerate(dates)}
    seen = {(s, pos[d]) for s, d in members}
    return sum(1 for s, i in seen if (s, i - 1) not in seen)


#: S23 flags recorded forward from the 2026-Q4 quarter-end (s23_followups_results_2026-12-07.md).
#: Watch-only: a flag is an observation to be scored, never a reason to trade (ADR 0054).
S23_FLAGS = {
    "value low & quality mid": (("value", 0), ("quality", 1)),
    "value mid & rs_1m low": (("value", 1), ("rs_1m", 0)),
    "quality high & rs_1m low": (("quality", 2), ("rs_1m", 0)),
    "quality high & off_high low": (("quality", 2), ("off_high", 0)),
}
TOP_GAINERS = 0.05            # share of stocks by 3-month excess return
BECAME_EXPENSIVE = 0.3        # fall in value percentile over four quarters, ending in the dearest third


def s23_flags(cuts: dict[str, dict[str, int]], rs_3m: dict[str, float | None], value_pct: dict[str, float],
              value_pct_year_ago: dict[str, float]) -> dict[str, list[str]]:
    """ISINs in each registered flag on one quarter-end. ``cuts``: feature -> ISIN -> tercile (0 low)."""
    out = {name: sorted(i for i in cuts.get(pat[0][0], {})
                        if all(cuts.get(f, {}).get(i) == b for f, b in pat))
           for name, pat in S23_FLAGS.items()}
    ranked = sorted((v, i) for i, v in rs_3m.items() if v is not None and math.isfinite(v))
    n = len(ranked)
    out["top 5% three-month gainers"] = sorted(i for r, (_, i) in enumerate(reversed(ranked), 1) if r / n <= TOP_GAINERS)
    out["became expensive within a year"] = sorted(
        i for i, b in cuts.get("value", {}).items()
        if b == 0 and i in value_pct_year_ago and i in value_pct
        and value_pct_year_ago[i] - value_pct[i] >= BECAME_EXPENSIVE)
    return out
