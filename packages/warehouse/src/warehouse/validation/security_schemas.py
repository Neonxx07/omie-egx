"""Security observations and the latest-per-ISIN view.

Keyed on ISIN, for the reason `price_schemas` gives: a ticker is a provider's
name for a security, and it changes.
"""

from __future__ import annotations

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaError

from warehouse.validation.price_schemas import ISIN_PATTERN

_COMMON = {
    "isin": pa.Column(pl.Utf8, nullable=False, checks=pa.Check.str_matches(ISIN_PATTERN)),
    "security_type": pa.Column(
        pl.Utf8, nullable=True, checks=pa.Check.isin(["equity", "bond"])
    ),
    "currency": pa.Column(pl.Utf8, nullable=True, checks=pa.Check.isin(["EGP", "USD"])),
    "source": pa.Column(pl.Utf8, nullable=False),
    "ingestion_run_id": pa.Column(pl.Utf8, nullable=False),
}

SECURITY_OBSERVATIONS_SCHEMA = pa.DataFrameSchema(
    {**_COMMON, "observed_session": pa.Column(pl.Date, nullable=False)},
    strict=False,
    unique=["isin", "observed_session"],
    name="security_observations",
)

SECURITIES_SCHEMA = pa.DataFrameSchema(
    {
        **_COMMON,
        "first_observed_session": pa.Column(pl.Date, nullable=False),
        "last_observed_session": pa.Column(pl.Date, nullable=False),
    },
    strict=False,
    unique=["isin"],
    name="securities",
)


class SecurityValidationError(AssertionError):
    """A securities dataset violated an invariant. Nothing is written."""


def _validate(schema: pa.DataFrameSchema, frame: pl.DataFrame) -> pl.DataFrame:
    try:
        return schema.validate(frame, lazy=True)
    except SchemaError as error:
        raise SecurityValidationError(str(error)) from None
    except Exception as error:
        raise SecurityValidationError(str(error)) from None


def validate_security_observations(frame: pl.DataFrame) -> pl.DataFrame:
    return _validate(SECURITY_OBSERVATIONS_SCHEMA, frame)


def validate_securities(frame: pl.DataFrame) -> pl.DataFrame:
    validated = _validate(SECURITIES_SCHEMA, frame)
    bad = validated.filter(pl.col("first_observed_session") > pl.col("last_observed_session"))
    if bad.height:
        raise SecurityValidationError(
            f"{bad.height} securities first observed after they were last observed"
        )
    return validated
