"""C6 card choice (rules 19, 23) and the 200-day market rule. Made-up rows."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "tools"),
                str(Path(__file__).resolve().parent.parent / "packages" / "trader" / "tests")]

from omie_cards import choose, market_rule  # noqa: E402
from test_card import _count_row, _stock, _verdict_row  # type: ignore[import-not-found]  # noqa: E402


def test_holdings_first_others_only_rise_at_most_five() -> None:
    table = pl.DataFrame([_count_row("R1", 20, "check"), _count_row("F1", 20, "check")])
    verdict = pl.DataFrame([_verdict_row("R1", "passes", shown=0.62), _verdict_row("F1", "passes", shown=0.62)])
    rows = {f"R{i}": ["R1"] for i in range(7)} | {"F": ["F1"], "HF": ["F1"], "HQ": [], "HR": ["R1"]}
    today = pl.DataFrame({"isin": list(rows), "types": list(rows.values())})
    stocks = {i: _stock(ticker=i, held=i.startswith("H")) for i in rows} | {"HX": _stock(ticker="HX", held=True)}
    cards, quiet = choose(today, table, verdict, stocks, "stocks")
    assert [c.ticker for c in cards][:2] == ["HF", "HR"]          # holdings first
    assert len(cards) == 5 and "F" not in {c.ticker for c in cards}   # a non-held fall card is never shown
    assert quiet == ["No clear signal. Nothing unusual in HQ today.",
                     "HX: not in the card pool tonight (financial, too thin, or missing data)."]


def test_market_rule_uses_the_200_day_average() -> None:
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(300)]
    assert market_rule(days, np.linspace(100, 200, 300))[0] == "stocks"
    assert market_rule(days, np.linspace(200, 100, 300))[0] == "tbills"
    assert market_rule(days[:100], np.ones(100))[0] == "tbills"


def test_reasons_give_movement_then_the_latest_finding_per_check_known_by_the_session() -> None:
    from omie_cards import reasons
    day = date(2026, 11, 26)
    today = pl.DataFrame({"isin": ["A"], "trend": ["above"], "stretch": ["within"], "volume": ["spike"]})
    findings = pl.DataFrame({"isin": ["A", "A", "A", "A", "B"],
                             "agent": ["fundamentals", "fundamentals", "fundamentals", "movement", "movement"],
                             "check": ["turn", "turn", "late", "big_move", "big_move"],
                             "claim": ["Old", "New", "Future", "Moved last week", "Moved yesterday"],
                             "known_at": [date(2026, 3, 1), date(2026, 4, 1), date(2026, 12, 1),
                                          date(2026, 11, 18), date(2026, 11, 25)]})
    assert reasons(today, findings, day) == {   # a move older than MOVE_DAYS is not a reason
        "A": ["Movement: price above its 200-day average; trading at least 3x its usual value.",
              "New (known 2026-04-01)."],
        "B": ["Moved yesterday (known 2026-11-25)."]}
