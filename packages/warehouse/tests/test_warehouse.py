"""The data platform: pagination, schemas, migration, DuckDB, providers.

The regression test that matters most is `test_egx_pagination_bug_*`: EGX
reports 69 pages for 6,997 rows at 100 per page, and a collector that
believes it loses the most recent 97 rows without erroring.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from warehouse.duck import connect, rebuild, status
from warehouse.layout import Warehouse
from warehouse.manifest import DatasetManifest, load_all
from warehouse.migrate import (
    build_silver_index_daily,
    migrate_index,
    normalize_index_rows,
)
from warehouse.pagination import PaginationPlan, last_page_size, page_count
from warehouse.providers import (
    BFF_HEADER,
    EGXBFFProvider,
    Reachability,
    default_registry,
)
from warehouse.validation import validate_index_daily
from warehouse.validation.index_schemas import FLAG_OHLC, IndexValidationError, flag_ohlc


# ---------------------------------------------------------------- pagination


def test_egx_pagination_bug_6997_rows_needs_70_pages_not_69() -> None:
    """The regression. EGX reports totalPages=69 for totalCount=6997 at page
    size 100. 69 pages is 6,900 rows; the missing 97 are the newest, and the
    collector stops without an error."""
    assert page_count(6997, 100) == 70
    assert page_count(6997, 100) != 69


def test_the_final_partial_page_is_the_whole_point() -> None:
    assert last_page_size(6997, 100) == 97
    assert last_page_size(7000, 100) == 100
    assert last_page_size(0, 100) == 0


@pytest.mark.parametrize("total,size,pages", [
    (6997, 100, 70), (6991, 100, 70), (6997, 25, 280), (100, 100, 1),
    (101, 100, 2), (1, 100, 1), (0, 100, 0), (6997, 1, 6997),
])
def test_page_count_is_ceiling_division(total: int, size: int, pages: int) -> None:
    assert page_count(total, size) == pages


def test_page_count_rejects_nonsense() -> None:
    with pytest.raises(ValueError):
        page_count(100, 0)
    with pytest.raises(ValueError):
        page_count(-1, 100)


def test_plan_quantifies_what_trusting_the_provider_would_cost() -> None:
    plan = PaginationPlan(6997, 100, reported_total_pages=69, reported_has_next_page=False)
    assert plan.pages == 70
    assert plan.reported_is_wrong is True
    assert plan.rows_that_would_be_lost == 97
    assert plan.page_numbers[0] == 1 and plan.page_numbers[-1] == 70


def test_plan_reports_agreement_when_metadata_is_right() -> None:
    plan = PaginationPlan(1000, 100, reported_total_pages=10)
    assert plan.reported_is_wrong is False and plan.rows_that_would_be_lost == 0


def test_paged_body_puts_paging_in_the_body_not_the_query() -> None:
    assert EGXBFFProvider().paged_body(2, 25) == {"pageNumber": 2, "pageSize": 25}


# ------------------------------------------------------------ normalization


def _raw(**over: object) -> dict[str, object]:
    row = {
        "indexDay": "2020-01-05T00:00:00", "indexOpen": 10.0, "indexClose": 11.0,
        "high": 12.0, "low": 9.0, "change": 1.0, "changePer": 10.0,
    }
    row.update(over)
    return row


def test_zero_high_and_low_become_null_not_a_price() -> None:
    """EGX writes 0 for an unpublished extreme. Stored as 0 it is a false
    price that fails high >= close on 8,818 real rows."""
    frame = normalize_index_rows([_raw(high=0, low=0)], "CASE30", "run")
    assert frame["high"][0] is None and frame["low"][0] is None
    assert frame["close"][0] == 11.0


def test_zero_open_or_close_is_not_treated_as_missing() -> None:
    """Only the extremes carry the sentinel. A zero close is a real anomaly
    and must reach validation rather than be hidden."""
    frame = normalize_index_rows([_raw(indexClose=0.0)], "CASE30", "run")
    assert frame["close"][0] == 0.0
    with pytest.raises(IndexValidationError):
        validate_index_daily(frame)


def test_rows_are_sorted_by_date() -> None:
    rows = [_raw(indexDay="2020-03-01T00:00:00"), _raw(indexDay="2020-01-01T00:00:00")]
    frame = normalize_index_rows(rows, "CASE30", "run")
    assert frame["trade_date"].to_list() == [date(2020, 1, 1), date(2020, 3, 1)]


# ------------------------------------------------------------- validation


def _frame(rows: list[dict[str, object]]) -> pl.DataFrame:
    return normalize_index_rows([_raw(**r) for r in rows], "CASE30", "run")


def test_null_extremes_are_accepted() -> None:
    assert validate_index_daily(_frame([{"high": 0, "low": 0}])).height == 1


def test_duplicate_dates_fail_loudly() -> None:
    frame = _frame([{}, {}])
    with pytest.raises(IndexValidationError):
        validate_index_daily(frame)


def test_unsorted_dates_fail() -> None:
    frame = _frame([{"indexDay": "2020-01-01T00:00:00"},
                    {"indexDay": "2020-02-01T00:00:00"}]).reverse()
    with pytest.raises(IndexValidationError, match="chronological"):
        validate_index_daily(frame)


def test_a_few_inconsistent_rows_are_flagged_and_retained() -> None:
    """Source noise. Dropping the row would put a hole in an index series,
    which distorts every return computed across it."""
    # 1 bad row in 200 is 0.5%, inside the ceiling -- the same order as the
    # 5 in 6,997 measured in the real CASE30 series.
    rows: list[dict[str, object]] = [
        {"indexDay": date.fromordinal(date(2020, 1, 1).toordinal() + d).isoformat()
         + "T00:00:00"}
        for d in range(200)
    ]
    rows[0] = {"indexDay": "2020-01-01T00:00:00", "indexClose": 99.0, "high": 12.0}
    validated = validate_index_daily(_frame(rows))
    assert validated.height == 200
    assert (validated["quality_flag"] == FLAG_OHLC).sum() == 1


def test_wholesale_inconsistency_fails_because_it_means_a_mapping_bug() -> None:
    """Half the rows violating OHLC is not source noise -- it is reading the
    wrong column into `high`."""
    rows = [{"indexDay": f"2020-01-{d:02d}T00:00:00", "indexClose": 99.0, "high": 12.0}
            for d in range(1, 21)]
    with pytest.raises(IndexValidationError, match="column mapping error"):
        validate_index_daily(_frame(rows))


def test_flag_detects_each_relationship() -> None:
    for over in ({"high": 1.0, "indexClose": 5.0}, {"low": 90.0, "indexClose": 5.0},
                 {"high": 1.0, "indexOpen": 5.0}):
        flagged = flag_ohlc(_frame([over]))
        assert flagged["quality_flag"][0] == FLAG_OHLC


# --------------------------------------------------- migration end to end


@pytest.fixture
def source_file(tmp_path: Path) -> Path:
    rows = [
        {"indexDay": "2020-01-01T00:00:00", "indexOpen": 100.0, "indexClose": 101.0,
         "high": 0, "low": 0, "change": 1.0, "changePer": 1.0},
        {"indexDay": "2020-01-02T00:00:00", "indexOpen": 101.0, "indexClose": 103.0,
         "high": 104.0, "low": 100.0, "change": 2.0, "changePer": 2.0},
    ]
    path = tmp_path / "case30.json"
    path.write_text(json.dumps({
        "indexName": "CASE30", "source": "test", "pageSize": 100,
        "reportedTotalCount": 2, "reportedTotalPages": 1,
        "calculatedTotalPages": 1, "reportedHasNextPage": False,
        "downloadedRows": 2, "uniqueRows": 2, "data": rows,
    }))
    return path


def test_migration_writes_parquet_and_a_manifest(tmp_path: Path, source_file: Path) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    result = migrate_index("CASE30", source_file, warehouse)
    assert result.rows == 2 and result.duplicates == 0
    assert Path(result.bronze_path).exists()
    manifest = DatasetManifest.read(Path(result.manifest_path))
    assert manifest.validated is True and manifest.rows == 2
    assert manifest.first_date == "2020-01-01"


def test_migration_records_the_missing_extremes_as_a_note(
    tmp_path: Path, source_file: Path
) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    result = migrate_index("CASE30", source_file, warehouse)
    manifest = DatasetManifest.read(Path(result.manifest_path))
    assert any("no intraday high" in note for note in manifest.notes)
    assert result.null_high == 1


def test_migration_is_atomic_leaving_no_temp_file(
    tmp_path: Path, source_file: Path
) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    migrate_index("CASE30", source_file, warehouse)
    assert not list((warehouse.bronze / "indices").rglob("*.tmp"))


def test_migration_is_idempotent(tmp_path: Path, source_file: Path) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    first = migrate_index("CASE30", source_file, warehouse)
    second = migrate_index("CASE30", source_file, warehouse)
    assert first.rows == second.rows
    assert pl.read_parquet(second.bronze_path).height == 2


def test_silver_unions_every_bronze_partition(tmp_path: Path, source_file: Path) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    migrate_index("CASE30", source_file, warehouse)
    migrate_index("CASE30USD", source_file, warehouse)
    silver = build_silver_index_daily(warehouse)
    frame = pl.read_parquet(silver)
    assert frame.height == 4
    assert set(frame["index_name"].unique()) == {"CASE30", "CASE30USD"}


def test_the_two_indexes_stay_separate_logical_series(
    tmp_path: Path, source_file: Path
) -> None:
    """CASE30 and CASE30USD are different indexes, never two currencies of
    one row."""
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    migrate_index("CASE30", source_file, warehouse)
    migrate_index("CASE30USD", source_file, warehouse)
    frame = pl.read_parquet(build_silver_index_daily(warehouse))
    per_index = frame.group_by("index_name").len().sort("index_name")
    assert per_index["len"].to_list() == [2, 2]


# ------------------------------------------------------------------ DuckDB


def test_duckdb_rebuilds_from_parquet_alone(tmp_path: Path, source_file: Path) -> None:
    """The architecture's central claim: delete the database, rebuild, lose
    nothing. If this fails, Parquet was not the record."""
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    migrate_index("CASE30", source_file, warehouse)
    build_silver_index_daily(warehouse)

    first = rebuild(warehouse)
    assert "silver_index_daily" in first.views_created
    assert first.row_counts["silver_index_daily"] == 2

    assert warehouse.duckdb_path.exists()
    warehouse.duckdb_path.unlink()
    assert not warehouse.duckdb_path.exists()

    second = rebuild(warehouse)
    assert second.row_counts == first.row_counts


def test_duckdb_holds_views_not_copies(tmp_path: Path, source_file: Path) -> None:
    """A Parquet rewrite must be visible without reloading."""
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    migrate_index("CASE30", source_file, warehouse)
    build_silver_index_daily(warehouse)
    rebuild(warehouse)

    frame = pl.read_parquet(warehouse.silver_index_daily())
    pl.concat([frame, frame.with_columns(
        pl.lit(date(2020, 1, 3)).alias("trade_date")
    )]).write_parquet(warehouse.silver_index_daily())

    with connect(warehouse, read_only=True) as connection:
        count = connection.execute("SELECT COUNT(*) FROM silver_index_daily").fetchone()[0]
    assert count == 4


def test_rebuild_skips_datasets_that_do_not_exist_yet(tmp_path: Path) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    report = rebuild(warehouse)
    assert "silver_daily_prices" in report.views_skipped
    assert report.views_created == ()


def test_derived_returns_view_is_computed_not_stored(
    tmp_path: Path, source_file: Path
) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    warehouse.ensure()
    migrate_index("CASE30", source_file, warehouse)
    build_silver_index_daily(warehouse)
    rebuild(warehouse)
    with connect(warehouse, read_only=True) as connection:
        rows = connection.execute(
            "SELECT log_return FROM gold_index_returns ORDER BY trade_date"
        ).fetchall()
    assert rows[0][0] is None  # first row of a series has no return
    assert rows[1][0] == pytest.approx(0.0196, abs=1e-3)


def test_status_on_a_missing_database_is_not_an_error(tmp_path: Path) -> None:
    report = status(Warehouse(root=tmp_path / "wh"))
    assert report["exists"] is False and "rebuild" in str(report["hint"])


# ----------------------------------------------------------------- layout


def test_ensure_is_idempotent_and_never_deletes(tmp_path: Path) -> None:
    warehouse = Warehouse(root=tmp_path / "wh")
    keep = warehouse.root / "index_history"
    keep.mkdir(parents=True)
    (keep / "case30.json").write_text("{}")

    assert warehouse.ensure()
    assert warehouse.ensure() == []          # second run creates nothing
    assert (keep / "case30.json").exists()   # existing raw data untouched


def test_manifests_round_trip(tmp_path: Path) -> None:
    manifest = DatasetManifest(
        dataset="d", source="s", layer="bronze", path="p", rows=1,
        validated=True, ingestion_run_id="r", collected_at="t",
        notes=("a note",),
    )
    manifest.write(tmp_path)
    assert load_all(tmp_path)[0].notes == ("a note",)


def test_unreadable_manifests_do_not_break_status(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("{not json")
    assert load_all(tmp_path) == []


# --------------------------------------------------------------- providers


def test_egx_bff_is_top_priority() -> None:
    assert default_registry().providers[0].name == "egx_bff"
    assert EGXBFFProvider().priority == 0


def test_bff_request_shape_matches_the_frontend() -> None:
    provider = EGXBFFProvider()
    get = provider.request_shape("market-watch", "GET")
    assert get["url"].endswith("/api/bff/egx/market-watch")
    assert get["headers"][BFF_HEADER] == "1"
    post = provider.request_shape("index-since-inception", "POST")
    assert post["headers"]["Content-Type"] == "application/json"


def test_only_confirmed_endpoints_are_listed() -> None:
    endpoints = EGXBFFProvider().endpoints()
    assert len(endpoints) == 18
    assert "index-since-inception" in endpoints
    assert "egx30-weights" in endpoints


def test_provider_does_not_reach_the_network_by_default() -> None:
    health = EGXBFFProvider().health()
    assert health.reachable is Reachability.NOT_ATTEMPTED
    assert "obtained by the operator" in health.detail


def test_provider_returns_no_securities_rather_than_guessing() -> None:
    assert EGXBFFProvider().securities() == ()
