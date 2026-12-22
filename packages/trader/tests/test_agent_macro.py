"""The Macro agent: monthly facts dated by publication, never by the month -- SYNTHETIC series."""

from __future__ import annotations

from datetime import date

import pytest

from trader.agents.macro import MARKET, Obs, macro_findings


def _cpi() -> list[Obs]:
    # 13 months of a made-up index, each published on the 14th of the next month
    def published(year: int, month: int) -> date:
        return date(year + month // 12, month % 12 + 1, 14)

    out = [Obs(date(2025, m, 28), published(2025, m), 100.0 + m) for m in range(1, 13)]
    return out + [Obs(date(2026, 1, 31), date(2026, 3, 14), 112.2)]


def test_inflation_is_known_on_its_publication_day_and_uses_a_year_ago() -> None:
    found = {(f.check, f.period_to): f for f in macro_findings({"EGY_CPI_ALL_IX": _cpi()}, [])}
    f = found[("inflation", date(2026, 1, 31))]
    assert f.known_at == date(2026, 3, 14) and f.isin == MARKET and f.kind == "macro"
    assert f.figures["inflation_pct"] == pytest.approx((112.2 / 101.0 - 1) * 100)


def test_a_later_revision_of_the_comparison_month_does_not_leak_in() -> None:
    cpi = _cpi() + [Obs(date(2025, 1, 28), date(2026, 6, 1), 50.0)]    # revised after Jan 2026 was published
    [f] = [f for f in macro_findings({"EGY_CPI_ALL_IX": cpi}, []) if f.period_to == date(2026, 1, 31)]
    assert f.figures["inflation_pct"] == pytest.approx((112.2 / 101.0 - 1) * 100)


def test_the_real_yield_uses_the_last_auction_before_the_inflation_figure_was_public() -> None:
    auctions = [(date(2026, 3, 10), 25.0), (date(2026, 3, 20), 30.0)]   # the second is after 2026-03-14
    [f] = [f for f in macro_findings({"EGY_CPI_ALL_IX": _cpi()}, auctions) if f.check == "real_tbill_yield"
           and f.period_to == date(2026, 1, 31)]
    assert f.figures["yield_pct"] == 25.0
    assert f.figures["real_points"] == pytest.approx(25.0 - (112.2 / 101.0 - 1) * 100)


def test_month_on_month_changes_and_first_reports_only() -> None:
    reserves = [Obs(date(2026, 1, 31), date(2026, 3, 1), 40e9), Obs(date(2026, 2, 28), date(2026, 4, 1), 44e9),
                Obs(date(2026, 2, 28), date(2026, 5, 1), 45e9)]                   # a revision: not a new fact
    [f] = macro_findings({"EGY_RESERVES_TOTAL_USD": reserves}, [])
    assert f.check == "reserves" and f.known_at == date(2026, 4, 1) and "$44.0bn" in f.claim
    assert f.figures["change"] == pytest.approx(0.1)
