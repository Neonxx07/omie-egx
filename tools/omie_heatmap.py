"""Market heatmap: every EGX stock as a tile, sized by market value, coloured by the session's move.

    .venv/bin/python tools/omie_heatmap.py [YYYY-MM-DD]   # -> egx_data/demo/heatmap_<session>.html

A picture of one session, not a signal (S20, 2026-12-06: price patterns do not pay on EGX).
Reads silver/eod_prices and the securities master; market values are EGX's, in pounds for every
listing (dollar listings included). No network.
"""

from __future__ import annotations

import html
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "egx_data"
CLAMP = 0.05                       # ±5% and beyond get the full colour
Rect = tuple[float, float, float, float]


def tiles(session: date | None = None) -> tuple[date, list[dict[str, Any]]]:
    """Equities that traded in ``session`` (the latest by default) with a previous close and a market value."""
    eod = pl.read_parquet(DATA / "silver" / "eod_prices" / "eod_prices.parquet")
    day = session or eod["session"].max()
    if not isinstance(day, date):
        raise SystemExit("no end-of-day prices held")
    sec = (pl.read_parquet(DATA / "silver" / "securities" / "securities.parquet")
           .filter(pl.col("security_type") == "equity")
           .select("isin", "name_en", "sector_en", "sector_ar").unique("isin"))
    rows = (eod.filter((pl.col("session") == day) & pl.col("traded") & (pl.col("prev_close") > 0)
                       & (pl.col("market_cap") > 0) & pl.col("close").is_not_null())
            .join(sec, on="isin", how="inner")
            .with_columns((pl.col("close") / pl.col("prev_close") - 1).alias("change"))
            .sort("market_cap", descending=True))
    return day, rows.select("ticker", "name_en", "sector_en", "sector_ar", "close", "change",
                            "market_cap", "flags").to_dicts()


def squarify(values: Sequence[float], x: float, y: float, w: float, h: float) -> list[Rect]:
    """Rectangles filling (x, y, w, h), one per value (positive, largest first), area ∝ value."""
    total = sum(values)
    if not values or total <= 0:
        return []
    areas = [v * w * h / total for v in values]
    out: list[Rect] = []
    i = 0
    while i < len(areas):
        short = min(w, h)

        def worst(row: list[float]) -> float:
            s = sum(row)
            return max(max(short * short * a / (s * s), s * s / (short * short * a)) for a in row)

        row, j = [areas[i]], i + 1
        while j < len(areas) and worst(row + [areas[j]]) <= worst(row):
            row.append(areas[j])
            j += 1
        s = sum(row)
        if w >= h:                                   # a column on the left
            cw, cy = s / h, y
            for a in row:
                out.append((x, cy, cw, a / cw))
                cy += a / cw
            x, w = x + cw, w - cw
        else:                                        # a row along the top
            rh, cx = s / w, x
            for a in row:
                out.append((cx, y, a / rh, rh))
                cx += a / rh
            y, h = y + rh, h - rh
        i = j
    return out


def colour(change: float) -> str:
    """Red for a fall, grey for flat, green for a rise; full colour at ±5%."""
    t = max(-1.0, min(1.0, change / CLAMP))
    grey, end = (72, 76, 84), ((48, 160, 104) if t > 0 else (204, 52, 52))
    r, g, b = (round(a + (e - a) * abs(t)) for a, e in zip(grey, end, strict=True))
    return f"rgb({r},{g},{b})"


def svg(items: list[dict[str, Any]], width: float = 1200, height: float = 720) -> str:
    sectors: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        sectors.setdefault(it["sector_en"] or "Other", []).append(it)
    order = sorted(sectors, key=lambda s: -sum(i["market_cap"] for i in sectors[s]))
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="EGX market heatmap">']
    for name, (sx, sy, sw, sh) in zip(order, squarify([sum(i["market_cap"] for i in sectors[s]) for s in order],
                                                     0, 0, width, height), strict=True):
        head = 16 if sh > 40 and sw > 60 else 0
        parts.append(f'<g><rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}" class="sec"/>')
        if head:
            parts.append(f'<text x="{sx + 4:.1f}" y="{sy + 12:.1f}" class="sh">{html.escape(name.upper()[: int(sw / 7)])}</text>')
        stocks = sectors[name]
        for it, (x, y, w, h) in zip(stocks, squarify([i["market_cap"] for i in stocks], sx + 1, sy + head + 1,
                                                       max(sw - 2, 0), max(sh - head - 2, 0)), strict=True):
            flag = " ⚑" if it["flags"] else ""
            tip = (f'{it["ticker"]} {it["name_en"] or ""}: {it["change"]:+.2%}, close {it["close"]:g}, '
                   f'market value EGP {it["market_cap"] / 1e9:,.1f}bn — {it["sector_en"]} / {it["sector_ar"] or ""}'
                   + (" (price check flag)" if flag else ""))
            parts.append(f'<g><title>{html.escape(tip)}</title><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" '
                         f'height="{h:.1f}" fill="{colour(it["change"])}" class="t"/>')
            if w >= 34 and h >= 20:
                fs = min(w / 4.2, h / 2.6, 20)
                cy = y + h / 2 - (fs * 0.35 if h >= 34 else -fs * 0.35)
                parts.append(f'<text x="{x + w / 2:.1f}" y="{cy:.1f}" font-size="{fs:.1f}" class="tk">'
                             f'{html.escape(it["ticker"])}{flag}</text>')
                if h >= 34:
                    parts.append(f'<text x="{x + w / 2:.1f}" y="{cy + fs * 0.95:.1f}" font-size="{fs * 0.72:.1f}" '
                                 f'class="pc">{it["change"]:+.1%}</text>')
            parts.append("</g>")
        parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


CSS = """:root{--bg:#fbfaf7;--fg:#1d1d1b;--mute:#6b6a65;--line:#d8d5cc}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#141413;--fg:#ecebe6;--mute:#a09e97;--line:#2e2d2a}}
.hm svg{width:100%;height:auto;display:block}.hm .sec{fill:var(--line)}.hm .t{stroke:var(--bg);stroke-width:1}
.hm .sh{font:600 10px system-ui,sans-serif;fill:var(--mute);letter-spacing:.04em}
.hm .tk,.hm .pc{fill:#fff;text-anchor:middle;font-family:system-ui,sans-serif;pointer-events:none}.hm .tk{font-weight:600}
.hm .legend{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--mute);margin:8px 0}
.hm .bar{height:10px;width:180px;border-radius:5px;background:linear-gradient(90deg,rgb(204,52,52),rgb(72,76,84),rgb(48,160,104))}"""


def section(day: date, items: list[dict[str, Any]]) -> str:
    up = sum(1 for i in items if i["change"] > 0)
    down = sum(1 for i in items if i["change"] < 0)
    flagged = sum(1 for i in items if i["flags"])
    return (f'<div class="hm"><p class="legend"><span>−5%</span><span class="bar"></span><span>+5%</span>'
            f'<span>· {up} up, {down} down, {len(items) - up - down} flat · size = market value'
            + (f" · ⚑ {flagged} with a price-check flag" if flagged else "") + "</span></p>"
            + svg(items) + "</div>")


def main(argv: list[str]) -> int:
    day, items = tiles(date.fromisoformat(argv[0]) if argv else None)
    body = (f"<h1>EGX market heatmap — {day}</h1><p class=lede>Every stock that traded, sized by market "
            "value, coloured by its move from the previous close. One session's picture, not a signal.</p>"
            + section(day, items))
    page = (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><title>EGX Heatmap</title><style>{CSS}body{{margin:0;background:var(--bg);"
            "color:var(--fg);font:15px/1.5 system-ui,sans-serif}main{max-width:1240px;margin:0 auto;padding:20px 16px}"
            f"h1{{font-size:24px;margin:0}}.lede{{color:var(--mute)}}</style><main>{body}</main></html>")
    out = DATA / "demo" / f"heatmap_{day}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"{out} ({len(items)} stocks)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
