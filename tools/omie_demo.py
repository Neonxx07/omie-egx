"""One shareable demo page from tonight's outputs, with nothing personal in it. No network.

    .venv/bin/python tools/omie_demo.py        # -> egx_data/demo/omie_<date>.html

Takes the latest Eye brief, cards and scoreboard, drops every holdings / portfolio line, adds a
time-machine example (COMI), and renders one self-contained HTML file. Nothing is sent anywhere.
"""

from __future__ import annotations

import contextlib
import html
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "egx_data"
sys.path.insert(0, str(ROOT / "tools"))

#: A brief line containing any of these is about the owner's own money and never shown.
PRIVATE = re.compile(r"\b(your|you|holdings?|wallet|paid|owner|ATD)\b", re.I)
KEEP_BRIEF = ("Bottom line", "Market regime (EGX 30)", "Market today", "Stock signals (scanner, luck-adjusted)")
KEEP_SCORE = ("1. Money", "2. Predictions (journal, ADR 0049)")


def sections(md: str, keep: tuple[str, ...]) -> str:
    out, on = [], False
    for line in md.splitlines():
        if line.startswith("## "):
            on = line[3:].strip() in keep
        if on and not PRIVATE.search(line):
            out.append(line)
    return "\n".join(out)


def inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", s)


def to_html(md: str) -> str:
    """Headings, bullets, tables and paragraphs: all the briefs use."""
    out: list[str] = []
    in_list, table = False, list[str]()

    def flush() -> None:
        nonlocal in_list, table
        if in_list:
            out.append("</ul>")
            in_list = False
        if table:
            rows = [r for r in table if not re.fullmatch(r"\|[\s|:-]+\|", r)]
            cells = [[inline(c.strip()) for c in r.strip("|").split("|")] for r in rows]
            out.append("<div class=t><table><tr>" + "".join(f"<th>{c}</th>" for c in cells[0]) + "</tr>"
                       + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in cells[1:])
                       + "</table></div>")
            table = []

    for line in md.splitlines():
        s = line.rstrip()
        if s.startswith("|"):
            if in_list:
                out.append("</ul>")
                in_list = False
            table.append(s)
            continue
        if table:
            flush()
        if m := re.match(r"(#{1,3}) (.*)", s):
            flush()
            n = len(m.group(1)) + 1
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>")
        elif m := re.match(r"(\s*)[-*] (.*)", s):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li{' class=sub' if m.group(1) else ''}>{inline(m.group(2))}</li>")
        elif s:
            flush()
            out.append(f"<p>{inline(s)}</p>")
    flush()
    return "\n".join(out)


def time_machine() -> str:
    import omie_timemachine

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        omie_timemachine.main(["COMI", "--stop", "8%", "--target", "15%", "--sessions", "60"])
    return "\n".join(x for x in buf.getvalue().splitlines() if not x.startswith("Quarantine"))


CSS = """:root{--bg:#fbfaf7;--fg:#1d1d1b;--mute:#6b6a65;--line:#e3e0d8;--card:#fff;--accent:#0b6e4f}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--fg:#ecebe6;--mute:#a09e97;--line:#2e2d2a;--card:#1c1c1a;--accent:#4fc08d}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}
h3{font-size:16px;margin:20px 0 6px}.lede{color:var(--mute);margin:0 0 20px}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:4px 18px 14px;margin:16px 0}
li{margin:3px 0}li.sub{margin-left:20px;color:var(--mute);list-style:circle}
.t{overflow-x:auto}table{border-collapse:collapse;font-size:13px;margin:8px 0}
th,td{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left;white-space:nowrap}
pre{white-space:pre-wrap;font-size:13px;background:var(--bg);padding:10px;border-radius:6px}
code{font-size:13px}.foot{color:var(--mute);font-size:13px;margin-top:32px}"""


def main() -> int:
    brief = sorted((DATA / "eye").glob("brief_*.md"))[-1]
    cards = sorted(p for p in (DATA / "cards").glob("2*.md"))[-1]
    day = brief.stem.removeprefix("brief_")
    card_lines = [x for x in cards.read_text().splitlines() if x.startswith(("Market rule", "Types that passed"))]
    import omie_heatmap as heatmap

    hm_day, hm_items = heatmap.tiles()
    body = "\n".join([
        "<h1>OMIE — Egyptian Exchange research engine</h1>",
        f"<p class=lede>Tonight's run, session {html.escape(day)}. Built automatically after the close from EGX "
        "data. A research record, not advice; nothing here is a forecast or an order.</p>",
        "<section><h2>What it does</h2><ul>"
        "<li>Every evening: downloads EGX prices, index, disclosures and dividends; checks them for bad prints and "
        "splits.</li><li>Asks one question first: is the market worth being in, or are T-bills better? "
        "(EGX 30 against its 200-day average.)</li>"
        "<li>Counts how often each price situation worked in the past, after costs, and shows a card only for "
        "types that passed a test fixed in advance.</li>"
        "<li>Writes every prediction to a hash-chained journal before the outcome and scores it later, "
        "so the record cannot be edited after the fact.</li></ul></section>",
        "<section><h2>Tonight's market rule</h2>" + to_html("\n".join(card_lines)) + "</section>",
        f"<section><h2>Market heatmap, {html.escape(str(hm_day))}</h2>" + heatmap.section(hm_day, hm_items) + "</section>",
        "<section>" + to_html(sections(brief.read_text(), KEEP_BRIEF)) + "</section>",
        "<section><h2>Time machine: buy COMI tonight, stop −8%, target +15%, 60 sessions</h2>"
        f"<pre>{html.escape(time_machine())}</pre></section>",
        "<section>" + to_html(sections((DATA / "scoreboard" / "latest.md").read_text(), KEEP_SCORE)) + "</section>",
        "<p class=foot>OMIE. Private research system. Figures are history, not forecasts; costs and taxes "
        "included where stated.</p>",
    ])
    page = (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><title>OMIE Tonight</title><style>{CSS}{heatmap.CSS}</style><main>{body}</main></html>")
    leaks = [w for w in ("ATD", "holdings.json") if w in page]
    assert not leaks, f"private words in the demo: {leaks}"
    out = DATA / "demo" / f"omie_{day}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    assert sections("## Bottom line\n- Your portfolio: 5\n- Market: up\n## Your holdings\n| a |", ("Bottom line",)) \
        == "## Bottom line\n- Market: up"
    sys.exit(main())
