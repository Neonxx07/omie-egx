"""Where everything lives, and the rule that makes the layout meaningful.

    RAW      exactly what a provider returned, plus how it was requested
    BRONZE   normalized to a stable schema, still one row per source row
    SILVER   clean analytical entities, typed, deduplicated, validated
    GOLD     derived analytics -- returns, factors, event studies, signals
    DUCKDB   the query engine, holding nothing that cannot be rebuilt

**Parquet is the system of record. DuckDB is a cache with a query planner.**
The test of that claim is operational, not rhetorical: `omie-warehouse db
rebuild` deletes the database and recreates it from Parquet, and if anything
is lost the claim was false.

Raw is append-only. A provider that answers differently tomorrow is evidence
about the provider, and overwriting yesterday's response destroys the only
copy of that evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

#: Default root. Existing collection work already writes under this name, so
#: the new structure grows around it rather than replacing it.
DEFAULT_ROOT = Path("egx_data")

LAYERS = ("raw", "bronze", "silver", "gold")

RAW_SUBDIRS = ("bff", "external", "metadata")
BRONZE_SUBDIRS = (
    "securities", "prices", "indices", "fundamentals", "financials",
    "news", "disclosures", "investor_flows", "reference",
)
SILVER_SUBDIRS = (
    "securities", "daily_prices", "index_daily", "financial_statements",
    "financial_observations", "market_observations",
    "news", "disclosures", "investor_flows",
)
GOLD_SUBDIRS = (
    "returns", "valuation", "factors", "event_studies", "anomalies",
    "sector_analysis", "company_snapshots", "signals",
)
OTHER_DIRS = ("duckdb", "checkpoints", "manifests", "logs")


@dataclass(frozen=True)
class Warehouse:
    """Resolves paths. Creates nothing until asked, and deletes nothing ever."""

    root: Path = DEFAULT_ROOT

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def bronze(self) -> Path:
        return self.root / "bronze"

    @property
    def silver(self) -> Path:
        return self.root / "silver"

    @property
    def gold(self) -> Path:
        return self.root / "gold"

    @property
    def duckdb_path(self) -> Path:
        return self.root / "duckdb" / "omie.duckdb"

    @property
    def manifests(self) -> Path:
        return self.root / "manifests"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def checkpoints(self) -> Path:
        return self.root / "checkpoints"

    def ensure(self) -> list[Path]:
        """Create the tree. Idempotent, and it never removes anything.

        Existing collection output (``egx_data/index_history/``) is left
        exactly where it is: it is raw evidence, and the migration reads it
        rather than moving it.
        """
        created: list[Path] = []
        for layer, subdirs in (
            ("raw", RAW_SUBDIRS), ("bronze", BRONZE_SUBDIRS),
            ("silver", SILVER_SUBDIRS), ("gold", GOLD_SUBDIRS),
        ):
            for sub in subdirs:
                path = self.root / layer / sub
                if not path.exists():
                    path.mkdir(parents=True, exist_ok=True)
                    created.append(path)
        for name in OTHER_DIRS:
            path = self.root / name
            if not path.exists():
                path.mkdir(parents=True, exist_ok=True)
                created.append(path)
        return created

    # ------------------------------------------------------------- datasets

    def bronze_index_daily(self, index_name: str) -> Path:
        """Hive-partitioned by index, one file per index.

        Deliberately not one file per API response. Seven thousand daily rows
        is a single small Parquet file; fragmenting it into seventy would make
        every read pay an open-file cost for no benefit.
        """
        return self.bronze / "indices" / f"index={index_name}" / "data.parquet"

    def silver_index_daily(self) -> Path:
        return self.silver / "index_daily" / "index_daily.parquet"

    def bronze_daily_prices(self) -> Path:
        return self.bronze / "prices" / "daily_prices.parquet"

    def silver_daily_prices(self) -> Path:
        return self.silver / "daily_prices" / "daily_prices.parquet"

    def silver_securities(self) -> Path:
        return self.silver / "securities" / "securities.parquet"

    def silver_security_observations(self) -> Path:
        """One row per (isin, observed_session) -- the point-in-time record."""
        return self.silver / "securities" / "observations.parquet"

    def raw_price_history(self, run_date: str, isin: str) -> Path:
        """Gzipped raw body, one per security per collection day."""
        return self.raw / "bff" / "egx" / "price-volume-points" / run_date / f"{isin}.json.gz"

    def bronze_egx_prices(self, isin: str) -> Path:
        """One file per security, so a backfill is resumable and each write
        is atomic for that security alone."""
        return self.bronze / "prices" / "source=egx_bff" / f"isin={isin}" / "data.parquet"

    def raw_response(self, provider: str, endpoint: str, run_id: str, on: date | None = None) -> Path:
        """Deterministic, collision-free, and sorted by collection date.

        The run id is in the filename rather than only in a sidecar so a
        directory listing alone answers "which run produced this?".
        """
        day = (on or date.today()).isoformat()
        return self.raw / "bff" / provider / endpoint / f"{day}__{run_id}.json"
