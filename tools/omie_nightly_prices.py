"""D1 + C5 catch-up: load end-of-day prices, then the forward journal when a session is new.

Run hourly by launchd (scripts/omie-prices-schedule) after the capture. Cheap when there is
nothing new: the price load is idempotent, and the journal runs only when the newest held
session is later than the one it last ran on (state in egx_data/journal/forward_state.json).
The journal is held when the load failed or the newest session was cut short
(``omie_eod.journal_hold``). Every load attempt is recorded in manifests/eod_runs.jsonl.
Exit 0 always unless the journal reports a broken chain; results go to the log.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

STATE = Path(__file__).resolve().parent.parent / "egx_data" / "journal" / "forward_state.json"


def nothing_new(now: datetime) -> bool:
    """The journal already ran on the latest finished session: prices held, nothing to load.

    Checked before the heavy imports, so an hourly run with nothing to do costs about a second.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "packages" / "warehouse" / "src"))
    from warehouse.eod import expected_session

    try:
        done = json.loads(STATE.read_text(encoding="utf-8")).get("last_session")
    except (OSError, ValueError):
        return False
    return bool(done == expected_session(now).isoformat())


def main() -> int:
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    if nothing_new(now):
        print(f"== {stamp} nothing new: the journal already ran on the latest finished session")
        return 0
    print(f"== {stamp}")
    import polars as pl

    from omie_cards_forward import main as forward_main
    from omie_eod import ROOT, journal_hold
    from omie_eod import load as eod_load

    record = eod_load(["--trigger", "scheduled"])
    hold = journal_hold(record)
    if hold:
        print(f"forward journal held: {hold}")
        return 0
    table = ROOT / "silver" / "eod_prices" / "eod_prices.parquet"
    if not table.exists():
        print("no end-of-day table yet")
        return 0
    latest = str(pl.read_parquet(table, columns=["session"])["session"].max())
    try:
        done = json.loads(STATE.read_text(encoding="utf-8")).get("last_session")
    except (OSError, ValueError):
        done = None
    if done == latest:
        print(f"forward journal already ran on {latest}")
        return 0
    code = forward_main([])
    if code == 0:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"last_session": latest, "ran_at": stamp}), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
