"""Volume-by-price heatmap: where each stock traded, by price, day by day (owner 2026-12-06).

    .venv/bin/python tools/omie_volume_heatmap.py COMI [ETEL ...] [--sessions 250]
        -> egx_data/demo/volume_heatmap_<TICKER>_<last session>.html

The nearest thing to a crypto/US liquidity heatmap that EGX's public data allows: those draw
the live order book, futures liquidations or options positions, which EGX does not publish
(or sells as the EGID depth feed). Here each day's volume is spread evenly (in log price) over
the range it traded in, and fades with a 20-session half-life, so heavily traded zones stay lit.
A picture, not a signal, until a pre-registered test says otherwise. No network.

Prices: Mubasher's history, then EGX's nightly sessions after it, joined only when the two
agree within 1% on their last shared session (they agree on 99% of shared sessions).
"""

from __future__ import annotations

import html
import math
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / "egx_data" / "silver"
HALF_LIFE, BINS, SEAM_TOLERANCE = 20, 64, 0.01


def series(ticker: str) -> tuple[pl.DataFrame, str]:
    """Daily high, low, close, volume for ``ticker``, and a note on how the sources were joined."""
    m = pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet",
                        columns=["isin", "ticker", "trade_date", "high", "low", "close", "volume"])
    hist = m.filter(pl.col("ticker") == ticker).drop_nulls(["close"]).sort("trade_date")
    if hist.is_empty():
        raise SystemExit(f"{ticker}: no price history held")
    isin = hist["isin"][0]
    cols = ["trade_date", "high", "low", "close", "volume"]
    e = (pl.read_parquet(S / "eod_prices" / "eod_prices.parquet",
                         columns=["isin", "session", "high", "low", "close", "volume", "traded"])
         .filter((pl.col("isin") == isin) & pl.col("traded")).rename({"session": "trade_date"}).sort("trade_date"))
    shared = hist.join(e, on="trade_date", suffix="_e")
    end: date = hist["trade_date"][-1]                    # sorted
    if shared.is_empty():
        return hist.select(cols), f"Mubasher to {end}"
    r = shared["close_e"][-1] / shared["close"][-1]
    if abs(r - 1) > SEAM_TOLERANCE:
        return hist.select(cols), f"Mubasher to {end}; EGX's later sessions not joined (differ {r - 1:+.1%})"
    tail = e.filter(pl.col("trade_date") > end).select(cols)
    note = f"Mubasher to {end}, EGX nightly after" if tail.height else f"Mubasher to {end}"
    return pl.concat([hist.select(cols), tail]), note


def profile(highs: Sequence[float | None], lows: Sequence[float | None], volumes: Sequence[float | None],
            edges: Sequence[float], half_life: float = HALF_LIFE) -> list[list[float]]:
    """Per session, the faded volume in each price bin (``edges`` ascending, len = bins + 1).

    A session's volume is shared over its [low, high] in log price, by overlap; a one-price
    session puts it all in its bin. Each session keeps 0.5 ** (1 / half_life) of the last.
    """
    keep = 0.5 ** (1 / half_life)
    logs = [math.log(x) for x in edges]
    nb = len(edges) - 1
    acc, out = [0.0] * nb, []
    for hi, lo, v in zip(highs, lows, volumes, strict=True):
        acc = [a * keep for a in acc]
        if hi and lo and v and v > 0:
            a, b = math.log(min(lo, hi)), math.log(max(lo, hi))
            if b - a < 1e-12:
                k = min(max(next((i for i in range(nb) if logs[i + 1] >= a), nb - 1), 0), nb - 1)
                acc[k] += v
            else:
                for i in range(nb):
                    ov = min(b, logs[i + 1]) - max(a, logs[i])
                    if ov > 0:
                        acc[i] += v * ov / (b - a)
        out.append(acc[:])
    return out


def _heat(x: float) -> str:
    """0 → dark blue, 0.5 → orange, 1 → pale yellow (the usual liquidity-heatmap palette)."""
    stops = [(0.0, (12, 18, 46)), (0.35, (40, 60, 140)), (0.65, (230, 120, 30)), (1.0, (255, 240, 170))]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:], strict=False):
        if x <= p1:
            t = (x - p0) / (p1 - p0)
            return "rgb({},{},{})".format(*(round(a + (b - a) * t) for a, b in zip(c0, c1, strict=True)))
    return "rgb(255,240,170)"


def chart(ticker: str, frame: pl.DataFrame, sessions: int, width: int = 1000, height: int = 420) -> str:
    """The heatmap (faded volume by price) with the close drawn on top, as SVG."""
    warm = frame.tail(sessions + 4 * HALF_LIFE)                       # warm-up so the first column is not empty
    shown = warm.tail(sessions)
    prices = [float(x) for c in ("low", "high", "close") for x in shown[c].to_list() if x]
    lo, hi = min(prices) * 0.98, max(prices) * 1.02
    edges = [lo * (hi / lo) ** (i / BINS) for i in range(BINS + 1)]
    grid = profile(warm["high"].to_list(), warm["low"].to_list(), warm["volume"].to_list(), edges)[-shown.height:]
    left, bottom = 56, 24
    w, h = width - left - 8, height - bottom - 8
    cw, rh = w / len(grid), h / BINS

    def y_of(price: float) -> float:
        return 8 + h * (1 - math.log(price / lo) / math.log(hi / lo))

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(ticker)} volume by price heatmap">',
             f'<rect x="{left}" y="8" width="{w}" height="{h}" fill="rgb(12,18,46)"/>']
    for c, col in enumerate(grid):
        top = max(col) or 1.0
        for b, v in enumerate(col):
            x = v / top
            if x > 0.04:
                parts.append(f'<rect x="{left + c * cw:.2f}" y="{8 + (BINS - 1 - b) * rh:.2f}" width="{cw + 0.4:.2f}" '
                             f'height="{rh + 0.4:.2f}" fill="{_heat(math.sqrt(x))}"/>')
    pts = " ".join(f"{left + (i + 0.5) * cw:.1f},{y_of(c):.1f}" for i, c in enumerate(shown["close"].to_list()) if c)
    parts.append(f'<polyline points="{pts}" fill="none" stroke="#fff" stroke-width="1.6"/>')
    for i in range(6):
        p = lo * (hi / lo) ** (i / 5)
        parts.append(f'<text x="{left - 6}" y="{y_of(p) + 4:.1f}" class="ax" text-anchor="end">{p:,.2f}</text>')
    days: list[date] = shown["trade_date"].to_list()
    last_month = None
    for i, d in enumerate(days):
        if d.month != last_month and d.month in (1, 4, 7, 10):
            parts.append(f'<text x="{left + i * cw:.1f}" y="{height - 6}" class="ax">{d:%b %Y}</text>')
        last_month = d.month
    parts.append("</svg>")
    return "".join(parts)


CSS = """.vh svg{width:100%;height:auto;display:block;border-radius:6px}.vh .ax{font:11px system-ui,sans-serif;fill:var(--mute)}
.vh .key{display:flex;gap:8px;align-items:center;font-size:13px;color:var(--mute);margin:6px 0}
.vh .bar{height:10px;width:160px;border-radius:5px;background:linear-gradient(90deg,rgb(12,18,46),rgb(40,60,140),rgb(230,120,30),rgb(255,240,170))}"""


def section(ticker: str, sessions: int = 250) -> tuple[str, date]:
    frame, note = series(ticker)
    last: date = frame["trade_date"][-1]
    key = (f'<p class="key"><span>little traded</span><span class="bar"></span><span>heavily traded</span>'
           f'<span>· white line = close · last {sessions} sessions to {last} · {html.escape(note)}</span></p>')
    return f'<div class="vh">{key}{chart(ticker, frame, sessions)}</div>', last


def main(argv: list[str]) -> int:
    sessions = int(argv[argv.index("--sessions") + 1]) if "--sessions" in argv else 250
    tickers = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] != "--sessions")]
    for t in tickers or ["COMI"]:
        body, last = section(t.upper(), sessions)
        page = ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,"
                f"initial-scale=1'><title>{html.escape(t.upper())} Volume Heatmap</title><style>"
                ":root{--bg:#fbfaf7;--fg:#1d1d1b;--mute:#6b6a65}@media (prefers-color-scheme:dark){:root:not([data-theme=light])"
                "{--bg:#141413;--fg:#ecebe6;--mute:#a09e97}}body{margin:0;background:var(--bg);color:var(--fg);"
                "font:15px/1.5 system-ui,sans-serif}main{max-width:1040px;margin:0 auto;padding:20px 16px}h1{font-size:24px;margin:0}"
                f".lede{{color:var(--mute)}}{CSS}</style><main><h1>{html.escape(t.upper())} — where it traded, by price</h1>"
                "<p class=lede>Bright bands are prices where many shares changed hands recently; they fade over about a "
                "month. A picture of past trading, not a forecast or a signal.</p>" + body + "</main></html>")
        out = ROOT / "egx_data" / "demo" / f"volume_heatmap_{t.upper()}_{last}.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
