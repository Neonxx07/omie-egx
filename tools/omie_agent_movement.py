"""Run the Movement agent: explain the biggest moves of recent sessions and keep them as findings.

    .venv/bin/python tools/omie_agent_movement.py            # the last 5 sessions held

Reads data already on this laptop (``omie_intel.Data``); makes no request. The nightly run calls
``run()`` after the day's disclosures are caught. The last few sessions are redone each night, so a
missed night or a late-caught disclosure is filled in; findings update, never duplicate.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_intel import Data, top_moves  # noqa: E402

from trader.agents.movement import movement_findings  # noqa: E402
from trader.findings import write_findings  # noqa: E402

ROOT = Path("egx_data")
SESSIONS = 5   # redone each night
MOVES = 10     # per session


def run(root: Path = ROOT, sessions: int = SESSIONS, n: int = MOVES) -> str:
    d = Data(root)
    days = d.sessions()[-sessions:]
    if not days:
        return "movement agent: no sessions held"
    explained = [d.explain(isin, day) for day in days for isin, _ in top_moves(d, day, n)]
    findings = movement_findings(explained)
    counts = write_findings(root, findings, now=datetime.now())
    last = Counter(f.evidence_tier for f in findings if f.period_to == days[-1])
    return (f"movement agent: {sum(last.values())} big moves on {days[-1]} explained (company disclosure before "
            f"the close {last['direct']}, market or sector {last['indirect']}, nothing held {last['none']}); "
            f"findings {counts['added']} added, {counts['updated']} updated")


if __name__ == "__main__":
    print(run())
