"""D2: one-day price spikes that reverse — find them, check each against other sources, judge.

Audit A3 (2026-11-16): a close that moves >= 10% from the session before and is back
within 3% of it the next session is suspect (166 in the Mubasher history). Some are real
trades in thin stocks, some are bad prints. This module never edits a price: it produces a
verdict per suspect, and a correction only with its source, kept in its own table.

Verdict rules (fixed 2026-11-22 before any evidence was fetched):

1. EGX's own close for the day (``stock_info_history`` or market-watch) exists:
   within 0.5% of Mubasher's -> ``confirmed`` (grade A); otherwise ``corrected`` to EGX's
   close (grade A).
2. Otherwise TradingView's bars for the day and the session before exist. TradingView may
   be adjusted by a constant factor, so only ratios are compared:
   its day/before ratio within 1% of Mubasher's -> ``confirmed`` (grade B);
   its day within 3% of its session before (no spike) -> ``corrected`` to Mubasher's
   previous close x TradingView's ratio (grade B).
3. Anything else -> ``unresolved``. Nothing is guessed.

**v2 (2026-11-22, after the first run, recorded not hidden).** Rule 1 compared EGX's close
with Mubasher's by *level*. Mubasher back-adjusts for splits and EGX does not, so a real
move in a stock that split later looked like a bad print (DTPP 2026-10-14: EGX 230.35 =
4 x Mubasher 57.59 after DTPP's 4-for-1). From v2, EGX is compared by the day's *ratio* to
the session before, exactly like TradingView (same thresholds), and is used only when EGX
holds both sessions. The v1 output is kept beside v2's.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

__all__ = ["BACK", "MOVE", "Verdict", "judge", "reversals"]

MOVE = 0.10          # the day's move from the session before
BACK = 0.03          # the next session back within this of the session before
SAME_EGX = 0.005     # EGX close "equals" Mubasher's
SAME_RATIO = 0.01    # TradingView's day/before ratio "equals" Mubasher's
NO_SPIKE = 0.03      # TradingView's day within this of its session before


def reversals(daily: pl.DataFrame, *, move: float = MOVE, back: float = BACK) -> pl.DataFrame:
    """Suspect days in a daily table with ``isin, trade_date, close`` (and optionally
    ``ticker, volume``): the day, the closes around it, its volume against its own
    20-session median before it."""
    cols = [c for c in ("isin", "ticker", "trade_date", "close", "volume") if c in daily.columns]
    d = daily.select(cols).sort("isin", "trade_date")
    if "volume" not in d.columns:
        d = d.with_columns(pl.lit(None, pl.Float64).alias("volume"))
    d = d.with_columns(
        pl.col("trade_date").shift(1).over("isin").alias("before_date"),
        pl.col("close").shift(1).over("isin").alias("before"),
        pl.col("close").shift(-1).over("isin").alias("after"),
        pl.col("volume").shift(1).rolling_median(window_size=20, min_samples=5).over("isin").alias("median_volume"))
    return d.filter(((pl.col("close") / pl.col("before") - 1).abs() >= move)
                    & ((pl.col("after") / pl.col("before") - 1).abs() <= back))


@dataclass(frozen=True)
class Verdict:
    verdict: str                  # confirmed | corrected | unresolved
    grade: str | None             # A (EGX) | B (TradingView) | None
    corrected_close: float | None
    source: str | None
    note: str


def _by_ratio(before: float, close: float, other_before: float, other_close: float,
              grade: str, source: str, name: str) -> Verdict | None:
    """The same move (confirmed), no move (corrected), or None: neither."""
    ours, theirs = close / before, other_close / other_before
    if abs(theirs / ours - 1.0) <= SAME_RATIO:
        return Verdict("confirmed", grade, None, source, f"{name} shows the same move ({theirs - 1:+.1%})")
    if abs(theirs - 1.0) <= NO_SPIKE:
        return Verdict("corrected", grade, round(before * theirs, 6), source,
                       f"{name} shows {theirs - 1:+.1%}, not {ours - 1:+.1%}")
    return None


def judge(before: float, close: float, egx_before: float | None = None, egx_close: float | None = None,
          tv_before: float | None = None, tv_close: float | None = None) -> Verdict:
    """One suspect day under the rules above (v2: every source compared by ratio)."""
    if before <= 0:
        return Verdict("unresolved", None, None, None, "no usable close before the day")
    notes = []
    if egx_before and egx_close and egx_before > 0 and egx_close > 0:
        found = _by_ratio(before, close, egx_before, egx_close, "A", "egx", "EGX")
        if found:
            return found
        notes.append(f"EGX {egx_close / egx_before - 1:+.1%}")
    if tv_before and tv_close and tv_before > 0 and tv_close > 0:
        found = _by_ratio(before, close, tv_before, tv_close, "B", "tradingview", "TradingView")
        if found:
            return found
        notes.append(f"TradingView {tv_close / tv_before - 1:+.1%}")
    if notes:
        return Verdict("unresolved", None, None, None,
                       f"{', '.join(notes)} vs Mubasher {close / before - 1:+.1%}: neither the same nor flat")
    return Verdict("unresolved", None, None, None, "no second source for the day")
