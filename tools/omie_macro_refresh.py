"""Refresh Egypt's official macro series (IMF SDMX) and the World Bank commodity sheet into omie_egx.duckdb.

    .venv/bin/python tools/omie_macro_refresh.py          # at most once every 7 days (nightly job)
    .venv/bin/python tools/omie_macro_refresh.py --force

The adapters re-fetch every series from its start; only observations not already held with the same
value are appended (a changed value is a revision and is appended beside the old one: the store is
bitemporal and never overwrites). Everything is fetched before the database is touched, and the
database is copied to egx_data/backups first. No key; IMF and World Bank are free public APIs.
"""

from __future__ import annotations

import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for pkg in ("core", "macro"):
    sys.path.insert(0, str(ROOT / "packages" / pkg / "src"))

from core.domain import MacroObservation  # noqa: E402

DB = ROOT / "omie_egx.duckdb"
STAMP = ROOT / "egx_data" / "macro_refresh.txt"
EVERY = timedelta(days=7)


def fresh_only(fetched: dict[str, list[MacroObservation]],
               held: set[tuple[str, date, float]]) -> dict[str, list[MacroObservation]]:
    """Per series, the observations whose (series, period, value) is not already held."""
    return {s: [o for o in obs if (o.series_id, o.effective_date, round(o.value, 9)) not in held]
            for s, obs in fetched.items()}


def _held(db: Path) -> set[tuple[str, date, float]]:
    import duckdb

    with duckdb.connect(str(db), read_only=True) as con:
        rows = con.execute("select series_id, effective_date, value from macro_observations").fetchall()
    return {(s, d, round(float(v), 9)) for s, d, v in rows}


def refresh(db: Path = DB, *, force: bool = False, today: date | None = None) -> str:
    from macro.adapters import imf, worldbank

    today = today or date.today()
    if not force and STAMP.exists() and today - date.fromisoformat(STAMP.read_text().strip()) < EVERY:
        return ""
    fetched: dict[str, list[MacroObservation]] = {}
    failed: list[str] = []
    for spec in imf.EGYPT_SERIES:
        try:
            fetched[spec.series_id] = imf.fetch_series(spec)[0]
        except Exception as exc:  # noqa: BLE001 - one series failing must not stop the others
            failed.append(f"{spec.series_id} ({type(exc).__name__})")
    try:
        for series_id, (obs, _) in worldbank.fetch(worldbank._http_fetch(worldbank.PINK_SHEET_URL)).items():
            fetched[series_id] = obs
    except Exception as exc:  # noqa: BLE001
        failed.append(f"World Bank sheet ({type(exc).__name__})")
    new = {s: o for s, o in fresh_only(fetched, _held(db)).items() if o}
    if new:
        from core.runlog import run_macro_ingestion
        from core.store import BitemporalStore

        backup = ROOT / "egx_data" / "backups" / f"omie_egx_{today}.duckdb"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db, backup)
        store = BitemporalStore(str(db))
        for series_id, obs in new.items():
            run_macro_ingestion(store, model_id="macro.refresh",
                                parameters={"series_id": series_id, "appended": len(obs)},
                                fetch=lambda obs=obs: obs)  # type: ignore[misc]
        del store  # the store has no close(); dropping it releases DuckDB's file lock for later readers
    STAMP.write_text(str(today))
    latest = {s: max(o.effective_date for o in obs) for s, obs in new.items()}
    shown = ", ".join(f"{s} to {d:%Y-%m}" for s, d in sorted(latest.items())[:6])
    return (f"macro refresh: {sum(map(len, new.values()))} new observations in {len(new)} series"
            + (f" ({shown}{' …' if len(new) > 6 else ''})" if new else "")
            + (f"; failed: {', '.join(failed)}" if failed else ""))


if __name__ == "__main__":
    print(refresh(force="--force" in sys.argv) or f"macro refresh: done within the last {EVERY.days} days")
