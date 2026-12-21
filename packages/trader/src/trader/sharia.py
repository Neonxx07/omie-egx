"""Is a stock in EGX's own Shariah index on a given day? A fact OMIE knows, not a signal.

Why EGX's list and not a ratio screen of our own: EGX publishes the membership itself in
market-watch (field ``shariah``), so OMIE repeats the exchange's answer instead of
inventing thresholds. EGX sends ``Y`` for members and leaves the field empty for every
other security; it never sends ``N`` (checked on the 2026-12-20 snapshot: 34 ``Y``, 195
empty). So a stock EGX listed that session without the flag is not in the index; a stock
EGX did not list that session has no answer.

The index is EGX's own screen. It is not a religious ruling, and the wording says so.
"""

from __future__ import annotations

from datetime import date

import polars as pl

__all__ = ["SOURCE", "sharia_line", "sharia_status"]

SOURCE = "EGX market-watch, Shariah index flag"


def sharia_status(observations: pl.DataFrame, isin: str, as_of: date) -> tuple[bool | None, date | None]:
    """(member?, session read) from the latest session on or before ``as_of`` that lists the stock.

    ``observations`` is ``silver/securities/observations.parquet``. (None, None) when EGX
    did not list the stock on or before that day.
    """
    rows = (observations.filter((pl.col("isin") == isin) & (pl.col("observed_session") <= as_of))
            .sort("observed_session"))
    if rows.is_empty():
        return None, None
    last = rows.row(-1, named=True)
    return bool(last["in_shariah"]), last["observed_session"]


def sharia_line(observations: pl.DataFrame, isin: str, as_of: date) -> str:
    """One plain line for a dossier or card."""
    member, session = sharia_status(observations, isin, as_of)
    if member is None:
        return "Sharia: no answer (EGX did not list this stock on or before that day)"
    where = "in" if member else "not in"
    return f"Sharia: {where} EGX's Shariah index ({SOURCE}, session {session}; EGX's screen, not a ruling)"
