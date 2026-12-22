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


def run(root: Path = ROOT) -> str:
    """Run the fixed checks over the statements held and keep them as findings; one line for the brief."""
    paths = sorted((root / "silver" / "mubasher_statements").glob("*.parquet"))
    statements = pl.concat([pl.read_parquet(p) for p in paths], how="diagonal") if paths else pl.DataFrame()
    findings = fundamental_findings(statements)
    counts = write_findings(root, findings, now=datetime.now())
    checks = ", ".join(f"{c} {n}" for c, n in sorted(Counter(f.check for f in findings).items()))
    return (f"fundamentals agent: {len(findings)} findings ({checks}); "
            f"{counts['added']} added, {counts['updated']} updated")


def main() -> None:
    print(run())


if __name__ == "__main__":
    main()
