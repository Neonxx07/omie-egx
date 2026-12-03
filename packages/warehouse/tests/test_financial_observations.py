"""Landing financial observations in the warehouse: silver shape and guards.

Uses a temporary warehouse root, so nothing here touches collected data.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from egxdata.providers.financials import (
    ConsolidationBasis,
    FinancialObservation,
    PeriodType,
    ValuePresence,
)
from warehouse.financial_observations import (
    COLUMNS,
    ObservationValidationError,
    observations_to_frame,
    write_bronze,
    write_raw,
    write_silver,
)
from warehouse.layout import Warehouse

WHEN = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)


def observation(**kwargs: object) -> FinancialObservation:
    base: dict[str, object] = dict(
        canonical_symbol="COMI",
        isin="EGS60121C018",
        provider="mubasher",
        provider_symbol="COMI",
        period_label="Second Quarter",
        period_year="2025",
        period_type=PeriodType.QUARTER_END,
        period_end=date(2025, 6, 30),
        period_start=None,
        period_bounds_note="derived end; start unknown",
        statement_type="Balance Sheet",
        field_label="Total Assets",
        value=1.0e9,
        presence=ValuePresence.REPORTED,
        consolidation=ConsolidationBasis.UNKNOWN,
        currency="Egyptian Pound(EGP)",
        unit_scale=None,
        unit_scale_reason="source states no unit",
        source_url="https://example.invalid/x",
        source_reference="periods[0].sections[0].records[0].values['2025']",
        retrieved_at=WHEN,
    )
    base.update(kwargs)
    return FinancialObservation(**base)  # type: ignore[arg-type]


def test_frame_has_the_fixed_column_order() -> None:
    frame = observations_to_frame([observation()])
    assert frame.columns == list(COLUMNS)
    assert frame.height == 1


def test_period_dates_are_dates_not_strings() -> None:
    frame = observations_to_frame([observation()])
    assert frame.schema["period_end"] == pl.Date
    assert frame.schema["period_start"] == pl.Date
    assert frame["period_end"][0] == date(2025, 6, 30)
    assert frame["period_start"][0] is None


def test_unit_scale_survives_as_null_rather_than_becoming_one() -> None:
    frame = observations_to_frame([observation()])
    assert frame["unit_scale"][0] is None
    assert "no unit" in frame["unit_scale_reason"][0]


def test_a_zero_value_round_trips_as_zero_not_null() -> None:
    frame = observations_to_frame([observation(value=0.0)])
    assert frame["value"][0] == 0.0
    assert frame["value"][0] is not None
    assert frame["presence"][0] == "reported"


def test_a_null_in_source_row_is_distinguishable_from_a_zero_row() -> None:
    frame = observations_to_frame(
        [
            observation(value=0.0, field_label="A"),
            observation(value=None, presence=ValuePresence.NULL_IN_SOURCE, field_label="B"),
        ]
    )
    rows = {r["field_label"]: r for r in frame.to_dicts()}
    assert rows["A"]["value"] == 0.0 and rows["A"]["presence"] == "reported"
    assert rows["B"]["value"] is None and rows["B"]["presence"] == "null_in_source"


def test_duplicate_observations_are_refused() -> None:
    with pytest.raises(ObservationValidationError, match="duplicate"):
        observations_to_frame([observation(), observation()])


def test_two_providers_cannot_share_one_silver_file() -> None:
    with pytest.raises(ObservationValidationError, match="one provider"):
        observations_to_frame(
            [observation(), observation(provider="other", field_label="Total Liabilities")]
        )


def test_zero_observations_are_refused() -> None:
    with pytest.raises(ObservationValidationError, match="zero observations"):
        observations_to_frame([])


def test_silver_round_trips_through_parquet(tmp_path: Path) -> None:
    warehouse = Warehouse(root=tmp_path)
    warehouse.ensure()
    report = write_silver(warehouse, "mubasher", "COMI", [observation()])
    assert report.path.exists()
    assert "provider=mubasher" in str(report.path)

    back = pl.read_parquet(report.path)
    assert back.columns == list(COLUMNS)
    assert back["value"][0] == 1.0e9
    assert back["unit_scale"][0] is None
    assert back["isin"][0] == "EGS60121C018"


def test_raw_is_keyed_by_content_digest(tmp_path: Path) -> None:
    warehouse = Warehouse(root=tmp_path)
    warehouse.ensure()
    first = write_raw(warehouse, "mubasher", "COMI", "<html>a</html>", {"url": "u"})
    again = write_raw(warehouse, "mubasher", "COMI", "<html>a</html>", {"url": "u"})
    changed = write_raw(warehouse, "mubasher", "COMI", "<html>b</html>", {"url": "u"})
    assert first.path == again.path, "an unchanged page must not accumulate copies"
    assert changed.path != first.path


def test_raw_request_metadata_records_that_no_login_was_used(tmp_path: Path) -> None:
    import json

    warehouse = Warehouse(root=tmp_path)
    warehouse.ensure()
    report = write_raw(
        warehouse, "mubasher", "COMI", "<html/>",
        {"url": "u", "http_status": 200, "authenticated": False},
    )
    meta = json.loads(report.path.with_suffix(".request.json").read_text())
    assert meta["authenticated"] is False
    assert "sha256" in meta


def test_bronze_keeps_the_provider_object_unaltered(tmp_path: Path) -> None:
    import json

    warehouse = Warehouse(root=tmp_path)
    warehouse.ensure()
    obj = {"currency": "Egyptian Pound(EGP)", "periods": [{"label": "Second Quarter"}]}
    report = write_bronze(warehouse, "mubasher", "COMI", obj, "raw/x.html")
    stored = json.loads(report.path.read_text())
    assert stored["object"] == obj
    assert stored["raw_record_reference"] == "raw/x.html"


def test_silver_holds_no_derived_column() -> None:
    """Ratios, margins and growth belong in gold. A derived column here would
    be computed from values whose scale is unknown."""
    derived = {"margin", "growth", "ratio", "yoy", "normalised_value", "value_egp"}
    assert not derived & set(COLUMNS)
