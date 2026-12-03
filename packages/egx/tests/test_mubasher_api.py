"""Mubasher API statement answers: parsing the tree and its scale.

Everything here is the sample from the task file or a made-up variant of it --
no company data, no file outside the process, no network.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from egxdata.mubasher_export import (
    STATEMENT_KINDS,
    is_quarterly_summary,
    parse_api_tree,
    parse_export,
    parse_quarterly,
    scale_from_url,
    statement_kind,
)

API = "https://english.mubasher.info/api/v1/tadawuly/companyFinancials/v2/financials"
URL = f"{API}/balance-sheet?companyId=13337&from=2016&to=2026&viewType=A&amountScaleEnum=MILLION&periodBasis=C"

QUARTERLY_URL = (
    "https://english.mubasher.info/api/v1/tadawuly/companyFinancials/financials/13337"
    "?from=2022-01-01&to=2026-12-31&viewType=Q&amountScaleEnum=MILLION"
)

QUARTERLY: dict[str, Any] = {
    "status": 200,
    "message": "ok",
    "data": {
        "ratios": [{"name": "Gross margin", "value": "20.0"}],
        "dateString": "14-Nov-2026",
        "sector": "Banks",
        "netIncome": [
            {"time": "Q2 2026", "value": "21491.37"},
            {"time": "Q1 2026", "value": "17822.09"},
            {"time": "Q4 2025", "value": "(120.50)"},
            {"time": "Q3 2025", "value": ""},
            {"time": "Q2 2025", "value": None},
        ],
        "totalAssets": [{"time": "Q2 2026", "value": "1442494.12"}],
        "totalEquity": [],
        "operatingIncomeRevenue": [{"time": "Q2 2026", "value": "40000.00"}],
        "cashFlowFromOperatingActivities": [{"time": "Q2 2026", "value": "-5000.00"}],
        "cashFlowFromInvestingActivities": [],
        "pb_Ratio": 2.0,
        "pe_Ratio": 5.0,
    },
}

SAMPLE: dict[str, Any] = {
    "status": 200,
    "message": "ok",
    "data": [
        {"name": "Calendar Year", "level": 0, "values": ["2025", "2024"], "children": []},
        {"name": "From Date", "level": 0, "values": ["01-Jan-2025", "01-Jan-2024"], "children": []},
        {"name": "To Date", "level": 0, "values": ["31-Dec-2025", "31-Dec-2024"], "children": []},
        {"name": "Period Length", "level": 0, "values": ["12 Months", "12 Months"], "children": []},
        {
            "name": "Disclosure URL",
            "level": 0,
            "values": ["https://a.pdf", "https://b.pdf"],
            "children": [],
        },
        {
            "name": "Total Assets",
            "level": 1,
            "values": ["1442494.12", "1300000.00"],
            "children": [
                {
                    "name": "Net loans",
                    "level": 3,
                    "values": ["542394.54", ""],
                    "children": [
                        {
                            "name": "(Loan loss allowances)",
                            "level": 4,
                            "values": ["(38306.47)", "(30000.00)"],
                            "children": [],
                        }
                    ],
                }
            ],
        },
    ],
}


def _answer(
    lines: list[dict[str, Any]],
    *,
    year_header: str = "Calendar Year",
    status: int = 200,
) -> bytes:
    """One made-up answer with one period column and the given line items."""
    data: list[dict[str, Any]] = [
        {"name": year_header, "level": 0, "values": ["2025"], "children": []},
        {"name": "From Date", "level": 0, "values": ["01-Jan-2025"], "children": []},
        {"name": "To Date", "level": 0, "values": ["31-Dec-2025"], "children": []},
        {"name": "Period Length", "level": 0, "values": ["12 Months"], "children": []},
        {"name": "Disclosure URL", "level": 0, "values": ["https://a.pdf"], "children": []},
        *lines,
    ]
    return json.dumps({"status": status, "message": "ok", "data": data}).encode()


def test_the_sample_is_scaled_signed_and_keeps_the_nesting() -> None:
    rows = parse_api_tree(json.dumps(SAMPLE).encode(), URL, "EGP")

    assert len(rows) == 5  # Net loans has a blank 2024 cell, so it adds one row
    assert {row.statement for row in rows} == {"Balance Sheet"}
    assert {row.currency for row in rows} == {"EGP"}
    assert {row.line for row in rows} == {
        "Total Assets",
        "Net loans",
        "(Loan loss allowances)",
    }
    assert [row.path for row in rows] == [
        "Total Assets",
        "Total Assets",
        "Total Assets > Net loans",
        "Total Assets > Net loans > (Loan loss allowances)",
        "Total Assets > Net loans > (Loan loss allowances)",
    ]

    assets = [row for row in rows if row.line == "Total Assets"]
    assert [row.value for row in assets] == pytest.approx([1_442_494.12e6, 1_300_000.00e6])
    assert assets[0].period_from == date(2025, 1, 1)
    assert assets[0].period_to == date(2025, 12, 31)
    assert assets[0].months == 12
    assert assets[0].disclosure_url == "https://a.pdf"
    assert assets[1].period_from == date(2024, 1, 1)
    assert assets[1].disclosure_url == "https://b.pdf"

    loans = [row for row in rows if row.line == "Net loans"]
    assert [row.value for row in loans] == pytest.approx([542_394.54e6])
    assert loans[0].period_from == date(2025, 1, 1)

    allowances = [row for row in rows if row.line == "(Loan loss allowances)"]
    assert [row.value for row in allowances] == pytest.approx([-38_306.47e6, -30_000.00e6])
    assert allowances[1].period_from == date(2024, 1, 1)
    assert allowances[1].period_to == date(2024, 12, 31)
    assert allowances[1].disclosure_url == "https://b.pdf"


def test_the_scale_comes_from_the_url_and_eps_is_never_scaled() -> None:
    thousands = URL.replace("MILLION", "THOUSAND")
    rows = parse_api_tree(
        _answer([{"name": "Total Assets", "level": 1, "values": ["1234.50"], "children": []}]),
        thousands,
        "",
    )
    assert rows[0].value == pytest.approx(1_234_500.0)

    no_scale = URL.split("&amountScaleEnum", 1)[0]
    rows = parse_api_tree(
        _answer([{"name": "Total Assets", "level": 1, "values": ["1234.50"], "children": []}]),
        no_scale,
        "",
    )
    assert rows[0].value == pytest.approx(1_234.50)

    rows = parse_api_tree(
        _answer(
            [
                {"name": "Reported EPS, basic", "level": 1, "values": ["18.250"], "children": []},
                {"name": "Net income per share", "level": 2, "values": ["2.500"], "children": []},
            ]
        ),
        URL,
        "EGP",
    )
    assert [row.value for row in rows] == pytest.approx([18.250, 2.500])

    fiscal = parse_api_tree(
        _answer(
            [{"name": "Total Assets", "level": 1, "values": ["1000"], "children": []}],
            year_header="Fiscal Year",
        ),
        URL,
        "EGP",
    )
    assert [row.value for row in fiscal] == pytest.approx([1_000e6])


def test_bad_answers_are_refused_rather_than_guessed() -> None:
    with pytest.raises(ValueError, match="status"):
        parse_api_tree(
            _answer(
                [{"name": "Total Assets", "level": 1, "values": ["1"], "children": []}],
                status=500,
            ),
            URL,
            "EGP",
        )

    for kind, statement in STATEMENT_KINDS.items():
        assert statement_kind(f"{API}/{kind}?companyId=13337") == kind
        assert statement_kind(f"{API}/{kind}") == kind
    assert statement_kind(f"{API}/initialData?companyId=13337") is None
    assert statement_kind("https://english.mubasher.info/markets/EGX/stocks/COMI") is None

    assert scale_from_url(f"{API}/balance-sheet") == 1.0
    assert scale_from_url(f"{API}/balance-sheet?amountScaleEnum=ONE") == 1.0
    assert scale_from_url(f"{API}/balance-sheet?amountScaleEnum=THOUSAND") == 1_000.0
    assert scale_from_url(f"{API}/balance-sheet?amountScaleEnum=MILLION") == 1_000_000.0
    with pytest.raises(ValueError, match="amountScaleEnum"):
        scale_from_url(f"{API}/balance-sheet?amountScaleEnum=BILLION")


def test_a_csv_export_row_has_no_path() -> None:
    export = (
        '"Income Statement"\n'
        '"Value in Millions (EGP)"\n'
        '"Calendar Year","2025"\n'
        '"From Date","01-Jan-2025"\n'
        '"To Date","31-Dec-2025"\n'
        '"Period Length","12 Months"\n'
        '"Total","1.00"\n'
    )
    rows = parse_export(export)
    assert [row.path for row in rows] == [""]


def test_the_quarterly_sample_is_scaled_signed_and_skips_missing_values() -> None:
    rows = parse_quarterly(json.dumps(QUARTERLY).encode(), QUARTERLY_URL)

    net = [row for row in rows if row.series == "netIncome"]
    assert [(row.year, row.quarter) for row in net] == [(2026, 2), (2026, 1), (2025, 4)]
    assert [row.value for row in net] == pytest.approx(
        [21_491.37e6, 17_822.09e6, -120.50e6]
    )

    # The ratios and the two price ratios are not series this module loads.
    assert {row.series for row in rows} == {
        "netIncome",
        "totalAssets",
        "operatingIncomeRevenue",
        "cashFlowFromOperatingActivities",
    }
    assets = [row for row in rows if row.series == "totalAssets"]
    assert assets[0].value == pytest.approx(1_442_494.12e6)
    assert assets[0].year == 2026
    assert assets[0].quarter == 2


def test_only_the_quarterly_view_is_a_quarterly_summary() -> None:
    assert is_quarterly_summary(QUARTERLY_URL)
    assert not is_quarterly_summary(QUARTERLY_URL.replace("viewType=Q", "viewType=A"))
    assert not is_quarterly_summary(
        f"{API}/balance-sheet?companyId=13337&from=2016&to=2026&viewType=Q"
    )
    assert not is_quarterly_summary("https://english.mubasher.info/markets/EGX/stocks/COMI")


def test_a_bad_quarterly_answer_is_refused_rather_than_guessed() -> None:
    with pytest.raises(ValueError, match="status"):
        parse_quarterly(
            json.dumps({"status": 500, "data": {"netIncome": []}}).encode(),
            QUARTERLY_URL,
        )
    with pytest.raises(ValueError, match="data"):
        parse_quarterly(json.dumps({"status": 200}).encode(), QUARTERLY_URL)
    with pytest.raises(ValueError, match="time"):
        parse_quarterly(
            json.dumps(
                {"data": {"netIncome": [{"time": "2026-Q2", "value": "1.0"}]}}
            ).encode(),
            QUARTERLY_URL,
        )
