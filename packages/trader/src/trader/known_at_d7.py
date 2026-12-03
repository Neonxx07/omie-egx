"""D7: the day a company-year became public, without the flat 100-day guess (proposed rule).

``trader.combine`` dates a year by EGX's results announcement for that period, else by
fiscal-year end + 100 days (``fallback_100d``). D7 (2026-11-25) found that fallback wrong in two
ways: 12.6% of real December-year announcements came later than 100 days, and most fallback rows
belong to companies whose fiscal year ends in another month (June above all) while Mubasher's row
is labelled 31 December; where its profit could be tied to EGX, the row usually held the year
ending the *following* June, published months after the 100-day date.

This module adds ``known_at_d7`` and ``known_at_source_d7`` beside the existing columns:

1. ``egx_announcement`` rows keep their date;
2. ``egx_profit_match``: a fallback row whose net income equals (2%, EGX's thousands or millions)
   the profit of one of the company's EGX full-year announcements whose year ends within 190
   days of the label and which came after it: dated by that announcement (the earliest);
3. ``own_lag``: a December fiscal-year company: label + the larger of the company's longest
   earlier lag and the market's 97th-percentile lag;
4. ``unknown_fiscal_year``: any other company: no date (``known_at_d7`` null), so the row is
   never used.

Nothing reads these columns until a registered addendum switches a consumer to them.
"""

from __future__ import annotations

from datetime import timedelta

import polars as pl

__all__ = ["MATCH_WINDOW_DAYS", "known_at_d7"]

MATCH_WINDOW_DAYS = 190
_TOLERANCE, _SCALES = 0.02, (1.0, 1e3, 1e6)


def _full_years(announcements: pl.DataFrame) -> pl.DataFrame:
    return (announcements.filter(pl.col("shape") == "results")
            .with_columns(pl.col("announced_at").str.slice(0, 10).str.to_date(strict=False).alias("day"),
                          pl.col("period_end").str.to_date(strict=False).alias("pe"),
                          pl.col("period_start").str.to_date(strict=False).alias("ps"))
            .filter((pl.col("pe") - pl.col("ps")).dt.total_days().is_between(355, 370))
            .select("isin", "pe", "day", "net_profit").drop_nulls(["isin", "pe", "day"]))


def known_at_d7(table: pl.DataFrame, announcements: pl.DataFrame) -> pl.DataFrame:
    """``table``: the combine output (isin, fiscal_year_end, net_income, known_at, known_at_source)."""
    full = _full_years(announcements)
    fy_month = full.group_by("isin").agg(pl.col("pe").dt.month().mode().min().alias("_fy_month"))

    dated = (table.filter(pl.col("known_at_source") == "egx_announcement")
             .with_columns((pl.col("known_at") - pl.col("fiscal_year_end")).dt.total_days().alias("_lag")))
    p97 = int(dated["_lag"].quantile(0.97) or 0) if dated.height else 0
    own = dated.sort("fiscal_year_end").select("isin", "fiscal_year_end", "_lag")

    def same(ni: float | None, np_: float | None) -> bool:
        return ni is not None and np_ is not None and any(
            abs(ni - np_ * s) <= _TOLERANCE * abs(np_ * s) for s in _SCALES)

    fallback = table.filter(pl.col("known_at_source") != "egx_announcement").select("isin", "fiscal_year_end", "net_income")
    matched = (fallback.join(full.filter(pl.col("net_profit").is_not_null()), on="isin")
               .filter(((pl.col("pe") - pl.col("fiscal_year_end")).dt.total_days().abs() <= MATCH_WINDOW_DAYS)
                       & (pl.col("day") > pl.col("fiscal_year_end")))
               .filter(pl.struct("net_income", "net_profit")
                       .map_elements(lambda r: same(r["net_income"], r["net_profit"]), return_dtype=pl.Boolean))
               .group_by("isin", "fiscal_year_end").agg(pl.col("day").min().alias("_matched_day")))

    rows = []
    for r in (table.join(matched, on=["isin", "fiscal_year_end"], how="left")
              .join(fy_month, on="isin", how="left").iter_rows(named=True)):
        if r["known_at_source"] == "egx_announcement":
            day, source = r["known_at"], "egx_announcement"
        elif r["_matched_day"] is not None:
            day, source = r["_matched_day"], "egx_profit_match"
        elif (r["_fy_month"] or 12) == 12:
            earlier = own.filter((pl.col("isin") == r["isin"]) & (pl.col("fiscal_year_end") < r["fiscal_year_end"]))
            lag = max(int(earlier["_lag"].max() or 0) if earlier.height else 0, p97)  # type: ignore[arg-type]
            day, source = r["fiscal_year_end"] + timedelta(days=lag), "own_lag"
        else:
            day, source = None, "unknown_fiscal_year"
        rows.append({"isin": r["isin"], "fiscal_year_end": r["fiscal_year_end"],
                     "known_at_d7": day, "known_at_source_d7": source})
    extra = pl.DataFrame(rows, schema={"isin": pl.String, "fiscal_year_end": pl.Date,
                                       "known_at_d7": pl.Date, "known_at_source_d7": pl.String})
    return table.join(extra, on=["isin", "fiscal_year_end"], how="left")
