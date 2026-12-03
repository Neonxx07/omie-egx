"""EGX Trader — the daily scan (ADR 0048).

    .venv/bin/python tools/egx_trader.py scan [--horizon 20]

Reads OMIE's private warehouse only. Prints each signal with its evidence and
writes the full result to ``egx_data/trader/scan_<date>.json`` (gitignored).
Signals are statistics with their record attached, for the owner's own use;
nothing here places an order.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from trader.data import load_market
from trader.scan import scan

ROOT = Path("egx_data")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["scan"])
    parser.add_argument("--horizon", type=int, default=20)
    args = parser.parse_args()

    market = load_market(ROOT)
    results = scan(market, horizon=args.horizon)
    as_of = max((s.dates[-1] for s in market), default=None)
    print(f"EGX Trader scan — {len(market)} securities, latest session {as_of}, horizon {args.horizon} sessions")
    print("Signals are statistics with their record attached, not certainties. Nothing is executed.\n")
    for status in ("actionable", "no_edge", "insufficient_evidence"):
        group = [r for r in results if r.signal.status.value == status]
        print(f"== {status} ({len(group)})")
        for r in group:
            line = r.signal.headline
            if r.signal.plan and status == "actionable":
                p = r.signal.plan
                line += f" | plan: entry {p.entry:g}, stop {p.stop:g}, target {p.target:g} (1:{p.reward_to_risk:g})"
            print("  " + line)
            for c in r.caveats:
                print("      · " + c)
    out = ROOT / "trader" / f"scan_{as_of}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([{**asdict(r.signal), "status": r.signal.status.value,
                                "caveats": list(r.caveats)} for r in results],
                              default=str, indent=1), encoding="utf-8")
    print(f"\nwritten {out}")


if __name__ == "__main__":
    main()
