"""Add new 91-day T-bill auction results to egx_data/reference/tbill_91d.csv (it was updated by hand).

    .venv/bin/python tools/omie_tbill_refresh.py          # nightly: asks only when the newest held auction is 7+ days old

Source: Afronomics' free CSV of CBE's own auction results (latest 12 months, no key; CBE's site refuses
automated reads). Its values match the hand-recorded rows. Rows are only appended: an auction already
held is never changed, and a held row the source disagrees with is reported instead. After adding,
tbill_monthly.csv (derived from this file) is rebuilt. One request; generic client name.
"""

from __future__ import annotations

import csv
import io
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

URL = "https://www.afronomicsfeed.com/api/data/tbills/egypt"
FILE = Path("egx_data/reference/tbill_91d.csv")
EVERY = timedelta(days=7)


def parse(text: str) -> dict[date, float]:
    """91-day auctions in the source's CSV (comment lines start with #): auction date -> yield in percent."""
    body = "\n".join(line for line in text.splitlines() if line and not line.startswith("#"))
    out = {}
    for r in csv.reader(io.StringIO(body)):
        if len(r) >= 3 and r[1] == "91" and r[0][:4].isdigit():
            out[date.fromisoformat(r[0])] = float(r[2])
    return out


def held(path: Path) -> dict[date, float]:
    with path.open(encoding="utf-8") as f:
        return {date.fromisoformat(r["auction_date"]): float(r["yield_pct"]) for r in csv.DictReader(f)}


def merge(have: dict[date, float], got: dict[date, float]) -> tuple[dict[date, float], list[str]]:
    """(auctions to append, disagreements with held rows). Held rows always win."""
    new = {d: y for d, y in got.items() if d not in have}
    clash = [f"{d}: held {have[d]:.3f}%, source {y:.3f}%" for d, y in sorted(got.items())
             if d in have and abs(have[d] - y) > 0.0005]
    return new, clash


def _get(url: str) -> str:  # pragma: no cover - network
    req = urllib.request.Request(url, headers={"User-Agent": "OMIE-research/0.1 (Egyptian market research)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return str(r.read(2_000_000).decode("utf-8"))


def refresh(path: Path = FILE, *, fetch=_get, today: date | None = None) -> str:  # type: ignore[no-untyped-def]
    today = today or date.today()
    have = held(path)
    if have and today - max(have) < EVERY:
        return ""
    new, clash = merge(have, parse(fetch(URL)))
    if new:
        with path.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            for d in sorted(new):
                w.writerow([d.isoformat(), f"{new[d]:.3f}",
                            f"CBE auction results via afronomicsfeed.com/api/data/tbills/egypt (read {today})"])
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from omie_tbill_monthly import main as rebuild_monthly

        rebuild_monthly()
    latest = max([*have, *new]) if (have or new) else None
    line = (f"T-bills: {len(new)} new 91-day auctions (latest {latest}, {({**have, **new})[latest]:.2f}%)"
            if new and latest else f"T-bills: no new 91-day auction since {latest}")
    return line + (f"; SOURCE DISAGREES with held rows: {'; '.join(clash[:3])}" if clash else "")


if __name__ == "__main__":
    print(refresh() or "T-bills: newest auction held is under 7 days old")
