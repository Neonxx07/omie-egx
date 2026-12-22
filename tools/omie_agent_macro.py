"""Run the Macro agent: Egypt's monthly macro facts as findings, dated by when each was public.

    .venv/bin/python tools/omie_agent_macro.py

Reads ``omie_egx.duckdb`` read-only and ``egx_data/reference/tbill_91d.csv``; makes no request.
The nightly run calls ``run()`` after the macro and T-bill refreshes. Re-runs update, never duplicate.
"""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

import duckdb

from trader.agents.macro import CPI, SERIES, Obs, macro_findings
from trader.findings import read_findings, write_findings

ROOT = Path("egx_data")
DB = Path("omie_egx.duckdb")


def _series(db: Path, now: datetime) -> dict[str, list[Obs]]:
    ids = [*SERIES, CPI]
    with duckdb.connect(str(db), read_only=True) as c:
        rows = c.execute(
            "SELECT series_id, effective_date, knowledge_date, value FROM macro_observations "
            f"WHERE series_id IN ({', '.join('?' * len(ids))}) AND knowledge_date <= ? "
            "ORDER BY effective_date, knowledge_date, ingest_seq", [*ids, now]).fetchall()
    out: dict[str, list[Obs]] = {}
    for sid, eff, known, value in rows:
        out.setdefault(sid, []).append(Obs(eff, known.date(), float(value)))
    return out


def _tbills(path: Path) -> list[tuple[date, float]]:
    with path.open(encoding="utf-8") as f:
        return [(date.fromisoformat(r["auction_date"]), float(r["yield_pct"])) for r in csv.DictReader(f)]


def run(root: Path = ROOT, db: Path = DB, today: date | None = None) -> str:
    now = datetime.combine(today or date.today(), datetime.max.time())
    findings = macro_findings(_series(db, now), _tbills(root / "reference" / "tbill_91d.csv"))
    counts = write_findings(root, findings, now=datetime.now())
    latest = (read_findings(root, as_of=now.date()).filter(agent="macro").sort("known_at")
              .unique("check", keep="last").sort("check"))
    shown = {r["check"]: r["claim"] for r in latest.iter_rows(named=True)}
    keep = [shown[k] for k in ("inflation", "real_tbill_yield", "reserves", "egp_per_usd") if k in shown]
    return (f"macro agent: {counts['added']} new facts, {counts['updated']} rechecked. Latest known: "
            + "; ".join(keep))


if __name__ == "__main__":
    print(run())
