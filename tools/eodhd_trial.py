"""EODHD trial: is its EGX price history good enough to buy? Judged against EGX's own closes.

    .venv/bin/python tools/eodhd_trial.py --plan          # what would be asked; no request
    .venv/bin/python tools/eodhd_trial.py                 # the free tier: 18 stocks + 2 indices (20 calls)
    .venv/bin/python tools/eodhd_trial.py --limit 60      # a one-month paid trial

**A trial, not a dependency.** Nothing in OMIE's nightly jobs imports this
file. It reads the key the way every OMIE EODHD call does
(``core.credentials``: OS keychain, then environment) and never prints,
logs or stores it. It writes a private report under ``egx_data/research/``
(gitignored; EODHD's terms allow private storage and analysis only).

What it compares, using ``egxdata.vendor_check`` and thresholds fixed in
advance:

* every stock OMIE holds EGX's own price history for: EODHD's raw closes vs
  EGX's, session by session, over the period both cover;
* the EGX 30 (``EGX30.INDX``) vs OMIE's CASE30 series, and the EGX 70 EWI
  (``EGX70.INDX``) vs OMIE's daily captures of it;
* how far back EODHD goes for each, against EGX's own first session.

The free tier serves about one year and 20 calls a day; a paid month serves
the full history. The verdict is the same test either way.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_paper import captured_closes  # noqa: E402

from egxdata.vendor_check import CLOSE_TOLERANCE, MAX_EXTRA, MAX_MISSING, MIN_AGREEMENT, SeriesCheck, compare, verdict  # noqa: E402,E501
from trader.eye import _index_series  # noqa: E402
from warehouse.layout import Warehouse  # noqa: E402

ROOT = Path("egx_data")
FREE_TIER_CALLS = 20
INDICES = (("EGX30", "EGX 30"), ("EGX70", "EGX 70 EWI"))


def reference_stocks(root: Path) -> list[tuple[str, str, dict[date, float]]]:
    """(ticker, ISIN, EGX's own raw closes) for every equity whose EGX history OMIE holds."""
    w = Warehouse(root=root)
    secs = pl.read_parquet(w.silver_securities()).filter(pl.col("security_type") == "equity")
    out = []
    for r in secs.sort("isin").iter_rows(named=True):
        path = w.bronze_egx_prices(r["isin"])
        if not path.exists() or not r["ticker"]:
            continue
        b = pl.read_parquet(path)
        out.append((str(r["ticker"]), str(r["isin"]),
                    {d: float(c) for d, c in zip(b["trade_date"].to_list(), b["close"].to_list()) if c}))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true", help="list what would be asked, then stop")
    parser.add_argument("--limit", type=int, default=FREE_TIER_CALLS - len(INDICES), help="stocks to ask for")
    parser.add_argument("--start", default="2005-01-01")
    args = parser.parse_args()

    stocks = reference_stocks(ROOT)[: args.limit]
    print(f"{len(stocks)} stocks with EGX's own history + {len(INDICES)} indices = "
          f"{len(stocks) + len(INDICES)} EODHD calls")
    if args.plan:
        print(", ".join(t for t, _, _ in stocks))
        return

    from egxdata.adapters.eodhd import INDX_SUFFIX, EodhdAdapter, EodhdError

    try:
        vendor = EodhdAdapter(allow_prompt=False)
    except Exception as exc:  # noqa: BLE001 - no key is an ordinary outcome
        sys.exit(f"no EODHD key available ({type(exc).__name__}); store it in the keychain as EODHD_API_KEY")
    start, end = date.fromisoformat(args.start), date.today()

    def bars(ticker: str, suffix: str | None = None) -> dict[date, float]:
        report = vendor.fetch(ticker, start, end) if suffix is None else vendor.fetch(ticker, start, end, suffix)
        return {b.effective_date: float(b.close) for b in report.bars}

    checks: list[SeriesCheck] = []
    errors: list[str] = []
    for ticker, isin, ref in stocks:
        try:
            checks.append(compare(f"{ticker} ({isin})", bars(ticker), ref))
        except EodhdError as exc:          # already redacted by the adapter
            errors.append(f"{ticker}: {exc}")
    days, close, _ = _index_series(ROOT)
    references = {"EGX30": dict(zip(days, (float(x) for x in close))),
                  "EGX70": captured_closes(ROOT, "index-data-egx70")}
    for symbol, name in INDICES:
        try:
            checks.append(compare(name, bars(symbol, INDX_SUFFIX), references[symbol]))
        except EodhdError as exc:
            errors.append(f"{symbol}: {exc}")

    lines = [f"# EODHD trial, {date.today()}", "",
             f"**{verdict(checks)}.** Thresholds fixed before the data: closes within {CLOSE_TOLERANCE:.1%} on "
             f"≥{MIN_AGREEMENT:.0%} of shared sessions; ≤{MAX_MISSING:.0%} of EGX sessions missing; "
             f"≤{MAX_EXTRA:.0%} invented sessions.", "",
             "| series | EODHD from | EGX from | shared | agree | missing | extra | pass |",
             "|---|---|---|---|---|---|---|---|"]
    for c in checks:
        a = f"{c.agreement:.1%}" if c.agreement is not None else "-"
        lines.append(f"| {c.name} | {c.vendor_first} | {c.reference_first} | {c.overlap} | {a} | {c.missing} | "
                     f"{c.extra} | {'yes' if c.passed else '**no**'} |")
    worst = [(c.name, w) for c in checks for w in c.worst]
    if worst:
        lines += ["", "Largest disagreements (day, EODHD, EGX):"]
        lines += [f"* {n}: {d} {v:g} vs {r:g}" for n, (d, v, r) in worst[:30]]
    if errors:
        lines += ["", "Errors:", *[f"* {e}" for e in errors]]
    out = ROOT / "research" / f"eodhd_trial_{date.today()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(
        [{**c.__dict__, "passed": c.passed, "worst": [[str(d), v, r] for d, v, r in c.worst],
          "vendor_first": str(c.vendor_first), "reference_first": str(c.reference_first)} for c in checks],
        indent=1), encoding="utf-8")
    print("\n".join(lines[:3]))
    print(f"report: {out}")


if __name__ == "__main__":
    main()
