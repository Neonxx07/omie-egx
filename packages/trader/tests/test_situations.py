"""The registered card situations (trader.situations) — SYNTHETIC data (test-only)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import polars as pl
import pytest

from trader.situations import (
    divergence,
    in_pool,
    price_features,
    profit_levels,
    situations,
    swings,
    ultimate_rsi,
    wilder_rsi,
)

FUND_SCHEMA = {
    "isin": pl.Utf8,
    "fiscal_year_end": pl.Date,
    "known_at": pl.Date,
    "known_at_source": pl.Utf8,
    "net_income": pl.Float64,
    "cfo": pl.Float64,
    "total_assets": pl.Float64,
    "total_equity": pl.Float64,
}

DAILY_SCHEMA = {
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "turnover": pl.Float64,
    "market_cap": pl.Float64,
}

DAYS_SCHEMA = {"isin": pl.Utf8, "trade_date": pl.Date}

START = date(2023, 9, 1)


def _sessions(count: int) -> list[date]:
    return [START + timedelta(days=i) for i in range(count)]


def _bar(isin: str, day: date, close: float, *, turnover: float = 5_000_000.0,
         market_cap: float = 1_000_000_000.0) -> dict[str, Any]:
    return {
        "isin": isin, "trade_date": day, "high": close, "low": close, "close": close,
        "turnover": turnover, "market_cap": market_cap,
    }


def _fund(
    isin: str,
    fiscal_year_end: date,
    known_at: date,
    net_income: float,
    *,
    source: str = "egx_announcement",
) -> dict[str, Any]:
    return {
        "isin": isin, "fiscal_year_end": fiscal_year_end, "known_at": known_at,
        "known_at_source": source, "net_income": net_income, "cfo": 120.0,
        "total_assets": 1_000.0, "total_equity": 500.0,
    }


# ---------------------------------------------------------------- test 1


def test_wilder_rsi_starts_at_the_length_reaches_100_and_is_50_when_flat() -> None:
    rising = wilder_rsi([float(value) for value in range(20)])
    assert rising[:14] == [None] * 14
    assert rising[14] == 100.0
    assert rising[-1] == 100.0

    flat = wilder_rsi([5.0] * 20)
    assert flat[:14] == [None] * 14
    assert all(value == 50.0 for value in flat[14:])

    # Hand-checked: 8 gains and 6 losses in the seed window -> 100 * 8 / 14.
    hand = wilder_rsi([10, 11, 10, 11, 12, 13, 12, 11, 12, 13, 14, 15, 14, 13, 12])
    assert hand[:14] == [None] * 14
    assert hand[14] == pytest.approx(400.0 / 7.0)


# ---------------------------------------------------------------- test 2


def test_ultimate_rsi_is_100_on_a_series_that_keeps_making_new_highs() -> None:
    closes = [100.0 + value for value in range(100)]
    ursi, signal = ultimate_rsi(closes)
    assert len(ursi) == len(signal) == 100
    assert all(value is None for value in ursi[:59])
    assert all(value is None for value in signal[:59])
    assert all(value == 100.0 for value in ursi[59:])
    assert all(value == 100.0 for value in signal[59:])


# ---------------------------------------------------------------- test 3


def test_swings_find_the_bottom_of_a_v_and_ignore_the_ends() -> None:
    v_shape = [20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19]
    assert swings(v_shape) == ([10], [])

    # The lowest close sits at index 3: only three sessions to its left, so no swing.
    edge = [10, 9, 8, 7, 8, 9, 10, 11, 12, 13, 14, 15]
    assert swings(edge) == ([], [])


# ---------------------------------------------------------------- test 4


def _two_lows() -> list[float]:
    """Two swing lows: 20 at index 20, then the lower 18 at index 60 with a higher RSI."""
    closes = [30 - 0.5 * i for i in range(21)]
    closes += [20 + 1.0 * i for i in range(1, 21)]
    closes += [40 - 1.1 * i for i in range(1, 21)]
    closes += [18 + 0.5 * i for i in range(1, 11)]
    return closes


def _two_lows_sixty_one_apart() -> list[float]:
    """The same lower low, but 61 sessions after the first: outside the registered gap."""
    closes = [15 - 0.25 * i for i in range(21)]
    closes += [10 + 1.0 * i for i in range(1, 31)]
    closes += [40 - (31 / 30) * i for i in range(1, 32)]
    closes += [8.0 + 0.5 * i for i in range(1, 7)]
    return closes


def test_divergence_is_bull_five_sessions_after_the_second_low_and_never_before() -> None:
    closes = _two_lows()
    rsi = wilder_rsi(closes)
    lows, _ = swings(closes)
    assert lows == [20, 60]
    assert closes[60] < closes[20]
    assert rsi[20] is not None and rsi[60] is not None and rsi[60] > rsi[20]

    levels = divergence(closes, rsi)
    assert [i for i, level in enumerate(levels) if level == "bull"] == [65]
    assert all(level is None for level in levels[:65])


def test_divergence_is_bear_on_the_mirror_image() -> None:
    closes = [80 - value for value in _two_lows()]
    rsi = wilder_rsi(closes)
    _, highs = swings(closes)
    assert highs == [20, 60]
    assert closes[60] > closes[20]
    assert rsi[20] is not None and rsi[60] is not None and rsi[60] < rsi[20]

    levels = divergence(closes, rsi)
    assert [i for i, level in enumerate(levels) if level == "bear"] == [65]


def test_divergence_is_not_registered_when_the_swings_are_61_sessions_apart() -> None:
    closes = _two_lows_sixty_one_apart()
    rsi = wilder_rsi(closes)
    lows, _ = swings(closes)
    assert lows == [20, 81]
    assert lows[1] - lows[0] == 61
    # Everything except the gap holds: lower close and higher RSI at the later low.
    assert closes[81] < closes[20]
    assert rsi[20] is not None and rsi[81] is not None and rsi[81] > rsi[20]
    assert divergence(closes, rsi) == [None] * len(closes)


# ---------------------------------------------------------------- test 5


def test_price_features_need_their_history_and_label_trend_stretch_and_volume() -> None:
    sessions = _sessions(250)
    rows: list[dict[str, Any]] = []
    for i, day in enumerate(sessions):
        rows.append(_bar("TREND", day, 10.0 + 0.01 * i))
        rows.append(_bar("HIGH", day, 13.0 if i == 249 else 10.0))
        rows.append(_bar("LOW", day, 7.0 if i == 249 else 10.0))
        rows.append(_bar("FLAT", day, 10.0))
        rows.append(_bar("VOL", day, 10.0, turnover=4_000_000.0 if i >= 230 else 1_000_000.0))
    frame = price_features(pl.DataFrame(rows, schema=DAILY_SCHEMA))

    trend = frame.filter(pl.col("isin") == "TREND").sort("trade_date")["trend"].to_list()
    assert trend[198] is None
    assert trend[199] == "above"

    stretch = {isin: frame.filter(pl.col("isin") == isin).row(-1, named=True)["stretch"]
               for isin in ("HIGH", "LOW", "FLAT")}
    assert stretch == {"HIGH": "high", "LOW": "low", "FLAT": "normal"}

    volume = frame.filter(pl.col("isin") == "VOL").sort("trade_date")["volume"].to_list()
    assert volume[248] is None          # 249 sessions: one short of the long window
    assert volume[249] == "spike"


# ---------------------------------------------------------------- test 6


def test_profit_levels_use_only_the_years_known_on_the_day() -> None:
    fund = pl.DataFrame(
        [
            _fund("UP", date(2021, 12, 31), date(2022, 3, 1), 100.0),
            _fund("UP", date(2022, 12, 31), date(2023, 3, 1), 150.0),
            _fund("DOWN", date(2021, 12, 31), date(2022, 3, 1), 200.0),
            _fund("DOWN", date(2022, 12, 31), date(2023, 3, 1), 180.0),
            _fund("TURN_UP", date(2021, 12, 31), date(2022, 3, 1), -50.0),
            _fund("TURN_UP", date(2022, 12, 31), date(2023, 3, 1), 30.0),
            _fund("TURN_DOWN", date(2021, 12, 31), date(2022, 3, 1), 50.0),
            _fund("TURN_DOWN", date(2022, 12, 31), date(2023, 3, 1), -10.0),
            _fund("ONE_YEAR", date(2022, 12, 31), date(2023, 3, 1), 100.0),
            # The 2023 fallback row is knowable only at 2023-12-31 + 120 days = 2024-04-29.
            _fund("FALLBACK", date(2021, 12, 31), date(2022, 3, 1), 50.0),
            _fund("FALLBACK", date(2022, 12, 31), date(2023, 3, 1), 100.0),
            _fund("FALLBACK", date(2023, 12, 31), date(2024, 4, 1), 40.0, source="fallback_100d"),
        ],
        schema=FUND_SCHEMA,
    )
    days = pl.DataFrame(
        [
            {"isin": "UP", "trade_date": date(2023, 6, 1)},
            {"isin": "DOWN", "trade_date": date(2023, 6, 1)},
            {"isin": "TURN_UP", "trade_date": date(2023, 6, 1)},
            {"isin": "TURN_DOWN", "trade_date": date(2023, 6, 1)},
            {"isin": "ONE_YEAR", "trade_date": date(2023, 6, 1)},
            {"isin": "FALLBACK", "trade_date": date(2024, 4, 1)},
            {"isin": "FALLBACK", "trade_date": date(2024, 4, 30)},
        ],
        schema=DAYS_SCHEMA,
    )
    levels = profit_levels(fund, days).sort(["isin", "trade_date"])

    found = {(row["isin"], row["trade_date"]): row["profit"] for row in levels.iter_rows(named=True)}
    assert found[("UP", date(2023, 6, 1))] == "up"
    assert found[("DOWN", date(2023, 6, 1))] == "down"
    assert found[("TURN_UP", date(2023, 6, 1))] == "turned_up"
    assert found[("TURN_DOWN", date(2023, 6, 1))] == "turned_down"
    assert found[("ONE_YEAR", date(2023, 6, 1))] is None
    # Before 2024-04-29 the fallback year is not used; after it, the lower 2023 result is.
    assert found[("FALLBACK", date(2024, 4, 1))] == "up"
    assert found[("FALLBACK", date(2024, 4, 30))] == "down"


# ---------------------------------------------------------------- test 7


def test_in_pool_keeps_only_liquid_non_financial_unquarantined_stocks() -> None:
    sessions = _sessions(60)
    rows: list[dict[str, Any]] = []
    for day in sessions:
        rows.append(_bar("LIQUID", day, 10.0))
        rows.append(_bar("BANK", day, 10.0))
        rows.append(_bar("LOW_TURNOVER", day, 10.0, turnover=500_000.0))
        rows.append(_bar("QUARANTINED", day, 10.0))
        rows.append(_bar("NO_SECTOR", day, 10.0))
    for day in sessions[1:]:
        rows.append(_bar("SHORT", day, 10.0))

    pool = in_pool(
        pl.DataFrame(rows, schema=DAILY_SCHEMA),
        {
            "LIQUID": "Industrials",
            "BANK": "Banks",
            "LOW_TURNOVER": "Industrials",
            "QUARANTINED": "Industrials",
            "SHORT": "Industrials",
        },
        {"QUARANTINED": frozenset({sessions[-1]})},
    )
    last = pool.filter(pl.col("trade_date") == sessions[-1])
    flags = {row["isin"]: row["pool"] for row in last.iter_rows(named=True)}
    assert flags == {
        "LIQUID": True,
        "BANK": False,
        "LOW_TURNOVER": False,
        "QUARANTINED": False,
        "NO_SECTOR": False,
        "SHORT": False,
    }


# ---------------------------------------------------------------- test 8


def _situation_market() -> tuple[pl.DataFrame, pl.DataFrame, dict[str, str]]:
    """A cheap improving stock, a loss-making spiking stock, and a bank outside the pool."""
    rows: list[dict[str, Any]] = []
    for i, day in enumerate(_sessions(300)):
        rows.append(_bar("IMPROVING", day, 10.0 + 0.02 * i))
        rising = 13.0 if i == 299 else 10.0
        rows.append(_bar("SPIKING", day, rising,
                         turnover=20_000_000.0 if i >= 280 else 5_000_000.0))
        rows.append(_bar("BANK", day, 10.0))
    fund = pl.DataFrame(
        [
            _fund("IMPROVING", date(2021, 12, 31), date(2022, 3, 1), 90.0),
            _fund("IMPROVING", date(2022, 12, 31), date(2023, 3, 1), 100.0),
            _fund("IMPROVING", date(2023, 12, 31), date(2024, 3, 1), 120.0),
            _fund("SPIKING", date(2022, 12, 31), date(2023, 3, 1), -50.0),
            _fund("BANK", date(2022, 12, 31), date(2023, 3, 1), 100.0),
        ],
        schema=FUND_SCHEMA,
    )
    sectors = {"IMPROVING": "Industrials", "SPIKING": "Industrials", "BANK": "Banks"}
    return fund, pl.DataFrame(rows, schema=DAILY_SCHEMA), sectors


def test_situations_match_r1_keep_only_pool_rows_and_give_f5_no_vq() -> None:
    fund, daily, sectors = _situation_market()
    frame = situations(fund, daily, sectors, {})

    assert set(frame["isin"].unique().to_list()) == {"IMPROVING", "SPIKING"}

    improving = frame.filter(pl.col("isin") == "IMPROVING").row(-1, named=True)
    assert improving["vq"] == "cheap"
    assert improving["profit"] == "up"
    assert improving["trend"] == "above"
    assert "R1" in improving["types"]

    spiking = frame.filter(pl.col("isin") == "SPIKING").row(-1, named=True)
    assert spiking["vq"] is None        # a loss-maker is outside the B2-VQ universe
    assert spiking["volume"] == "spike"
    assert spiking["stretch"] == "high"
    assert "F5" in spiking["types"]


def test_a_month_with_no_eligible_stock_gives_no_vq_level_not_last_months() -> None:
    """Once the only stock turns to a loss, no month has an eligible universe; its old third must not run on."""
    rows = [_bar("ONLY", day, 10.0 + 0.01 * i) for i, day in enumerate(_sessions(300))]
    fund = pl.DataFrame(
        [
            _fund("ONLY", date(2022, 12, 31), date(2023, 3, 1), 100.0),
            _fund("ONLY", date(2023, 12, 31), date(2024, 3, 1), -10.0),
        ],
        schema=FUND_SCHEMA,
    )
    frame = situations(fund, pl.DataFrame(rows, schema=DAILY_SCHEMA), {"ONLY": "Industrials"}, {})

    february = frame.filter(pl.col("trade_date") == date(2024, 2, 15)).row(0, named=True)
    assert february["vq"] == "cheap"            # January's month-end universe had the stock
    may = frame.filter(pl.col("trade_date") == date(2024, 5, 15)).row(0, named=True)
    assert may["vq"] is None


def test_only_a_finished_month_has_a_month_end() -> None:
    from trader.situations import month_ends

    days = [date(2026, 9, 30), date(2026, 10, 1), date(2026, 10, 15)]
    assert month_ends(days) == [date(2026, 9, 30)], "mid-October is not October's month-end"
    # Thursday 2026-10-29 is the last Sunday-Thursday of October: the month is over.
    assert month_ends(days + [date(2026, 10, 29)]) == [date(2026, 9, 30), date(2026, 10, 29)]
    # A session of a later month closes the month before, whatever its last day was.
    assert month_ends([date(2026, 10, 27), date(2026, 11, 1)]) == [date(2026, 10, 27)]
