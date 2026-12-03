"""Index daily history.

The schema is shaped by a measured fact about EGX's data rather than by what
an index series ideally looks like.

**EGX publishes 0 for an absent high/low, and 0 is not a price.** Measured
2026-09-20 on the collected datasets:

- CASE30: 1,823 of 6,997 rows (26%) carry ``high = low = 0``, every one of
  them before 2005-05-12. EGX did not publish intraday extremes before then.
- CASE30USD: **all 6,991 rows** carry ``high = low = 0``. The USD series has
  no high/low at any point in its history.

Stored as zero, those rows fail ``high >= close`` — 1,827 of them in CASE30
and every row in CASE30USD. Stored as null, they are what they actually are:
a close and an open that EGX published, and extremes it did not.

So the conversion maps 0 to null *before* validation, and the OHLC
relationships are checked only where both sides are present. That is the
project's ``Value | Unavailable`` rule applied to a column.
"""

from __future__ import annotations

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaError

#: Sentinel EGX uses for an unpublished high or low. Named rather than
#: written as a bare 0 at the call site, because the whole point is that it
#: is a marker and not a measurement.
MISSING_SENTINEL = 0.0

#: Share of rows that may carry an OHLC inconsistency before the dataset is
#: rejected outright.
#:
#: The distinction this encodes is the important one: **a handful of
#: inconsistent rows is the source being imperfect; a large fraction is our
#: pipeline being wrong.** A column-mapping error — reading `open` into
#: `high`, say — would put most rows in violation, and that must fail the
#: build. Four rows in seven thousand must not, because dropping them would
#: put holes in an index series and "fixing" them would be inventing prices.
#:
#: Measured on CASE30 (2026-09-20): 4 of 6,997 rows, 0.057%. Two are
#: one-cent rounding (2005-09-21, 2005-10-31); two are real inconsistencies
#: in EGX's published data (2007-05-17 at 0.006%, 2005-08-25 at 0.19%).
MAX_INCONSISTENT_SHARE = 0.01

#: Value written into ``quality_flag`` for a retained but suspect row.
FLAG_OK = "ok"
FLAG_OHLC = "ohlc_inconsistent"


def _nullable_price(name: str) -> pa.Column:
    return pa.Column(
        pl.Float64,
        nullable=True,
        required=True,
        checks=pa.Check.ge(0.0, ignore_na=True),
        description=f"{name}; null where EGX published no value",
    )


INDEX_DAILY_SCHEMA = pa.DataFrameSchema(
    {
        "index_name": pa.Column(pl.Utf8, nullable=False),
        "trade_date": pa.Column(pl.Date, nullable=False),
        "open": _nullable_price("index open"),
        "high": _nullable_price("intraday high"),
        "low": _nullable_price("intraday low"),
        "close": pa.Column(
            pl.Float64,
            nullable=False,
            checks=pa.Check.gt(0.0),
            description="index close; the one field always published",
        ),
        "change": pa.Column(pl.Float64, nullable=True),
        "change_pct": pa.Column(pl.Float64, nullable=True),
        "source": pa.Column(pl.Utf8, nullable=False),
        "ingestion_run_id": pa.Column(pl.Utf8, nullable=False),
        "quality_flag": pa.Column(
            pl.Utf8,
            nullable=False,
            checks=pa.Check.isin([FLAG_OK, FLAG_OHLC]),
            description="ok, or ohlc_inconsistent where the source contradicts itself",
        ),
    },
    strict=False,
    unique=["index_name", "trade_date"],
    name="index_daily",
)


def flag_ohlc(frame: pl.DataFrame) -> pl.DataFrame:
    """Add ``quality_flag``, marking rows whose OHLC contradicts itself.

    Retained rather than dropped. A gap in an index series is a worse lie
    than a flagged row: downstream code computing returns across a missing
    day would silently span two sessions, whereas a flag can be filtered on
    deliberately.
    """
    inconsistent = (
        (pl.col("high").is_not_null() & pl.col("low").is_not_null()
         & (pl.col("low") > pl.col("high")))
        | (pl.col("high").is_not_null() & (pl.col("close") > pl.col("high")))
        | (pl.col("low").is_not_null() & (pl.col("close") < pl.col("low")))
        | (pl.col("high").is_not_null() & pl.col("open").is_not_null()
           & (pl.col("open") > pl.col("high")))
        | (pl.col("low").is_not_null() & pl.col("open").is_not_null()
           & (pl.col("open") < pl.col("low")))
    )
    return frame.with_columns(
        pl.when(inconsistent).then(pl.lit(FLAG_OHLC)).otherwise(pl.lit(FLAG_OK))
        .alias("quality_flag")
    )


class IndexValidationError(AssertionError):
    """A dataset violated an invariant. Nothing is written."""


def validate_index_daily(frame: pl.DataFrame) -> pl.DataFrame:
    """Validate, or raise with the offending rows named.

    Two classes of problem, treated differently on purpose.

    **Structural problems raise.** A duplicate date, an unsorted series, a
    missing or non-positive close, a wrong dtype: each means this pipeline is
    broken, and a broken pipeline must not write.

    **Source inconsistencies are flagged and retained**, unless they exceed
    ``MAX_INCONSISTENT_SHARE``, at which point they stop looking like source
    noise and start looking like a column-mapping bug — which raises.

    OHLC relationships are checked only where both sides are present, which
    is what makes a null-carrying series checkable at all. Chronology is
    checked per index, because two indexes in one frame interleave by date
    and a global sort check would fail on a correctly ordered file.
    """
    if "quality_flag" not in frame.columns:
        frame = flag_ohlc(frame)
    try:
        validated = INDEX_DAILY_SCHEMA.validate(frame, lazy=True)
    except SchemaError as error:
        raise IndexValidationError(str(error)) from None
    except Exception as error:  # pandera raises SchemaErrors in lazy mode
        raise IndexValidationError(str(error)) from None

    problems: list[str] = []

    flagged = validated.filter(pl.col("quality_flag") == FLAG_OHLC).height
    if validated.height and flagged / validated.height > MAX_INCONSISTENT_SHARE:
        problems.append(
            f"{flagged} of {validated.height} rows "
            f"({flagged / validated.height:.1%}) have inconsistent OHLC, above the "
            f"{MAX_INCONSISTENT_SHARE:.0%} ceiling. At this rate it is a column "
            "mapping error, not source noise"
        )

    for index_name in validated["index_name"].unique().sort():
        subset = validated.filter(pl.col("index_name") == index_name)
        dates = subset["trade_date"].to_list()
        if dates != sorted(dates):
            problems.append(f"{index_name}: trade_date is not chronological")
        if len(set(dates)) != len(dates):
            problems.append(f"{index_name}: duplicate trade_date values")

    if problems:
        raise IndexValidationError(
            "index_daily failed validation: " + "; ".join(problems)
        )
    return validated
