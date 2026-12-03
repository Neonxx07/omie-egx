"""The monthly scoreboard (trader.scoreboard) — SYNTHETIC ledger lines (test-only)."""

from __future__ import annotations

from datetime import date

import pytest

from trader.scoreboard import Scoreboard, portfolio_score, render


def mark(day: str, value: float, tbill: float, *, egx30: float = 100.0, rebalance: bool = False) -> dict[str, object]:
    return {"event": "mark", "session": day, "value": value, "tbill": tbill, "egx30": egx30, "egx70": None,
            "rebalance": rebalance}


LINES = [{"event": "genesis"}, mark("2026-11-08", 100_000, 1.00, rebalance=True),
         {"event": "trade", "session": "2026-11-08", "cost": 400.0},
         mark("2026-11-15", 110_000, 1.01, egx30=104.0), mark("2026-11-22", 99_000, 1.012, egx30=101.0),
         {"event": "dividend", "session": "2026-11-23", "net": 900.0},
         mark("2026-11-29", 103_000, 1.016, egx30=102.0), mark("2026-12-06", 120_000, 1.02)]
RATES = {"2026-11-08": 50.0, "2026-11-29": 52.0}


def test_excess_over_tbills_in_egp_and_usd_with_drawdown_up_to_the_month_end() -> None:
    s = portfolio_score("v1", LINES, until=date(2026, 11, 30), usd_rate=RATES.get)
    assert s.end == "2026-11-29" and s.portfolio == pytest.approx(0.03) and s.tbill == pytest.approx(0.016)
    assert s.excess == pytest.approx(0.014) and s.egx30 == pytest.approx(0.02)
    assert s.portfolio_usd == pytest.approx(1.03 * 50 / 52 - 1) and s.excess_usd == pytest.approx((1.03 - 1.016) * 50 / 52)
    assert s.max_drawdown == pytest.approx(99 / 110 - 1) and s.costs_egp == 400.0 and s.dividends_egp == 900.0


def test_without_a_rate_usd_is_not_guessed_and_without_an_entry_there_is_no_record() -> None:
    s = portfolio_score("v1", LINES, until=date(2026, 11, 30), usd_rate=lambda d: None)
    assert s.portfolio_usd is None and s.excess_usd is None
    empty = portfolio_score("v2", [{"event": "genesis"}], until=date(2026, 11, 30), usd_rate=RATES.get,
                            status="awaiting approval")
    assert empty.start is None and empty.status == "awaiting approval"


def test_the_page_leads_with_excess_and_says_what_is_not_measured() -> None:
    text = render(Scoreboard("2026-11", date(2026, 11, 30),
                             [portfolio_score("v1", LINES, until=date(2026, 11, 30), usd_rate=RATES.get)]))
    assert "**+1.4%**" in text and "1 of the 12 needed" not in text and "0 of the 12 needed" in text
    assert "Not measured this month." in text and "spend.json" in text
