"""trader.eod_join on made-up rows: junction, split factor, unverifiable adjustment."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from trader.eod_join import QUARANTINE_SESSIONS, join_daily

D0 = date(2026, 10, 1)


def mub_rows(isins: list[str], days: int, close: float = 10.0) -> pl.DataFrame:
    rows = [{"isin": i, "ticker": i[-4:], "trade_date": D0 + timedelta(days=d), "high": close, "low": close,
             "close": close, "turnover": 1e6, "market_cap": 1e9} for i in isins for d in range(days)]
    return pl.DataFrame(rows)


def eod_row(isin: str, day: int, close: float, prev: float, prev_day: int, traded: bool = True) -> dict[str, object]:
    return {"isin": isin, "ticker": isin[-4:], "session": D0 + timedelta(days=day), "high": close, "low": close,
            "close": close, "value": 1e6, "market_cap": 1e9, "prev_close": prev,
            "prev_close_date": D0 + timedelta(days=prev_day), "traded": traded}


ISINS = [f"EGS{n:05d}C011" for n in range(25)]


def test_the_junction_is_the_last_session_both_sources_agree_on() -> None:
    mub = mub_rows(ISINS, 5)                                    # days 0..4
    # Day 4 in Mubasher is a pre-close load: EGX's final close differs for every stock.
    eod = pl.DataFrame([eod_row(i, 3, 10.0, 10.0, 2) for i in ISINS]
                       + [eod_row(i, 4, 10.5, 10.0, 3) for i in ISINS])
    joined = join_daily(mub, eod)
    assert joined.junction == D0 + timedelta(days=3)
    day4 = joined.daily.filter(pl.col("trade_date") == D0 + timedelta(days=4))
    assert day4["close"].to_list() == [10.5] * len(ISINS), "EGX's final close replaces the early load"


def test_a_split_on_egx_adjusts_all_earlier_prices() -> None:
    mub = mub_rows(ISINS, 4)
    eod = pl.DataFrame([eod_row(i, 3, 10.0, 10.0, 2) for i in ISINS]
                       + [eod_row(ISINS[0], 4, 5.1, 5.0, 3)]          # 2-for-1: EGX halves the previous close
                       + [eod_row(i, 4, 10.0, 10.0, 3) for i in ISINS[1:]])
    joined = join_daily(mub, eod)
    first = joined.daily.filter(pl.col("isin") == ISINS[0]).sort("trade_date")["close"].to_list()
    assert first == [5.0, 5.0, 5.0, 5.0, 5.1]
    assert joined.adjustments == [(ISINS[0], D0 + timedelta(days=4), 2.0)]


def test_a_small_reference_change_is_not_treated_as_a_split() -> None:
    mub = mub_rows(ISINS, 4)
    eod = pl.DataFrame([eod_row(i, 3, 10.0, 10.0, 2) for i in ISINS]
                       + [eod_row(i, 4, 9.9, 9.8, 3) for i in ISINS])   # a 2% cash dividend
    joined = join_daily(mub, eod)
    assert joined.adjustments == [] and not joined.quarantined


def test_an_adjustment_across_a_missed_session_quarantines_instead_of_guessing() -> None:
    mub = mub_rows(ISINS, 4)
    eod = pl.DataFrame([eod_row(i, 3, 10.0, 10.0, 2) for i in ISINS]
                       + [eod_row(ISINS[0], 5, 5.0, 5.0, 4)]          # day 4 was not captured
                       + [eod_row(i, 5, 10.0, 10.0, 4) for i in ISINS[1:]])
    joined = join_daily(mub, eod)
    assert joined.adjustments == []
    assert D0 + timedelta(days=5) in joined.quarantined[ISINS[0]]
    assert len(joined.quarantined[ISINS[0]]) <= QUARANTINE_SESSIONS
    assert joined.daily.filter(pl.col("isin") == ISINS[0])["close"].to_list()[:3] == [10.0] * 3


def test_untraded_rows_are_not_prices() -> None:
    mub = mub_rows(ISINS, 4)
    eod = pl.DataFrame([eod_row(i, 3, 10.0, 10.0, 2) for i in ISINS]
                       + [eod_row(ISINS[0], 4, 10.0, 10.0, 3, traded=False)])
    joined = join_daily(mub, eod)
    assert D0 + timedelta(days=4) not in joined.daily.filter(pl.col("isin") == ISINS[0])["trade_date"].to_list()
