"""TradingView trial: is its EGX history good enough to use? Judged against OMIE's adjusted closes.

    .venv/bin/python tools/tv_trial.py --plan          # what would be asked; no request
    .venv/bin/python tools/tv_trial.py                 # 20 stocks, one request every 3 s
    .venv/bin/python tools/tv_trial.py --limit 60      # a wider trial

**A trial, not a dependency.** Nothing in OMIE's nightly jobs imports this
file. It writes a private report under ``egx_data/research/`` and leaves the
bars it fetched under ``egx_data/external/tv_bars/``; neither is mixed into
the warehouse.

What it compares, using ``egxdata.vendor_check`` and the thresholds fixed
there before any data was seen:

* TradingView's daily closes against **OMIE's adjusted closes**
  (``gold/adjusted_prices``) for every security whose corporate actions have
  been checked. Adjusted closes are the right reference because TradingView
  adjusts for splits and bonus issues just as ``gold/adjusted_prices`` does;
  comparing its adjusted series with EGX's raw closes would manufacture a
  disagreement on every ex-date.

The source is unofficial: tvDatafeed is a scraper with no login, used on the
owner's explicit 2026-11-14 decision (an exception to ADR 0046). It is asked
for one stock at a time, at least three seconds apart, and the run stops after
three consecutive failures instead of retrying.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from egxdata.adapters.tradingview import (
    PACE_SECONDS,
    TV_DIR,
    BarLoader,
    collect_bars,
    tv_loader,
)
from egxdata.vendor_check import (
    CLOSE_TOLERANCE,
    MAX_EXTRA,
    MAX_MISSING,
    MIN_AGREEMENT,
    SeriesCheck,
    compare,
    verdict,
)
from warehouse.layout import Warehouse

ROOT = Path("egx_data")
DEFAULT_LIMIT = 20


def adjusted_reference(root: Path) -> list[tuple[str, str, dict[date, float]]]:
    """(ticker, ISIN, OMIE's adjusted closes) for every action-checked equity.

    Only ``actions_checked`` securities are usable: for the rest no action set
    exists, so their "adjusted" series is still raw and a split would read as a
    disagreement that is really the reference's own gap.
    """
    w = Warehouse(root=root)
    secs = pl.read_parquet(w.silver_securities()).filter(pl.col("security_type") == "equity")
    tickers = {str(r["isin"]): str(r["ticker"]) for r in secs.iter_rows(named=True) if r["ticker"]}
    prices = pl.read_parquet(
        w.gold / "adjusted_prices" / "adjusted_prices.parquet"
    ).filter(pl.col("actions_checked"))

    out: list[tuple[str, str, dict[date, float]]] = []
    for isin in sorted(prices["isin"].unique().to_list()):
        ticker = tickers.get(isin)
        if not ticker:
            continue
        rows = prices.filter(pl.col("isin") == isin)
        out.append(
            (
                ticker,
                isin,
                {
                    d: float(c)
                    for d, c in zip(rows["trade_date"].to_list(), rows["close"].to_list())
                    if c
                },
            )
        )
    return out


def run_trial(
    root: Path,
    *,
    load: BarLoader,
    limit: int,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[SeriesCheck], dict[str, Any]]:
    """Fetches the first ``limit`` reference stocks and compares every fetched one.

    ``sleep`` is injected so a test can run the pacing logic without waiting;
    nothing else here touches the network, because ``load`` is the caller's.
    """
    references = adjusted_reference(root)[:limit]
    summary = collect_bars(
        root,
        [(isin, ticker) for ticker, isin, _ in references],
        load=load,
        sleep=sleep,
    )

    by_isin = {isin: (ticker, closes) for ticker, isin, closes in references}
    checks: list[SeriesCheck] = []
    for isin in summary["fetched"]:
        ticker, reference = by_isin[isin]
        frame = pl.read_parquet(root / TV_DIR / f"{isin}.parquet")
        closes = {
            d: float(c)
            for d, c in zip(frame["trade_date"].to_list(), frame["close"].to_list())
            if c
        }
        checks.append(compare(f"{ticker} ({isin})", closes, reference))
    return checks, summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true", help="list what would be asked, then stop")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="stocks to ask for")
    args = parser.parse_args()

    stocks = adjusted_reference(ROOT)[: args.limit]
    print(
        f"{len(stocks)} stocks with OMIE's adjusted closes = {len(stocks)} TradingView requests, "
        f"one every {PACE_SECONDS:g} s"
    )
    if args.plan:
        print(", ".join(t for t, _, _ in stocks))
        return

    checks, summary = run_trial(ROOT, load=tv_loader(), limit=args.limit)

    lines = [
        f"# TradingView trial, {date.today()}",
        "",
        f"**{verdict(checks)}.** Thresholds fixed before the data: closes within {CLOSE_TOLERANCE:.1%} on "
        f"≥{MIN_AGREEMENT:.0%} of shared sessions; ≤{MAX_MISSING:.0%} of OMIE sessions missing; "
        f"≤{MAX_EXTRA:.0%} invented sessions.",
        "",
        "Reference: OMIE's adjusted closes from `gold/adjusted_prices` (splits and bonus issues applied).",
        "Source: TradingView via tvDatafeed — unofficial, no login (owner decision 2026-11-14).",
        "",
        f"Requests: {len(summary['fetched'])} fetched, {len(summary['empty'])} empty, "
        f"{len(summary['failed'])} failed; stopped after consecutive failures: {summary['stopped']}.",
        "",
        "| series | TradingView from | OMIE from | shared | agree | missing | extra | pass |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in checks:
        a = f"{c.agreement:.1%}" if c.agreement is not None else "-"
        lines.append(
            f"| {c.name} | {c.vendor_first} | {c.reference_first} | {c.overlap} | {a} | {c.missing} | "
            f"{c.extra} | {'yes' if c.passed else '**no**'} |"
        )
    worst = [(c.name, w) for c in checks for w in c.worst]
    if worst:
        lines += ["", "Largest disagreements (day, TradingView, OMIE):"]
        lines += [f"* {n}: {d} {v:g} vs {r:g}" for n, (d, v, r) in worst[:30]]
    if summary["empty"]:
        lines += ["", "No bars returned:", *[f"* {isin}" for isin in summary["empty"]]]
    if summary["failed"]:
        lines += ["", "Errors:", *[f"* {isin}: {name}" for isin, name in summary["failed"].items()]]
    out = ROOT / "research" / f"tv_trial_{date.today()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(
        json.dumps(
            [
                {
                    **c.__dict__,
                    "passed": c.passed,
                    "worst": [[str(d), v, r] for d, v, r in c.worst],
                    "vendor_first": str(c.vendor_first),
                    "reference_first": str(c.reference_first),
                }
                for c in checks
            ],
            indent=1,
        ),
        encoding="utf-8",
    )
    print("\n".join(lines[:3]))
    print(f"report: {out}")


if __name__ == "__main__":
    main()
