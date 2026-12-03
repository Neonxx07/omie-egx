"""Loads the committed fixture CSVs into a ``BitemporalStore``.

``docs/BRIEF.md`` §2 calls making everything "developable and testable
against fixtures alone" the most important instruction in Phase 0. These
loaders are what makes that true in practice.

They live in ``core`` rather than beside a particular engine because they are
generic: they read the committed CSVs into the store's own types and know
nothing about gold, EGX or any model. (They began life in ``gold.fixtures``,
which was the only consumer until the Phase 5 page needed COMI's prices too.)

The real EGX ingestion path — two independent sources reconciled against each
other, per ``docs/BRIEF.md`` §4 — is a different problem and is currently
blocked; see ``docs/data-sources/egx.md``.
"""

import csv
from datetime import date, datetime
from pathlib import Path

from core.domain import Bar, MacroObservation
from core.store import BitemporalStore
from core.types import Currency, EntityRef

FIXTURES_DIR = Path(__file__).resolve().parents[4] / "fixtures"

# Fixture bars carry no knowledge_date column: they are end-of-day prints,
# knowable at the close of the day they describe. ADR 0004 flagged that the
# loader would have to impute this; this is that imputation, in one place,
# stated rather than scattered.
_EOD_KNOWABLE_SAME_DAY = True


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() == "true"


def load_bars(store: BitemporalStore, tickers: set[str] | None = None, path: Path | None = None) -> int:
    """Load ``eod_prices.csv``. ``tickers`` filters to a subset; ``None``
    loads every ticker in the file."""
    source = path or FIXTURES_DIR / "eod_prices.csv"
    bars: list[Bar] = []
    with open(source, newline="") as handle:
        for row in csv.DictReader(handle):
            if tickers is not None and row["ticker"] not in tickers:
                continue
            effective = date.fromisoformat(row["date"])
            bars.append(
                Bar(
                    entity=EntityRef(ticker=row["ticker"], venue=row["venue"]),
                    effective_date=effective,
                    knowledge_date=effective if _EOD_KNOWABLE_SAME_DAY else effective,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=int(row["volume"]),
                    currency=Currency(row["currency"]),
                    halt_flag=_parse_bool(row["halt_flag"]),
                    limit_hit=_parse_bool(row["limit_hit"]),
                    source="FIXTURE",
                )
            )
    store.seed_bars(bars)
    return len(bars)


def load_macro_observations(store: BitemporalStore, path: Path | None = None) -> int:
    """Load ``macro_observations.csv``, preserving each row's own
    ``knowledge_date`` — the publication instant, never the load time."""
    source = path or FIXTURES_DIR / "macro_observations.csv"
    observations: list[MacroObservation] = []
    with open(source, newline="") as handle:
        for row in csv.DictReader(handle):
            observations.append(
                MacroObservation(
                    series_id=row["series_id"],
                    source=row["source"],
                    effective_date=date.fromisoformat(row["effective_date"]),
                    knowledge_date=datetime.fromisoformat(row["knowledge_date"]),
                    value=float(row["value"]),
                    unit=row["unit"],
                )
            )
    store.seed_macro_observations(observations)
    return len(observations)
