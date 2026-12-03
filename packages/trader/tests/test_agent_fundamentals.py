"""The fundamentals agent (trader.agents.fundamentals) on SYNTHETIC statements (test-only)."""

from __future__ import annotations

from datetime import date
from typing import Any

import polars as pl

from trader.agents.fundamentals import fundamental_findings


def row(isin: str, ticker: str, statement: str, line: str, period_to: date, value: float, *,
        months: int = 12, sha: str = "sha") -> dict[str, Any]:
    return {"isin": isin, "ticker": ticker, "statement": statement, "line": line,
            "period_to": period_to, "months": months, "value": value, "file_sha256": sha}


def test_cfo_below_net_income_for_two_years_is_one_finding_for_the_second() -> None:
    table = pl.DataFrame([
        row("A", "AAA", "Income Statement", "Net income (loss)", date(2024, 12, 31), 100.0, sha="s2024"),
        row("A", "AAA", "Cash Flow", "Cash flow from operations CFO", date(2024, 12, 31), 50.0, sha="s2024"),
        row("A", "AAA", "Income Statement", "Net income (loss)", date(2025, 12, 31), 120.0, sha="s2025"),
        row("A", "AAA", "Cash Flow", "Cash flow from operations CFO", date(2025, 12, 31), 80.0, sha="s2025"),
    ])

    findings = fundamental_findings(table)
    assert len(findings) == 1
    f = findings[0]
    assert f.check == "cfo_below_net_income_2y"
    assert f.claim == "Operating cash flow was below net income in 2024 and 2025."
    assert f.figures == {"net_income": 120.0, "cfo": 80.0, "prior_net_income": 100.0, "prior_cfo": 50.0}
    assert f.period_to == date(2025, 12, 31)
    assert f.known_at == date(2026, 4, 10)
    assert f.source == "silver/mubasher_statements" and f.source_sha256 == "s2025"
    assert f.kind == "fundamental" and f.evidence_tier == "direct" and f.agent == "fundamentals"


def test_each_check_uses_its_own_lines_and_a_missing_line_is_skipped() -> None:
    table = pl.DataFrame([
        # B: a loss, negative equity, a balance sheet that adds up.
        row("B", "BBB", "Income Statement", "Net income (loss)", date(2024, 12, 31), 100.0),
        row("B", "BBB", "Balance Sheet", "Total equity", date(2024, 12, 31), 50.0),
        row("B", "BBB", "Balance Sheet", "Total Assets", date(2024, 12, 31), 1000.0),
        row("B", "BBB", "Balance Sheet", "Total liabilities", date(2024, 12, 31), 950.0),
        row("B", "BBB", "Income Statement", "Net income (loss)", date(2025, 12, 31), -20.0),
        row("B", "BBB", "Balance Sheet", "Total equity", date(2025, 12, 31), -30.0),
        row("B", "BBB", "Balance Sheet", "Total Assets", date(2025, 12, 31), 1000.0),
        row("B", "BBB", "Balance Sheet", "Total liabilities", date(2025, 12, 31), 1030.0),
        # C: turned to profit, and a balance sheet that does not add up.
        row("C", "CCC", "Income Statement", "Net income (loss)", date(2024, 12, 31), -10.0),
        row("C", "CCC", "Income Statement", "Net income (loss)", date(2025, 12, 31), 20.0),
        row("C", "CCC", "Balance Sheet", "Total Assets", date(2025, 12, 31), 1000.0),
        row("C", "CCC", "Balance Sheet", "Total liabilities", date(2025, 12, 31), 900.0),
        row("C", "CCC", "Balance Sheet", "Total equity", date(2025, 12, 31), 50.0),
        # D: no equity line, so the gap check is skipped, not guessed.
        row("D", "DDD", "Balance Sheet", "Total Assets", date(2025, 12, 31), 500.0),
        row("D", "DDD", "Balance Sheet", "Total liabilities", date(2025, 12, 31), 400.0),
        row("D", "DDD", "Income Statement", "Net income (loss)", date(2024, 12, 31), 10.0),
        row("D", "DDD", "Income Statement", "Net income (loss)", date(2025, 12, 31), 20.0),
    ])

    findings = fundamental_findings(table)
    assert {(f.isin, f.check) for f in findings} == {
        ("B", "profit_turn_down"), ("B", "negative_equity"),
        ("C", "profit_turn_up"), ("C", "balance_sheet_gap"),
    }

    by_b = {f.check: f for f in findings if f.isin == "B"}
    assert by_b["negative_equity"].claim == "Total equity was negative at the end of 2025."
    assert by_b["profit_turn_down"].claim == "Net income turned to loss in 2025."

    up = next(f for f in findings if f.isin == "C" and f.check == "profit_turn_up")
    assert up.claim == "Net income turned to profit in 2025."
    gap = next(f for f in findings if f.isin == "C" and f.check == "balance_sheet_gap")
    assert gap.claim == "The balance sheet does not add up in 2025."
    assert gap.figures == {"total_assets": 1000.0, "total_liabilities": 900.0, "total_equity": 50.0}


def test_a_three_month_row_is_ignored() -> None:
    table = pl.DataFrame([
        row("E", "EEE", "Income Statement", "Net income (loss)", date(2024, 3, 31), 50.0, months=3),
        row("E", "EEE", "Balance Sheet", "Total equity", date(2024, 3, 31), -100.0, months=3),
        row("E", "EEE", "Income Statement", "Net income (loss)", date(2025, 3, 31), -50.0, months=3),
        row("E", "EEE", "Balance Sheet", "Total equity", date(2025, 3, 31), -100.0, months=3),
    ])

    assert fundamental_findings(table) == []
