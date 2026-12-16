"""S25 v1: do EGX stocks beat the market after insiders start buying? (prereg s25_insider_buying_prereg.md)

    .venv/bin/python tools/omie_s25_insiders.py          # event counts only (no prices, no outcomes)
    .venv/bin/python tools/omie_s25_insiders.py --run    # once: refused before its trigger or a second time

Trigger (prereg "When it runs"): no insider PDF left to fetch, or 2027-09-30, whichever comes first.
Entry, outcomes, costs and the pass rule are S19's functions, unchanged.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages" / "trader" / "src"))

from trader.insiders import buying_starts  # noqa: E402

DEADLINE = date(2027, 9, 30)
OUT = ROOT / "egx_data" / "research" / "s25"


def bulletins(root: Path = ROOT / "egx_data") -> list[tuple[str, date, int, int]]:
    """(isin, publication day, shares bought, shares sold) per bulletin; insider and related roles, matched only."""
    t = pl.read_parquet(root / "silver" / "insider_trades" / "insider_trades.parquet")
    t = t.filter(pl.col("role").is_in(["insider", "related"]) & pl.col("isin").is_not_null())
    g = t.group_by("isin", "code", pl.col("published").str.slice(0, 10).str.to_date().alias("day")).agg(
        pl.when(pl.col("side") == "buy").then(pl.col("shares")).otherwise(0).sum().alias("bought"),
        pl.when(pl.col("side") == "sell").then(pl.col("shares")).otherwise(0).sum().alias("sold"))
    return [(r[0], r[1], int(r[2]), int(r[3])) for r in g.select("isin", "day", "bought", "sold").iter_rows()]


def due(pdfs_left: int, today: date) -> bool:
    return (pdfs_left == 0 or today >= DEADLINE) and not (OUT / "events_v1.parquet").exists()


def run() -> list[str]:
    from omie_s19_buybacks import judge, outcomes, prices

    events = buying_starts(bulletins())
    evs, skipped = outcomes(prices(), events)
    OUT.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(evs, infer_schema_length=None).write_parquet(OUT / "events_v1.parquet")
    verdict, lines = judge(evs)
    text = [f"S25 v1 run {date.today()}: {len(events)} buying starts, {len(evs)} with an entry; skipped {dict(skipped)}",
            *lines, f"RESULT: {verdict}"]
    (OUT / "result_v1.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    return text


def main(argv: list[str]) -> int:
    events = buying_starts(bulletins())
    print(f"{len(events)} insider buying starts by year: {dict(sorted(Counter(d.year for _, d in events).items()))}")
    if "--run" in argv:
        from omie_insiders import pending_pdfs

        left = pending_pdfs(ROOT / "egx_data")
        if not due(left, date.today()):
            print(f"not run: {left} insider PDFs left, before {DEADLINE}, or already run (prereg: once)")
            return 1
        print("\n".join(run()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
