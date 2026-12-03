"""DuckDB: the query engine, holding nothing it cannot rebuild.

Every table here is a **view over Parquet**, not a copy. That is what makes
the architecture's central claim testable rather than aspirational: delete
`omie.duckdb`, run `rebuild`, and nothing is lost. If a future table must
materialise — an expensive gold aggregate, say — it belongs in the gold
Parquet layer first and a view over that, so the property survives.

Views also mean a migration that rewrites a Parquet file is visible to the
database immediately, with no reload step to forget.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb

from warehouse.layout import Warehouse


@dataclass(frozen=True)
class ViewSpec:
    """One view, and the Parquet glob behind it."""

    name: str
    glob: str
    layer: str
    note: str = ""

    def exists(self, root: Path) -> bool:
        pattern = self.glob.replace(str(root) + "/", "")
        return any(root.glob(pattern))


def view_specs(warehouse: Warehouse) -> tuple[ViewSpec, ...]:
    """Everything the warehouse knows how to expose.

    A spec whose Parquet does not exist yet is skipped rather than failing
    the rebuild: the warehouse fills in over time, and `db rebuild` must work
    on a half-populated tree.
    """
    root = warehouse.root
    return (
        ViewSpec(
            "bronze_index_daily",
            str(root / "bronze" / "indices" / "index=*" / "data.parquet"),
            "bronze",
            "hive-partitioned by index; one file per index",
        ),
        ViewSpec(
            "silver_index_daily",
            str(warehouse.silver_index_daily()),
            "silver",
            "all indexes unioned, validated, chronological per index",
        ),
        ViewSpec(
            "silver_daily_prices",
            str(warehouse.silver_daily_prices()),
            "silver",
            (
                "one row per (isin, trade_date). price_basis says whether a row "
                "is raw or adjusted; EGX rows are raw_unadjusted (ADR 0045)."
            ),
        ),
        ViewSpec(
            "silver_securities",
            str(warehouse.silver_securities()),
            "silver",
            (
                "latest attributes per ISIN with first/last observed session. "
                "SURVIVOR-BIASED until observations span the study period."
            ),
        ),
        ViewSpec(
            "silver_security_observations",
            str(warehouse.silver_security_observations()),
            "silver",
            "one row per (isin, observed_session): the point-in-time universe",
        ),
        ViewSpec(
            "silver_market_observations",
            str(root / "silver" / "market_observations" / "provider=*" / "*.parquet"),
            "silver",
            (
                "one row per security per provider snapshot, hive-partitioned by "
                "provider. market_date is null where the provider states none -- "
                "such rows are NOT daily bars and must not be treated as dated."
            ),
        ),
        ViewSpec(
            "silver_financial_observations",
            str(root / "silver" / "financial_observations" / "provider=*" / "*.parquet"),
            "silver",
            (
                "one row per reported figure, hive-partitioned by provider. "
                "Reported values only -- unit_scale is null wherever the source "
                "did not state a scale, so no column here is normalised."
            ),
        ),
    )


#: Derived views. SQL rather than Parquet because they are cheap to compute
#: and would otherwise be a copy that can go stale.
DERIVED_SQL: tuple[tuple[str, str, str], ...] = (
    (
        "gold_index_returns",
        """
        SELECT
            index_name,
            trade_date,
            close,
            close / LAG(close) OVER (PARTITION BY index_name ORDER BY trade_date) - 1
                AS simple_return,
            LN(close / LAG(close) OVER (PARTITION BY index_name ORDER BY trade_date))
                AS log_return,
            quality_flag
        FROM silver_index_daily
        """,
        "daily index returns; the first row of each index is null by construction",
    ),
)


@dataclass(frozen=True)
class RebuildReport:
    database: str
    views_created: tuple[str, ...]
    views_skipped: tuple[str, ...]
    row_counts: dict[str, int]

    def summary(self) -> dict[str, object]:
        return {
            "database": self.database,
            "views_created": list(self.views_created),
            "views_skipped": list(self.views_skipped),
            "row_counts": self.row_counts,
        }


def connect(warehouse: Warehouse, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    warehouse.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(warehouse.duckdb_path), read_only=read_only)


def rebuild(warehouse: Warehouse, drop: bool = True) -> RebuildReport:
    """Recreate every view from Parquet.

    ``drop=True`` removes the database file first, which is the honest test
    of the architecture: if anything is lost, Parquet was not the record.
    """
    if drop and warehouse.duckdb_path.exists():
        warehouse.duckdb_path.unlink()

    created: list[str] = []
    skipped: list[str] = []
    counts: dict[str, int] = {}

    with connect(warehouse) as connection:
        for spec in view_specs(warehouse):
            if not _any_match(spec.glob):
                skipped.append(spec.name)
                continue
            connection.execute(
                f"CREATE OR REPLACE VIEW {spec.name} AS "
                f"SELECT * FROM read_parquet('{spec.glob}')"
            )
            created.append(spec.name)
            counts[spec.name] = _scalar_int(
                connection.execute(f"SELECT COUNT(*) FROM {spec.name}").fetchone()
            )

        for name, sql, _note in DERIVED_SQL:
            dependency = sql.strip().split("FROM")[-1].strip().split()[0]
            if dependency not in created:
                skipped.append(name)
                continue
            connection.execute(f"CREATE OR REPLACE VIEW {name} AS {sql}")
            created.append(name)
            counts[name] = _scalar_int(
                connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()
            )

    return RebuildReport(
        database=str(warehouse.duckdb_path),
        views_created=tuple(created),
        views_skipped=tuple(skipped),
        row_counts=counts,
    )


def _scalar_int(result: object) -> int:
    """``fetchone()`` is Optional in DuckDB's stubs; a COUNT(*) never is.

    Unwrapped in one place with an explicit failure, rather than with an
    ignore comment at each call site that would also hide a real None.
    """
    if result is None:
        raise RuntimeError("COUNT(*) returned no row, which should be impossible")
    return int(result[0])  # type: ignore[index]


def _any_match(glob: str) -> bool:
    path = Path(glob)
    if "*" not in glob:
        return path.exists()
    # Split at the first wildcard component and glob from there.
    parts = path.parts
    for index, part in enumerate(parts):
        if "*" in part:
            base = Path(*parts[:index]) if index else Path(".")
            return any(base.glob(str(Path(*parts[index:]))))
    return False


def status(warehouse: Warehouse) -> dict[str, object]:
    """What the database currently exposes. Read-only, creates nothing."""
    if not warehouse.duckdb_path.exists():
        return {
            "database": str(warehouse.duckdb_path),
            "exists": False,
            "hint": "run `omie-warehouse db rebuild` to create it from Parquet",
        }
    with connect(warehouse, read_only=True) as connection:
        rows = connection.execute(
            "SELECT table_name FROM information_schema.tables ORDER BY table_name"
        ).fetchall()
        names = [r[0] for r in rows]
        counts = {}
        for name in names:
            try:
                counts[name] = _scalar_int(
                    connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()
                )
            except duckdb.Error as error:
                counts[name] = -1
                names[names.index(name)] = f"{name} (unreadable: {error})"
    return {
        "database": str(warehouse.duckdb_path),
        "exists": True,
        "views": names,
        "row_counts": counts,
    }
