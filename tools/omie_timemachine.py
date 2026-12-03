"""Time machine for an EGX plan: how often does the target come before the stop?

    .venv/bin/python tools/omie_timemachine.py COMI --stop 8% --target 15% --sessions 60
    .venv/bin/python tools/omie_timemachine.py COMI --stop 90 --target 120        # prices, not %

Two answers, both from the stock's own daily prices (Mubasher joined to EGX's own closes,
split-adjusted, as the cards use them; no network):
1. History: every past session of the last 3 years, buying at that close with the same
   stop and target in percent: target first, stop first, or neither by the end.
2. 10,000 replays: the next N sessions rebuilt from 5-session blocks of the last 250
   sessions (seed 19).
A day that touches both the stop and the target counts as the stop (daily bars cannot say
which came first). Costs are the stock's own round trip. A record, not a forecast; nothing
is traded.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src")]

sys.path.insert(0, str(ROOT / "tools"))

from omie_b2vq import _quarantine  # noqa: E402
from trader.case_count import COST_SESSIONS, round_trip_cost  # noqa: E402
from trader.eod_join import join_daily  # noqa: E402

HISTORY, RECENT, BLOCK, REPLAYS, SEED = 750, 250, 5, 10_000, 19


def first_hit(high: np.ndarray, low: np.ndarray, stop: float, target: float) -> np.ndarray:
    """Paths are rows of relative highs/lows (1.0 = entry). -1 stop first, 1 target first, 0 neither."""
    hit_stop, hit_target = low <= stop, high >= target
    n = high.shape[1]
    s = np.where(hit_stop.any(1), hit_stop.argmax(1), n)
    t = np.where(hit_target.any(1), hit_target.argmax(1), n)
    return np.where((s == n) & (t == n), 0, np.where(s <= t, -1, 1))


def history(close: np.ndarray, high: np.ndarray, low: np.ndarray, n: int, stop: float,
            target: float) -> tuple[np.ndarray, np.ndarray]:
    starts = np.arange(max(0, len(close) - n - HISTORY), len(close) - n)
    idx = starts[:, None] + np.arange(1, n + 1)
    base = close[starts][:, None]
    return first_hit(high[idx] / base, low[idx] / base, stop, target), close[idx[:, -1]] / close[starts] - 1


def replays(close: np.ndarray, high: np.ndarray, low: np.ndarray, n: int, stop: float,
            target: float) -> tuple[np.ndarray, np.ndarray]:
    c, h, lo = close[-RECENT - 1:], high[-RECENT:], low[-RECENT:]
    ret, up, down = c[1:] / c[:-1], h / c[1:], lo / c[1:]
    rng = np.random.default_rng(SEED)
    blocks = -(-n // BLOCK)
    starts = rng.integers(0, len(ret) - BLOCK + 1, size=(REPLAYS, blocks))
    idx = (starts[:, :, None] + np.arange(BLOCK)).reshape(REPLAYS, -1)[:, :n]
    path = np.cumprod(ret[idx], axis=1)
    return first_hit(path * up[idx], path * down[idx], stop, target), path[:, -1] - 1


def summary(name: str, outcome: np.ndarray, end: np.ndarray, cost: float) -> str:
    share = {k: float((outcome == v).mean()) for k, v in (("target", 1), ("stop", -1), ("neither", 0))}
    q = np.percentile(end, [25, 50, 75])
    return (f"{name}: target first {share['target']:.0%} · stop first {share['stop']:.0%} · "
            f"neither {share['neither']:.0%}   (n = {len(outcome):,})\n"
            f"   at the end (before costs): middle half {q[0]:+.1%} to {q[2]:+.1%}, median {q[1]:+.1%};"
            f" after the {cost:.2%} round trip, median {q[1] - cost:+.1%}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Time machine: odds of target before stop. No network.")
    p.add_argument("ticker")
    p.add_argument("--stop", required=True, help="8%% (below the last close) or a price")
    p.add_argument("--target", required=True, help="15%% (from the last close) or a price")
    p.add_argument("--sessions", type=int, default=20)
    a = p.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    silver = ROOT / "egx_data" / "silver"
    joined = join_daily(pl.read_parquet(silver / "mubasher_daily" / "mubasher_daily.parquet"),
                        pl.read_parquet(silver / "eod_prices" / "eod_prices.parquet"), _quarantine(ROOT / "egx_data"))
    daily = joined.daily.filter(pl.col("ticker") == a.ticker.upper()).drop_nulls("close").sort("trade_date")
    if daily.height < RECENT + a.sessions + 1:
        print(f"{a.ticker.upper()}: only {daily.height} sessions held; need {RECENT + a.sessions + 1}.")
        return 1
    close = daily["close"].to_numpy().astype(float)
    high = daily["high"].fill_null(daily["close"]).to_numpy().astype(float)
    low = daily["low"].fill_null(daily["close"]).to_numpy().astype(float)
    now = close[-1]
    stop, target = (1 + sign * abs(float(x[:-1])) / 100 if x.endswith("%") else float(x) / now
                    for x, sign in ((a.stop, -1), (a.target, 1)))
    if not stop < 1 < target:
        print(f"Stop {stop * now:.2f} must be below the close {now:.2f} and the target {target * now:.2f} above it.")
        return 1
    cost = round_trip_cost(high[-COST_SESSIONS:].tolist(), low[-COST_SESSIONS:].tolist())
    print(f"{a.ticker.upper()} — last close {now:.2f} on {daily['trade_date'][-1]}. Plan: buy at the close, "
          f"stop {stop * now:.2f} ({stop - 1:+.1%}), target {target * now:.2f} ({target - 1:+.1%}), "
          f"{a.sessions} sessions.")
    print(summary(f"History (every session, last {HISTORY // 250} years)",
                  *history(close, high, low, a.sessions, stop, target), cost))
    print(summary(f"{REPLAYS:,} replays (last {RECENT} sessions)",
                  *replays(close, high, low, a.sessions, stop, target), cost))
    print("A day touching both counts as the stop. Survivors' prices only; past odds are not a forecast.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
