"""One daily price table for the forward journal: Mubasher history, then EGX end of day.

Why this exists: the situations (C2) need years of adjusted history, which only the
Mubasher load has, and every new session, which only the nightly EGX market-watch has
(D1, ADR 0057). The two are joined here, without look-ahead and without a guessed price:

* **Junction.** Mubasher rows are used up to the latest session on which, for at least
  95% of the stocks in both, the two closes agree within 0.01% (a Mubasher load taken
  before a session's close fails this and is not used). EGX rows follow it.
* **Splits and bonus shares.** EGX lowers a stock's previous close on its ex-date. When
  the previous close a row names is the stock's previous row in the table and differs
  from that row's close by 5% or more, every earlier price of the stock is divided by
  the factor (as Mubasher's own history is). Smaller differences (cash dividends, ETF
  reference prices) are not applied: the history is split-adjusted, not dividend-adjusted.
* **Unverifiable adjustment.** If the previous close is dated on a session the table does
  not hold (a missed capture) and differs by 5% or more, the stock is quarantined from
  that session for 60 sessions instead of being adjusted by a guess.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

import polars as pl

__all__ = ["ADJUST_MIN", "AGREE", "Joined", "QUARANTINE_SESSIONS", "join_daily"]

AGREE = 0.0001                  # closes agree within 0.01%
AGREE_SHARE = 0.95
ADJUST_MIN = 0.05               # a factor this far from 1 is a split / bonus / rights issue
QUARANTINE_SESSIONS = 60
COLUMNS = ("isin", "ticker", "trade_date", "high", "low", "close", "turnover", "market_cap")


@dataclass
class Joined:
    daily: pl.DataFrame
    junction: date | None
    adjustments: list[tuple[str, date, float]] = field(default_factory=list)
    quarantined: dict[str, frozenset[date]] = field(default_factory=dict)


def _junction(mub: pl.DataFrame, eod: pl.DataFrame) -> date | None:
    both = mub.join(eod.select("isin", "trade_date", pl.col("close").alias("close_e")),
                    on=["isin", "trade_date"])
    if both.is_empty():
        return None
    agree = (both.with_columns(((pl.col("close") / pl.col("close_e") - 1.0).abs() <= AGREE).alias("ok"))
             .group_by("trade_date").agg(pl.col("ok").mean().alias("share"), pl.len().alias("n"))
             .filter((pl.col("share") >= AGREE_SHARE) & (pl.col("n") >= 20)))
    return agree["trade_date"].max() if not agree.is_empty() else None  # type: ignore[return-value]


def join_daily(mub: pl.DataFrame, eod: pl.DataFrame,
               quarantined: Mapping[str, frozenset[date]] | None = None) -> Joined:
    """``mub``: Mubasher daily rows; ``eod``: ``warehouse.eod`` rows (traded ones are used)."""
    eod_rows = (eod.filter(pl.col("traded"))
                .select("isin", "ticker", pl.col("session").alias("trade_date"), "high", "low", "close",
                        pl.col("value").alias("turnover"), "market_cap", "prev_close", "prev_close_date"))
    mub = mub.select(COLUMNS)
    junction = _junction(mub, eod_rows)
    if junction is None:
        return Joined(mub.sort(["isin", "trade_date"]), None, [], dict(quarantined or {}))

    head = mub.filter(pl.col("trade_date") <= junction)
    tail = eod_rows.filter(pl.col("trade_date") > junction)
    market = sorted(set(head["trade_date"].to_list()) | set(tail["trade_date"].to_list()))
    position = {day: i for i, day in enumerate(market)}

    rows: dict[str, list[dict[str, object]]] = {}
    for row in head.iter_rows(named=True):
        rows.setdefault(row["isin"], []).append(dict(row))
    for isin in rows:
        rows[isin].sort(key=lambda r: r["trade_date"])  # type: ignore[arg-type,return-value]

    adjustments: list[tuple[str, date, float]] = []
    quarantine: dict[str, set[date]] = {k: set(v) for k, v in (quarantined or {}).items()}
    for row in tail.sort(["isin", "trade_date"]).iter_rows(named=True):
        isin, day = row["isin"], row["trade_date"]
        series = rows.setdefault(isin, [])
        previous = series[-1] if series else None
        prev_close, prev_day = row.pop("prev_close"), row.pop("prev_close_date")
        if previous is not None and prev_close:
            factor = float(previous["close"]) / float(prev_close)  # type: ignore[arg-type]
            if abs(factor - 1.0) >= ADJUST_MIN:
                if previous["trade_date"] == prev_day:
                    for earlier in series:
                        for name in ("high", "low", "close"):
                            if earlier[name] is not None:
                                earlier[name] = float(earlier[name]) / factor  # type: ignore[arg-type]
                    adjustments.append((isin, day, factor))
                else:
                    start = position[day]
                    quarantine.setdefault(isin, set()).update(
                        market[start:start + QUARANTINE_SESSIONS])
        series.append(row)

    flat = [r for series in rows.values() for r in series]
    daily = pl.DataFrame(flat, schema={"isin": pl.Utf8, "ticker": pl.Utf8, "trade_date": pl.Date,
                                       "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
                                       "turnover": pl.Float64, "market_cap": pl.Float64})
    return Joined(daily.sort(["isin", "trade_date"]), junction, adjustments,
                  {k: frozenset(v) for k, v in quarantine.items()})
