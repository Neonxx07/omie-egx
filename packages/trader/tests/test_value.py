"""The undervaluation screen ranks by earnings yield and never calls a loss-maker cheap.

Every company and figure here is SYNTHETIC.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from trader.value import value_screen


def _write(root: Path, rows: list[dict[str, object]], announcements: list[dict[str, object]] | None = None) -> None:
    d = root / "silver" / "stock_info_history"
    d.mkdir(parents=True)
    pl.DataFrame(rows).write_parquet(d / "stock_info_history.parquet")
    if announcements is not None:
        a = root / "silver" / "statement_announcements"
        a.mkdir(parents=True)
        pl.DataFrame(announcements).write_parquet(a / "statement_announcements.parquet")


def row(isin: str, pe: float, *, sector: str = "Food", close: float = 10.0, day: date = date(2026, 10, 28),
        value: float = 5e6) -> dict[str, object]:
    return {"isin": isin, "reuters": f"{isin[-4:]}.CA", "sector": sector, "trade_date": day, "close": close,
            "pe": pe, "dividend_yield": 4.0, "market_cap": 1e9, "value_traded": value}


def test_cheapest_first_and_loss_makers_and_illiquid_stocks_left_out(tmp_path: Path) -> None:
    _write(tmp_path, [row("EGS000000AAA", 6.0), row("EGS000000BBB", 12.0), row("EGS000000CCC", 0.0),
                      row("EGS000000DDD", 4.0, value=10_000)])
    screen = value_screen(tmp_path)
    assert [r.ticker for r in screen] == ["0AAA", "0BBB"]
    assert screen[0].earnings_yield == 1 / 6 and screen[0].market_percentile == 1.0


def test_cheapness_is_also_judged_within_the_sector(tmp_path: Path) -> None:
    banks = [row(f"EGS0000BANK{k}", pe, sector="Banks") for k, pe in enumerate((4.0, 5.0, 6.0, 7.0))]
    pharma = [row(f"EGS0000PHAR{k}", pe, sector="Pharma") for k, pe in enumerate((10.0, 15.0, 20.0, 25.0))]
    _write(tmp_path, banks + pharma)
    by = {r.isin: r for r in value_screen(tmp_path)}
    cheap_pharma = by["EGS0000PHAR0"]
    assert cheap_pharma.sector_percentile == 1.0, "cheapest of its own sector"
    assert cheap_pharma.market_percentile < 0.6, "but not cheap against banks"
    assert by["EGS0000BANK0"].sector_median_pe == 5.5


def test_value_traps_are_flagged_not_hidden(tmp_path: Path) -> None:
    _write(tmp_path,
           [row("EGS000000AAA", 2.0, close=10.0, day=date(2026, 10, 1)),
            row("EGS000000AAA", 2.0, close=7.0, day=date(2026, 10, 28)),
            row("EGS000000BBB", 8.0)],
           announcements=[{"isin": "EGS000000BBB", "announced_at": f"{date.today()}T10:00:00",
                           "net_profit": 50.0, "comparative_net_profit": 100.0, "period_end": "2026-09-30"}])
    by = {r.isin: r for r in value_screen(tmp_path)}
    flags_a = " ".join(by["EGS000000AAA"].flags)
    assert "suspiciously low" in flags_a and "-30%" in flags_a
    assert any("profit fell -50%" in f for f in by["EGS000000BBB"].flags)


def test_a_dormant_stock_is_not_in_a_buyable_screen(tmp_path: Path) -> None:
    _write(tmp_path, [row("EGS000000AAA", 0.7, day=date(2024, 8, 26)), row("EGS000000BBB", 8.0)])
    assert [r.isin for r in value_screen(tmp_path)] == ["EGS000000BBB"]


def test_a_profit_after_years_of_losses_is_flagged_from_the_annual_history(tmp_path: Path) -> None:
    """The RTVC pattern (SYNTHETIC figures): four loss years, then one large profit."""
    years = [(2020, -443.0), (2021, -455.0), (2022, -270.0), (2023, -1830.0), (2024, 2810.0)]
    ann = [{"isin": "EGS000000AAA", "announced_at": f"{y + 1}-04-01T10:00:00", "net_profit": p,
            "comparative_net_profit": None, "period_start": f"{y}-01-01", "period_end": f"{y}-12-31",
            "scope": "consolidated"} for y, p in years]
    _write(tmp_path, [row("EGS000000AAA", 0.2), row("EGS000000BBB", 8.0)], announcements=ann)
    by = {r.isin: r for r in value_screen(tmp_path)}
    assert any("after losses in 4 of the 4 years" in f for f in by["EGS000000AAA"].flags)
    assert not by["EGS000000BBB"].flags


def test_the_group_figure_is_judged_when_a_parent_only_form_is_filed_later(tmp_path: Path) -> None:
    """The MASR case (SYNTHETIC figures): group profit down, the parent-only form, filed later, up."""
    today = date.today()
    ann = [{"isin": "EGS000000AAA", "announced_at": f"{today}T13:09:52", "net_profit": 1027.0,
            "comparative_net_profit": 1283.0, "period_start": "2026-01-01", "period_end": "2026-06-30",
            "scope": "consolidated"},
           {"isin": "EGS000000AAA", "announced_at": f"{today}T13:17:18", "net_profit": 908.0,
            "comparative_net_profit": 126.0, "period_start": "2026-01-01", "period_end": "2026-06-30",
            "scope": "standalone"},
           {"isin": "EGS000000BBB", "announced_at": f"{today}T10:00:00", "net_profit": 90.0,
            "comparative_net_profit": 100.0, "period_start": "2026-01-01", "period_end": "2026-03-31",
            "scope": "standalone"},
           {"isin": "EGS000000BBB", "announced_at": f"{today}T09:00:00", "net_profit": 120.0,
            "comparative_net_profit": 100.0, "period_start": "2026-01-01", "period_end": "2026-06-30",
            "scope": "standalone"}]
    _write(tmp_path, [row("EGS000000AAA", 4.0), row("EGS000000BBB", 8.0)], announcements=ann)
    by = {r.isin: r for r in value_screen(tmp_path)}
    assert any("profit fell -20%" in f for f in by["EGS000000AAA"].flags)
    assert not by["EGS000000BBB"].flags, "the latest period counts, not the latest filing time"


def test_a_form_announced_before_its_period_ends_raises_no_flag(tmp_path: Path) -> None:
    # ISMQ: "profit fell 47% in the period to 2026-09-30", announced 2026-06-17 — a typo in the year.
    today = date.today()
    _write(tmp_path, [row("EGS000000AAA", 8.0, day=today)],
           announcements=[{"isin": "EGS000000AAA", "announced_at": f"{today}T10:00:00", "net_profit": 53.0,
                           "comparative_net_profit": 100.0, "scope": "consolidated",
                           "period_start": f"{today.year + 1}-01-01", "period_end": f"{today.year + 1}-09-30"}])
    assert value_screen(tmp_path)[0].flags == ()
