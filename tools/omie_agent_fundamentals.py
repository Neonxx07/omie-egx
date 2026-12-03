"""Write the fundamentals agent's findings from the Mubasher statements table.

    .venv/bin/python tools/omie_agent_fundamentals.py

Reads every parquet file already under ``egx_data/silver/mubasher_statements``,
runs the fixed checks and writes ``silver/findings/findings.parquet``. It makes
no network request.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path

import polars as pl

from trader.agents.fundamentals import fundamental_findings
from trader.findings import write_findings

ROOT = Path("egx_data")
STATEMENTS = ROOT / "silver" / "mubasher_statements"


def _statements() -> pl.DataFrame:
    """Every statements file held, combined; an empty frame when none is there."""
    paths = sorted(STATEMENTS.glob("*.parquet"))
    if not paths:
        return pl.DataFrame()
    return pl.concat([pl.read_parquet(path) for path in paths], how="diagonal")


def main() -> None:
    findings = fundamental_findings(_statements())
    counts = write_findings(ROOT, findings, now=datetime.now())
    print(f"Findings: {counts['added']} added, {counts['updated']} updated.")
    for check, count in sorted(Counter(f.check for f in findings).items()):
        print(f"  {check}: {count}")


if __name__ == "__main__":
    main()
