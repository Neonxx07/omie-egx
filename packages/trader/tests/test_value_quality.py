"""The B2-VQ value and quality engine (trader.value_quality) — SYNTHETIC data (test-only)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import polars as pl
import pytest

from trader.value_quality import (
    backtest,
    corwin_schultz,
    eligible_snapshot,
    group_check,
    known_date,
    score,
    select,
    with_dividends,
)


def test_with_dividends_adds_cash_to_prices_not_to_market_cap() -> None:
    days = [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3)]
    daily = pl.DataFrame({"isin": ["A"] * 3, "trade_date": days, "close": [10.0, 10.0, 10.0],
                          "high": [10.0] * 3, "low": [10.0] * 3, "market_cap": [100.0] * 3})
    # a 1.00 dividend on day 2; day 3 has no total-return row and carries the factor forward
    tr = pl.DataFrame({"isin": ["A"] * 2, "trade_date": days[:2], "close": [10.0, 10.0],
                       "dividend": [0.0, 1.0]})
    out = with_dividends(daily, tr)                     # 0.90 kept after the 10% tax
    assert out["close"].to_list() == pytest.approx([10.0, 10.9, 10.9])
    assert out["low"].to_list() == pytest.approx([10.0, 10.9, 10.9])
    assert out["market_cap"].to_list() == [100.0] * 3
    assert out.columns == daily.columns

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


def _fund(
    isin: str,
    fiscal_year_end: date = date(2023, 12, 31),
    known_at: date = date(2024, 3, 1),
    *,
    net_income: float = 100.0,
    cfo: float = 120.0,
    total_assets: float = 1_000.0,
    total_equity: float = 500.0,
    source: str = "egx_announcement",
) -> dict[str, Any]:
    return {
        "isin": isin,
        "fiscal_year_end": fiscal_year_end,
        "known_at": known_at,
        "known_at_source": source,
        "net_income": net_income,
        "cfo": cfo,
        "total_assets": total_assets,
        "total_equity": total_equity,
    }


def _daily(
    isin: str,
    sessions: list[date],
    *,
    turnover: float = 5_000_000.0,
    market_cap: float = 1_000_000_000.0,
    close: float = 10.0,
) -> list[dict[str, Any]]:
    return [
        {
            "isin": isin,
            "trade_date": day,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "turnover": turnover,
            "market_cap": market_cap,
        }
        for day in sessions
    ]


def test_a_fallback_row_is_known_120_days_after_the_year_end() -> None:
    year_end = date(2023, 12, 31)
    assert known_date(date(2024, 3, 5), "egx_announcement", year_end) == date(2024, 3, 5)
    assert known_date(date(2024, 4, 9), "fallback_100d", year_end) == date(2024, 4, 29)


def test_eligibility_excludes_stale_statement_losses_illiquidity_and_quarantine() -> None:
    t = date(2024, 6, 28)
    sessions = [t - timedelta(days=i) for i in range(59, -1, -1)]

    daily_rows: list[dict[str, Any]] = []
    for isin in ("GOOD1", "GOOD2", "STALE", "NEGEQ", "QUAR", "BANK", "FUTURE"):
        daily_rows += _daily(isin, sessions)
    daily_rows += _daily("LOWTURN", sessions, turnover=500_000.0)
    daily_rows += _daily("SHORT", sessions[-30:])

    fund = pl.DataFrame(
        [
            _fund("GOOD1"), _fund("GOOD2"),
            _fund("STALE", fiscal_year_end=date(2022, 6, 30), known_at=date(2022, 9, 30)),
            _fund("NEGEQ", total_equity=-1.0),
            _fund("LOWTURN"), _fund("SHORT"), _fund("QUAR"),
            _fund("BANK"),
            _fund("FUTURE", net_income=100.0),
            _fund("FUTURE", fiscal_year_end=date(2024, 6, 30), known_at=date(2024, 8, 1),
                  net_income=999.0),
        ],
        schema=FUND_SCHEMA,
    )
    sectors = {
        "GOOD1": "Industrials", "GOOD2": "Technology", "STALE": "Industrials",
        "NEGEQ": "Industrials", "LOWTURN": "Industrials", "SHORT": "Industrials",
        "QUAR": "Industrials", "BANK": "Banks", "FUTURE": "Industrials",
    }
    quarantined = {"QUAR": frozenset({sessions[10]})}

    snapshot = eligible_snapshot(fund, pl.DataFrame(daily_rows, schema=DAILY_SCHEMA),
                                 sectors, quarantined, t)
    assert snapshot.columns == ["isin", "sector", "M", "net_income", "cfo",
                                "total_assets", "total_equity"]
    assert snapshot["isin"].to_list() == ["FUTURE", "GOOD1", "GOOD2"]
    future = snapshot.filter(pl.col("isin") == "FUTURE").row(0, named=True)
    assert future["net_income"] == 100.0, "the year announced after T must not be used"
    assert future["M"] == 1_000_000_000.0

    financials = eligible_snapshot(fund, pl.DataFrame(daily_rows, schema=DAILY_SCHEMA),
                                   sectors, quarantined, t, financials=True)
    assert financials["isin"].to_list() == ["BANK"]


def _scored_snapshot() -> pl.DataFrame:
    return pl.DataFrame({
        "isin": ["A", "B", "C"],
        "sector": ["Industrials"] * 3,
        "M": [100.0, 100.0, 100.0],
        "net_income": [30.0, 20.0, 10.0],
        "cfo": [10.0, 20.0, 30.0],
        "total_assets": [100.0, 200.0, 300.0],
        "total_equity": [60.0, 60.0, 30.0],
    })


def test_the_scores_are_hand_checkable_percentile_ranks() -> None:
    ranked = score(_scored_snapshot())
    assert ranked["isin"].to_list() == ["A", "B", "C"]
    rows = {row["isin"]: row for row in ranked.rows(named=True)}
    for isin in ("A", "B", "C"):
        assert rows[isin]["value"] == pytest.approx(2 / 3)
    assert rows["A"]["quality"] == pytest.approx(8 / 9)
    assert rows["B"]["quality"] == pytest.approx(2 / 3)
    assert rows["C"]["quality"] == pytest.approx(4 / 9)
    assert rows["A"]["composite"] == pytest.approx(7 / 9)
    assert rows["B"]["composite"] == pytest.approx(2 / 3)
    assert rows["C"]["composite"] == pytest.approx(5 / 9)


def test_the_financials_variant_ranks_earnings_yield_and_return_on_equity() -> None:
    ranked = score(_scored_snapshot(), financials=True)
    assert ranked["isin"].to_list() == ["A", "B", "C"]
    rows = {row["isin"]: row for row in ranked.rows(named=True)}
    assert rows["A"]["value"] == pytest.approx(1.0)
    assert rows["B"]["value"] == pytest.approx(2 / 3)
    assert rows["C"]["value"] == pytest.approx(1 / 3)
    assert rows["A"]["quality"] == pytest.approx(1.0)
    assert rows["B"]["quality"] == pytest.approx(1 / 2)   # B and C tie on ROE
    assert rows["C"]["quality"] == pytest.approx(1 / 2)
    assert rows["A"]["composite"] == pytest.approx(1.0)
    assert rows["B"]["composite"] == pytest.approx(7 / 12)
    assert rows["C"]["composite"] == pytest.approx(5 / 12)


def test_the_band_keeps_a_top_20_holding_and_drops_a_top_25_one() -> None:
    ranked = pl.DataFrame({
        "isin": [f"R{i:02d}" for i in range(1, 31)],
        "composite": [float(31 - i) for i in range(1, 31)],
    })
    sectors = {f"R{i:02d}": f"S{i}" for i in range(1, 31)}

    chosen = select(ranked, ["R15", "R25"], sectors, size=10, band=20, cap=3)
    assert len(chosen) == 10
    assert "R15" in chosen and "R25" not in chosen
    assert set(chosen) == {f"R{i:02d}" for i in range(1, 10)} | {"R15"}

    no_band = select(ranked, ["R15"], sectors, size=10, band=None, cap=3)
    assert "R15" not in no_band
    assert no_band == [f"R{i:02d}" for i in range(1, 11)]


def test_the_sector_cap_counts_the_kept_holdings_too() -> None:
    ranked = pl.DataFrame({
        "isin": [f"R{i:02d}" for i in range(1, 31)],
        "composite": [float(31 - i) for i in range(1, 31)],
    })
    sectors = {f"R{i:02d}": ("Tech" if i <= 6 else "Energy" if i <= 12 else f"Other{i}")
               for i in range(1, 31)}

    chosen = select(ranked, [], sectors, size=10, band=20, cap=3)
    assert len(chosen) == 10
    assert sum(1 for isin in chosen if sectors[isin] == "Tech") == 3
    assert sum(1 for isin in chosen if sectors[isin] == "Energy") == 3


def test_corwin_schultz_is_zero_for_a_flat_range_and_none_without_two_days() -> None:
    assert corwin_schultz([10.0, 10.0], [10.0, 10.0]) == 0.0
    assert corwin_schultz([11.0, 11.0], [9.0, 9.0]) > 0.0
    assert corwin_schultz([10.0], [9.0]) is None
    assert corwin_schultz([], []) is None


def test_group_check_ranks_a_perfectly_sorted_universe() -> None:
    scores = pl.DataFrame({
        "isin": [f"S{i}" for i in range(10)],
        "composite": [float(10 - i) for i in range(10)],
    })
    next_returns = {f"S{i}": 0.01 * (10 - i) for i in range(10)}
    next_returns["NOT_SCORED"] = -0.5

    check = group_check(scores, next_returns)
    assert check["n"] == 10.0
    assert check["spearman"] == pytest.approx(1.0)
    assert check["g5"] > check["g1"]


def _market() -> tuple[pl.DataFrame, pl.DataFrame, dict[str, str],
                       dict[str, frozenset[date]], dict[str, float], dict[tuple[str, date], float]]:
    first, last = date(2023, 10, 1), date(2024, 5, 1)
    sessions = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    isins = [f"K{i:02d}" for i in range(20)]

    prices: dict[tuple[str, date], float] = {}
    daily_rows: list[dict[str, Any]] = []
    for k, isin in enumerate(isins):
        for day in sessions:
            close = 10.0 + k + 0.001 * (day - first).days
            if day == date(2024, 2, 1):
                close += 10.0 + k
            if day == date(2024, 3, 1):
                close += 20.0 + k
            prices[(isin, day)] = close
            daily_rows.append({
                "isin": isin, "trade_date": day,
                "high": close * 1.01, "low": close * 0.99, "close": close,
                "turnover": 5_000_000.0,
                # The market cap moves the ranking from month to month.
                "market_cap": 1_000_000_000.0 * (1 + 0.1 * ((k + day.month) % 20)),
            })

    # Identical quality ratios: composite order follows the value rank, which follows M.
    fund = pl.DataFrame(
        [_fund(isin, fiscal_year_end=date(2023, 6, 30), known_at=date(2023, 10, 1),
               net_income=100.0, cfo=100.0, total_assets=1_000.0, total_equity=500.0)
         for isin in isins],
        schema=FUND_SCHEMA,
    )
    sectors = {isin: f"S{isin}" for isin in isins}
    # Ten names carry a quarantined session inside March's holding month only (task 013b).
    quarantined = {isin: frozenset({date(2024, 4, 15)}) for isin in isins[10:]}
    tbill = {"2024-01": 0.02, "2024-02": 0.02, "2024-03": 0.02}
    return fund, pl.DataFrame(daily_rows, schema=DAILY_SCHEMA), sectors, quarantined, tbill, prices


def test_backtest_buys_at_the_next_close_charges_costs_and_sits_in_tbills_when_thin() -> None:
    fund, daily, sectors, quarantined, tbill, prices = _market()
    result = backtest(fund, daily, sectors, quarantined, tbill,
                      start=date(2024, 1, 1), end=date(2024, 3, 31))

    assert result["month"].to_list() == ["2024-01", "2024-02", "2024-03"]
    assert result["n_eligible"].to_list() == [20, 20, 10]
    assert result["held"].to_list()[-1] == ""
    assert result["gross"].to_list()[-1] == pytest.approx(0.02)
    assert result["costs"][0] > 0.0

    january = result.row(0, named=True)
    held = january["held"].split(",")
    expected = sum(prices[(isin, date(2024, 3, 1))] / prices[(isin, date(2024, 2, 1))] - 1
                   for isin in held) / 10
    assert january["gross"] == pytest.approx(expected)
    assert january["net"] == pytest.approx(january["gross"] - january["costs"])

    everyone = [prices[(f"K{i:02d}", date(2024, 3, 1))] / prices[(f"K{i:02d}", date(2024, 2, 1))] - 1
                for i in range(20)]
    # Every name has both closes, so the universe mean is the mean of all twenty.
    assert january["ew_universe"] == pytest.approx(sum(everyone) / 20)


def test_the_noband_variant_trades_more_than_the_band() -> None:
    fund, daily, sectors, quarantined, tbill, _ = _market()
    banded = backtest(fund, daily, sectors, quarantined, tbill,
                      start=date(2024, 1, 1), end=date(2024, 3, 31), variant="B2-VQ")
    noband = backtest(fund, daily, sectors, quarantined, tbill,
                      start=date(2024, 1, 1), end=date(2024, 3, 31), variant="B2-VQ-noband")

    def trades(frame: pl.DataFrame) -> int:
        previous: set[str] = set()
        total = 0
        for held in frame["held"].to_list():
            current = {isin for isin in held.split(",") if isin}
            total += len(current ^ previous)
            previous = current
        return total

    assert trades(noband) > trades(banded)


def _one_stock_market(last_trade: date, first_trade: date = date(2023, 10, 1)) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Twenty liquid stocks trading every day, plus 'X' whose own sessions run first_trade..last_trade."""
    first, last = date(2023, 10, 1), date(2024, 3, 10)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    rows: list[dict[str, Any]] = []
    for k in range(20):
        for day in days:
            rows.append({"isin": f"K{k:02d}", "trade_date": day, "high": 10.1, "low": 9.9, "close": 10.0,
                         "turnover": 5_000_000.0, "market_cap": 1e12})
    for day in days:
        if first_trade <= day <= last_trade:
            close = 10.0 if day <= date(2024, 2, 1) else 8.0
            rows.append({"isin": "X", "trade_date": day, "high": close * 1.01, "low": close * 0.99,
                         "close": close, "turnover": 5_000_000.0, "market_cap": 1e6})
    isins = [f"K{k:02d}" for k in range(20)] + ["X"]
    fund = pl.DataFrame([_fund(i, fiscal_year_end=date(2023, 6, 30), known_at=date(2023, 10, 1),
                               net_income=100.0, cfo=100.0, total_assets=1_000.0, total_equity=500.0)
                         for i in isins], schema=FUND_SCHEMA)
    return fund, pl.DataFrame(rows, schema=DAILY_SCHEMA)


def test_a_stock_that_stops_trading_is_held_at_its_last_price() -> None:
    # X is the cheapest (smallest market cap) so it is selected; it stops trading on Feb 5.
    fund, daily = _one_stock_market(last_trade=date(2024, 2, 5))
    result = backtest(fund, daily, {}, {}, {"2024-01": 0.0}, start=date(2024, 1, 1), end=date(2024, 1, 31))
    january = result.row(0, named=True)
    assert "X" in january["held"].split(",")
    # Entry Feb 1 at 10, exit at its last close (Feb 5, 8.0): -20% on one tenth of the book.
    assert january["gross"] == pytest.approx(-0.2 / 10)


def test_entry_waits_at_most_five_sessions() -> None:
    from trader.value_quality import _build_bars, _forward_return
    _, daily = _one_stock_market(last_trade=date(2024, 3, 10), first_trade=date(2024, 2, 4))
    bars = _build_bars(daily)
    sessions = sorted(set(daily["trade_date"].to_list()))
    # X's first own session is Feb 4 (3 sessions after Feb 1): entered there at 8, exits at 8.
    assert _forward_return(bars, "X", date(2024, 2, 1), date(2024, 3, 1), sessions) == pytest.approx(0.0)
    assert _forward_return(bars, "X", date(2024, 1, 25), date(2024, 3, 1), sessions) is None


def test_a_quarantine_inside_the_holding_month_excludes_the_stock() -> None:
    fund, daily = _one_stock_market(last_trade=date(2024, 3, 10))
    quarantined = {"X": frozenset({date(2024, 2, 20)})}
    result = backtest(fund, daily, {}, quarantined, {"2024-01": 0.0}, start=date(2024, 1, 1), end=date(2024, 1, 31))
    january = result.row(0, named=True)
    assert "X" not in january["held"].split(",")
    assert january["n_eligible"] == 20


def test_clean_market_cap_ignores_a_one_day_glitch_and_uses_no_later_day() -> None:
    from trader.value_quality import clean_market_cap

    days = [date(2024, 1, d) for d in range(1, 7)]
    frame = pl.DataFrame({
        "isin": ["A"] * 6, "trade_date": days, "close": [10.0] * 5 + [20.0],
        "market_cap": [1_000.0, 1_000.0, 50_000.0, 1_000.0, 0.0, 4_000.0],
    })
    cleaned = clean_market_cap(frame)["market_cap"].to_list()
    assert cleaned[:5] == [1_000.0] * 5          # the 50× day and the zero day are smoothed out
    assert cleaned[5] == 20.0 * 100.0            # a price move keeps the shares, not a later value


def test_veto_blocks_a_new_buy_but_never_sells_a_held_stock() -> None:
    fund, daily, sectors, quarantined, tbill, _ = _market()
    plain = backtest(fund, daily, sectors, quarantined, tbill, start=date(2024, 1, 1), end=date(2024, 2, 29))
    jan, feb = (set(h.split(",")) for h in plain["held"].to_list()[:2])
    first = sorted(jan)[0]
    kept = sorted((jan & feb) - {first})[0]
    vetoed = backtest(fund, daily, sectors, quarantined, tbill, start=date(2024, 1, 1), end=date(2024, 2, 29),
                      veto={"2024-01": frozenset({first}), "2024-02": frozenset({kept})})
    jan_v, feb_v = (set(h.split(",")) for h in vetoed["held"].to_list()[:2])
    assert first not in jan_v and len(jan_v) == len(jan)          # the next ranked stock fills the slot
    assert kept in jan_v and kept in feb_v                         # held in January: the veto never sells it
