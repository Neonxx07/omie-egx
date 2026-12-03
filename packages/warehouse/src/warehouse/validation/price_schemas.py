"""Daily security prices.

Keyed on ``(isin, trade_date)``. ISIN rather than symbol is deliberate: a
symbol is a provider's name for a security and changes, while the identity
does not. `egxdata.symbols` carries the same rule for the same reason.

OHLC is nullable throughout except ``close``. EGX's own price-volume endpoint
publishes close and volume without intraday extremes for some series, and the
brief is explicit: do not fabricate OHLC where the source gives close and
volume only.
"""

from __future__ import annotations

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaError

#: ISO 6166: two-letter country code, nine alphanumerics, one check digit.
ISIN_PATTERN = r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$"

#: What a stored price is. ``raw_unadjusted`` is what traded; ``adjusted`` is
#: derived from raw plus a stored corporate-action set, never fetched.
PRICE_BASES = frozenset({"raw_unadjusted", "adjusted"})

DAILY_PRICES_SCHEMA = pa.DataFrameSchema(
    {
        "isin": pa.Column(
            pl.Utf8, nullable=False, checks=pa.Check.str_matches(ISIN_PATTERN)
        ),
        "trade_date": pa.Column(pl.Date, nullable=False),
        "open": pa.Column(pl.Float64, nullable=True, checks=pa.Check.gt(0.0, ignore_na=True)),
        "high": pa.Column(pl.Float64, nullable=True, checks=pa.Check.gt(0.0, ignore_na=True)),
        "low": pa.Column(pl.Float64, nullable=True, checks=pa.Check.gt(0.0, ignore_na=True)),
        "close": pa.Column(pl.Float64, nullable=False, checks=pa.Check.gt(0.0)),
        "volume": pa.Column(pl.Float64, nullable=True, checks=pa.Check.ge(0.0, ignore_na=True)),
        "value": pa.Column(pl.Float64, nullable=True, checks=pa.Check.ge(0.0, ignore_na=True)),
        "trades": pa.Column(pl.Float64, nullable=True, checks=pa.Check.ge(0.0, ignore_na=True)),
        # Required, not a note in a document (ADR 0045): a raw series consumed
        # as returns turns every bonus issue into a fake crash.
        "price_basis": pa.Column(
            pl.Utf8, nullable=False,
            checks=pa.Check.isin(sorted(PRICE_BASES)),
        ),
        # Nine EGX securities are quoted in US dollars. A price without its
        # currency is a number, not a price.
        "currency": pa.Column(pl.Utf8, nullable=True, checks=pa.Check.isin(["EGP", "USD"])),
        "source": pa.Column(pl.Utf8, nullable=False),
        "ingestion_run_id": pa.Column(pl.Utf8, nullable=False),
    },
    strict=False,
    unique=["isin", "trade_date"],
    name="daily_prices",
)


class PriceValidationError(AssertionError):
    """A price dataset violated an invariant. Nothing is written."""


def validate_daily_prices(frame: pl.DataFrame) -> pl.DataFrame:
    """Validate, or raise naming the violated relationship.

    As with indexes, the OHLC relationships hold only where both sides are
    present -- a close-and-volume-only series is legitimate here, and a
    validator that demanded a high would reject good data.
    """
    try:
        validated = DAILY_PRICES_SCHEMA.validate(frame, lazy=True)
    except SchemaError as error:
        raise PriceValidationError(str(error)) from None
    except Exception as error:
        raise PriceValidationError(str(error)) from None

    problems: list[str] = []
    both = validated.filter(pl.col("high").is_not_null() & pl.col("low").is_not_null())
    if (bad := both.filter(pl.col("low") > pl.col("high"))).height:
        problems.append(f"{bad.height} rows with low > high")
    hi = validated.filter(pl.col("high").is_not_null())
    if (bad := hi.filter(pl.col("close") > pl.col("high"))).height:
        problems.append(f"{bad.height} rows with close > high")
    lo = validated.filter(pl.col("low").is_not_null())
    if (bad := lo.filter(pl.col("close") < pl.col("low"))).height:
        problems.append(f"{bad.height} rows with close < low")

    if problems:
        raise PriceValidationError(
            "daily_prices failed validation: " + "; ".join(problems)
        )
    return validated
