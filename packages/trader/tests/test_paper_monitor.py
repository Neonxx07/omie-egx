"""The paper portfolio's daily assessment (trader.paper_monitor) — SYNTHETIC ledgers (test-only)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from trader.paper import PaperLedger, Snapshot, advance
from trader.paper_monitor import assess, render
from trader.value import ValueRow

D0 = date(2026, 11, 2)
DAYS = [D0 + timedelta(days=k) for k in range(6)]


def row(k: int) -> ValueRow:
    return ValueRow(isin=f"EGS{k:05d}C010", ticker=f"S{k:02d}", sector="X", trade_date=D0, close=10.0,
                    pe=2.0 + k, earnings_yield=1 / (2.0 + k), dividend_yield=None, market_cap=None,
                    median_value_traded=5e6, sector_median_pe=None, sector_percentile=None, market_percentile=1.0)


def market(prices: dict[date, float]) -> dict[date, dict[str, Snapshot]]:
    """Stock S01 follows ``prices``; the other fourteen stay at 10."""
    return {d: {f"EGS{k:05d}C010": Snapshot(p if k == 1 else 10.0, 1e6) for k in range(1, 16)}
            for d, p in prices.items()}


def build(tmp_path: Path, prices: dict[date, float], egx70: dict[date, float] | None = None) -> PaperLedger:
    lg = PaperLedger(tmp_path / "p.jsonl", clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    rows = [row(k) for k in range(1, 16)]
    for n in range(1, len(prices) + 1):
        part = dict(list(prices.items())[:n])
        advance(lg, market(part), egx30={d: 100.0 for d in part}, egx70=egx70 or {}, risk_free=lambda d: 0.0,
                screen=lambda: rows)
    return lg


def test_an_honest_record_is_intact_and_its_numbers_add_up(tmp_path: Path) -> None:
    prices = {DAYS[0]: 10.0, DAYS[1]: 10.0, DAYS[2]: 12.0, DAYS[3]: 9.0, DAYS[4]: 11.0}
    lg = build(tmp_path, prices)
    a = assess(lg, market(prices), egx70={})
    assert a.integrity == [] and a.summary["sessions"] == 4
    s01 = next(s for s in a.stocks if s["ticker"] == "S01")
    assert s01["return"] == pytest.approx(0.10) and a.stocks[0]["ticker"] == "S01", "best first"
    total_pnl = sum(s["pnl"] for s in a.stocks)
    assert a.summary["value"] == pytest.approx(100_000 + total_pnl)
    assert a.summary["max_drawdown"] < 0 and a.summary["trough"] == DAYS[3].isoformat()


def test_a_price_that_disagrees_with_stock_info_is_a_problem(tmp_path: Path) -> None:
    prices = {DAYS[0]: 10.0, DAYS[1]: 10.0}
    lg = build(tmp_path, prices)
    altered = market({DAYS[0]: 10.0, DAYS[1]: 10.5})
    assert any("stock-info says 10.5" in p for p in assess(lg, altered, egx70={}).integrity)


def test_market_watch_disagreement_is_a_quality_flag(tmp_path: Path) -> None:
    prices = {DAYS[0]: 10.0, DAYS[1]: 10.0}
    lg = build(tmp_path, prices)
    mw = {"EGS00001C010": {DAYS[1]: (10.4, 1.0)}}
    assert any("market-watch 10.4" in q for q in assess(lg, market(prices), egx70={}, market_watch=mw).quality)


def test_a_missed_session_is_a_problem(tmp_path: Path) -> None:
    prices = {DAYS[0]: 10.0, DAYS[1]: 10.0, DAYS[2]: 10.0}
    lg = build(tmp_path, prices)
    later = market({**prices, DAYS[3]: 10.0})
    assert any("missing" in p for p in assess(lg, later, egx70={}).integrity), "a held session not yet marked"


def test_benchmarks_and_disclosures_since_entry(tmp_path: Path) -> None:
    prices = {DAYS[0]: 10.0, DAYS[1]: 10.0, DAYS[2]: 11.0}
    e70 = {DAYS[1]: 100.0, DAYS[2]: 105.0}
    lg = build(tmp_path, prices, egx70=e70)
    news: list[dict[str, Any]] = [
        {"isin": "EGS00001C010", "published": f"{DAYS[2]} 15:00", "title": "S01 board approves a dividend"},
        {"isin": "EGS00001C010", "published": f"{DAYS[0]} 15:00", "title": "before entry"}]
    a = assess(lg, market(prices), egx70=e70, disclosures=news)
    s01 = next(s for s in a.stocks if s["ticker"] == "S01")
    assert a.summary["egx70"] == pytest.approx(0.05) and s01["vs_egx70"] == pytest.approx(0.05)
    assert [d["title"] for d in s01["disclosures"]] == ["S01 board approves a dividend"]
    text = render(a, written=DAYS[2])
    assert "S01 board approves a dividend" in text and "not proof of cause" in text
    assert "0 of the 12 needed" in text


def test_before_entry_the_assessment_says_so(tmp_path: Path) -> None:
    lg = build(tmp_path, {DAYS[0]: 10.0})
    a = assess(lg, market({DAYS[0]: 10.0}), egx70={})
    assert a.integrity == [] and "No position held yet" in render(a, written=DAYS[0])


def test_fees_follow_the_ledgers_recorded_cost_change(tmp_path: Path) -> None:
    from trader.costs import BROKER_2026_LAW153
    lg = PaperLedger(tmp_path / "p.jsonl", clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    prices = {DAYS[0]: 10.0, DAYS[1]: 10.0}
    advance(lg, market(prices), egx30={d: 100.0 for d in prices}, egx70={}, risk_free=lambda d: 0.0,
            screen=lambda: [row(k) for k in range(1, 16)], costs=BROKER_2026_LAW153, costs_words="test")
    assert assess(lg, market(prices), egx70={}).integrity == []


def test_trades_before_the_currency_fix_are_checked_in_the_quoted_currency(tmp_path: Path) -> None:
    from trader.costs import order_cost
    from trader.paper import RULES, RULES_SHA256
    lg = PaperLedger(tmp_path / "p.jsonl", clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    trade = {"event": "trade", "isin": "EGS00001C010", "ticker": "S01", "side": "buy", "session": DAYS[1].isoformat(),
             "price": 10.0, "shares": 100.0, "value": 1000.0, "cost": order_cost(1000.0)}
    lg.append([{"event": "genesis", "rules": RULES, "rules_sha256": RULES_SHA256, "capital": 100_000.0}, trade])
    usd = {DAYS[1]: {"EGS00001C010": Snapshot(500.0, 1e6, currency="USD", native_close=10.0)}}
    assert not [x for x in assess(lg, usd, egx70={}).integrity if "price" in x], "quoted dollars before the fix"
    lg.append([{"event": "currency_fix"}, {**trade, "price": 500.0, "value": 50_000.0, "cost": order_cost(50_000.0)}])
    assert not [x for x in assess(lg, usd, egx70={}).integrity if "price" in x], "pounds after the fix"
