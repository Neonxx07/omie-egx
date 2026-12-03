"""D1: data-quality and expected-versus-observed coverage report for the end-of-day table.

    .venv/bin/python tools/omie_eod_quality.py

Recomputes every check over the whole table (``warehouse.eod.quality``) and the coverage of
each session from the load manifests' run records; changes nothing. Prints aggregate counts
(ADR 0046: no per-security series is published) and writes the keys of flagged rows to
``egx_data/manifests/eod_quality_<date>.json``. No network.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_eod import ROOT, securities_master  # noqa: E402
from warehouse.eod import CAIRO, NORMALIZATION_VERSION, quality, trading_days  # noqa: E402


def main() -> int:
    silver = ROOT / "silver" / "eod_prices"
    table = pl.read_parquet(silver / "eod_prices.parquet")
    master = securities_master(ROOT)
    currencies = ({} if master is None else
                  dict(master.select("isin", "currency").drop_nulls().iter_rows()))
    result = quality(table, currencies)

    held = sorted(set(table["session"].to_list()))
    try:
        gaps = json.loads((silver / "known_gaps.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        gaps = []
    weekdays = [d.isoformat() for d in trading_days(held[0], held[-1])]
    held_iso = {d.isoformat() for d in held}
    holidays = [d for d in weekdays if d not in held_iso and d not in gaps]
    per_session = table.group_by("session").agg(pl.len().alias("rows")).sort("session")

    # Expected versus observed: every Sunday-Thursday is expected unless shown to be a
    # holiday; a session held must have rows equal to EGX's totalCount (load manifests).
    totals: dict[str, tuple[int, int | None]] = {}
    for path in sorted((ROOT / "manifests").glob("eod_load_*.json")):
        try:
            for cov in json.loads(path.read_text(encoding="utf-8")).get("coverage", []):
                totals.setdefault(cov["session"], (cov["rows"], cov["total_count"]))
        except (OSError, ValueError, KeyError):
            continue
    cut = [s for s, (rows, total) in totals.items() if total is not None and rows != total]
    unknown_total = [d for d in sorted(held_iso) if d not in totals]

    result.update({"normalization_version": NORMALIZATION_VERSION,
                   "first_session": str(held[0]), "last_session": str(held[-1]),
                   "weekdays": len(weekdays), "sessions_held": len(held),
                   "missed_sessions": gaps, "no_session_days": holidays,
                   "cut_short_sessions": cut, "sessions_without_total": unknown_total,
                   "rows_per_session": {"min": int(per_session["rows"].min()),  # type: ignore[arg-type]
                                        "max": int(per_session["rows"].max())}})  # type: ignore[arg-type]
    stamp = datetime.now(CAIRO).strftime("%Y-%m-%dT%H%M")
    out = ROOT / "manifests" / f"eod_quality_{stamp}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")

    print(f"{result['rows']} rows, {len(held)} sessions held of {len(weekdays)} Sunday-Thursdays "
          f"({held[0]} to {held[-1]}); rows per session {result['rows_per_session']['min']}"
          f"-{result['rows_per_session']['max']}")
    print(f"  missed (known gaps): {', '.join(gaps) or 'none'}; no session (holiday): "
          f"{', '.join(holidays) or 'none'}; cut short: {', '.join(cut) or 'none'}"
          + (f"; total not recorded for {len(unknown_total)}" if unknown_total else ""))
    print(f"  US-dollar-quoted rows (value in EGP, price in USD): {result['usd_quoted_rows']}")
    for name in ("duplicate_key", "high_below_low", "nonpositive_close", "close_outside_range",
                 "extreme_move", "value_outside_range", "volume_spike", "repeated_row"):
        print(f"  {name}: {result[name]['count']}")
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
