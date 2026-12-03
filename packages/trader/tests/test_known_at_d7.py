"""D7 known_at rule: each of the four sources, on made-up rows."""

from __future__ import annotations

from datetime import date

import polars as pl

from trader.known_at_d7 import known_at_d7


def _ann(isin: str, start: str, end: str, day: str, profit: float) -> dict[str, object]:
    return {"isin": isin, "shape": "results", "period_start": start, "period_end": end,
            "announced_at": f"{day}T10:00:00", "net_profit": profit}


def test_four_sources() -> None:
    table = pl.DataFrame({
        "isin": ["DEC", "DEC", "JUN", "JUN2"],
        "fiscal_year_end": [date(2022, 12, 31), date(2023, 12, 31), date(2023, 12, 31), date(2023, 12, 31)],
        "net_income": [5.0, 6.0, 7_000_000.0, 9.0],
        "known_at": [date(2023, 5, 1), date(2024, 4, 10), date(2024, 4, 9), date(2024, 4, 9)],
        "known_at_source": ["egx_announcement", "fallback_100d", "fallback_100d", "fallback_100d"],
    })
    announcements = pl.DataFrame([
        _ann("DEC", "2022-01-01", "2022-12-31", "2023-05-01", 5.0),
        # JUN: fiscal year ends June; the December-labelled row is the year to June 2024 (profit in thousands)
        _ann("JUN", "2023-07-01", "2024-06-30", "2024-10-08", 7_000.0),
        _ann("JUN2", "2022-07-01", "2023-06-30", "2023-09-20", 1.0),
    ])
    out = known_at_d7(table, announcements).sort("isin", "fiscal_year_end")
    got = {(r["isin"], r["fiscal_year_end"].year): (r["known_at_d7"], r["known_at_source_d7"])
           for r in out.iter_rows(named=True)}
    assert got[("DEC", 2022)] == (date(2023, 5, 1), "egx_announcement")
    # December company without a date: label + max(own earlier lag 121 days, market p97 = 121 here)
    assert got[("DEC", 2023)] == (date(2024, 4, 30), "own_lag")
    assert got[("JUN", 2023)] == (date(2024, 10, 8), "egx_profit_match")
    assert got[("JUN2", 2023)] == (None, "unknown_fiscal_year")
    assert out["known_at"].to_list() == table.sort("isin", "fiscal_year_end")["known_at"].to_list()  # untouched
