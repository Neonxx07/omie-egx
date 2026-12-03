"""EGX Daily Report parser.

Most of these need no PDF: the parts that go wrong are value normalisation,
header-to-column mapping, and the reconciliation check, and all three are pure
functions over table-shaped input. The tests that do open a PDF skip when the
file is absent, so the suite stays runnable on a machine that holds no EGX
document.

Fixture data: SYNTHETIC — not market data; mirrors the layout of the EGX
Daily Report of 2026-08-24. Header cells, labels, number formats (thousands
separators, decimal places, percent signs, line breaks inside cells) are the
report's layout and are kept verbatim; every price, volume, value, trade
count, share count, capitalisation, index level and yield below is invented.
EGX's terms prohibit reproducing the report's content (docs/data-sources/egx.md).
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import pytest

from govdata.parsers.egx_daily import (
    ANNEX5_COLUMNS,
    INDEX_HEADER_CELLS,
    SECTION_MARKERS,
    StockRow,
    check_turnover,
    is_stock_table,
    map_columns,
    parse_daily_report,
    parse_index_table,
    to_date,
    to_number,
)

# Header layout is verbatim from the 2026-08-24 issue, line breaks included.
# It is layout, not data: it carries no figures.
ANNEX5_HEADER = [
    "#", "Stock Name", "CR", "Open\nPrice", "Max\nPrice", "Min\nPrice",
    "Max in\n52Wks", "Min in\n52Wks", "Close\nPrice", "%\nChg.",
    "EGP Value\nTraded", "% of\nTotal", "Volume\nTraded\n(Shares)", "# of\nTrades",
    "No. Listed\nShares", "Market Capital\nin EGP", "Paid Capital in\nEGP",
    "Trailing\nP/E", "Sector\nP/E", "DY%", "EGP Net Profit",
    "Net Profit\nDate", "Last Coupon", "Pay Date",
]

# SYNTHETIC — not market data; mirrors the layout of the EGX Daily Report of
# 2026-08-24. The name, currency code and dates are identifiers and kept; each
# cell keeps the printed format of its column ("101.250" three decimals,
# "102.4" one, "118.73" two, "2.9%" with its sign, comma-grouped integers).
# The invented figures are internally consistent the way the report's are:
# market capital = close x listed shares, paid capital = listed shares x 10
# (par), DY% = last coupon / close.
CIB_ROW = [
    "3", "Commercial International\nBank-Egypt (CIB)", "EGP", "101.250", "102.4",
    "100.9", "118.73", "77.6", "101.870", "0.61", "250,762,516", "2.9%",
    "2,468,135", "2,744", "2,617,450,300", "266,639,662,061", "26,174,503,000",
    "6.12", "5.48", "4.42", "43,566,210,000", "31/12/2025", "4.50 EGP", "09/04/2026",
]


# ---- value normalisation ----------------------------------------------


def test_thousands_separators_and_percents_are_stripped() -> None:
    assert to_number("250,762,516") == 250762516.0
    assert to_number("2.9%") == 2.9
    assert to_number("-12.47") == -12.47


def test_parenthesised_values_are_negative() -> None:
    """How the investor-flow tables write negatives. Read as positive, a net
    seller becomes a net buyer."""
    assert to_number("(48.3)") == -48.3
    assert to_number("(13,904.6)") == -13904.6


def test_a_blank_cell_is_none_not_zero() -> None:
    """A stock with no P/E and a stock with a P/E of zero are different facts.
    Collapsing them invents data."""
    assert to_number("") is None
    assert to_number(None) is None
    assert to_number("   ") is None
    assert to_number("0") == 0.0


def test_dates_parse_in_the_report_convention() -> None:
    assert to_date("31/12/2025") == date(2025, 12, 31)
    assert to_date("") is None
    assert to_date("2025-12-31") is None, "ISO input is not this report's format"


# ---- column mapping ----------------------------------------------------


def test_columns_are_mapped_from_the_header_not_by_position() -> None:
    columns = map_columns(ANNEX5_HEADER)

    assert columns["name"] == 1
    assert columns["currency"] == 2
    assert columns["open"] == 3
    assert columns["close"] == 8
    assert columns["value_traded"] == 10


def test_the_positional_mapping_that_looks_right_and_is_not() -> None:
    """The specific failure this module exists to prevent.

    A parser that assumes ``row[2]`` is the open price reads the *currency
    code*, and ``row[7]`` — a plausible guess for close — is the 52-week low.
    It does not raise. It produces prices that look like prices.
    """
    columns = map_columns(ANNEX5_HEADER)

    assert CIB_ROW[2] == "EGP", "position 2 is the currency, not a price"
    assert CIB_ROW[7] == "77.6", "position 7 is the 52-week low"
    assert CIB_ROW[columns["close"]] == "101.870", "the header knows where close is"
    assert to_number(CIB_ROW[columns["low_52w"]]) == 77.6


def test_the_bond_annexes_are_not_mistaken_for_stock_tables() -> None:
    """Annex 6 has an ISIN and a name but no close and no traded value.
    Without this, 500-plus bond rows join the equity universe."""
    bond_header = [
        "#", "ISIN", "Bond Name", "CR", "Issue Date", "Maturity\nDate",
        "Coupons", "CP Rate\n%", "EGP Issue Size",
    ]

    assert is_stock_table(map_columns(ANNEX5_HEADER)) is True
    assert is_stock_table(map_columns(bond_header)) is False


def test_every_declared_column_has_a_distinct_target_field() -> None:
    assert len(set(ANNEX5_COLUMNS.values())) == len(ANNEX5_COLUMNS)


# ---- indices -----------------------------------------------------------


def test_the_index_table_is_found_by_its_header_cells() -> None:
    """The "Market Indices" banner is an image in this PDF, so no text rule
    can find it. The table's own header is text."""
    assert INDEX_HEADER_CELLS == {"index", "open", "high", "low", "close", "change"}


def test_index_rows_parse_including_the_bond_index_with_no_high_or_low() -> None:
    """EGX T Bonds prints open, close and change only. Read positionally, its
    close lands in `high` and its change in `low`.

    Rows are SYNTHETIC — not market data; mirrors the layout of the EGX Daily
    Report of 2026-08-24 (index names, comma-grouped levels, two decimals,
    signed percent change, and the bond index's three-value row).
    """
    quotes = parse_index_table(
        [
            ["EGX30 (EGP)", "41,872.15", "42,018.40", "41,705.92", "41,733.58", "-0.27%"],
            ["EGX T Bonds", "1,936.27", "1,934.91", "-0.07%"],
        ]
    )

    assert quotes[0].close == 41733.58
    assert quotes[0].change_pct == -0.27
    assert quotes[1].close == 1934.91
    assert quotes[1].change_pct == -0.07
    assert quotes[1].high is None


# ---- reconciliation ----------------------------------------------------


def stock(value: float, market: str = "MAIN") -> StockRow:
    return StockRow(
        page=1, page_label=None,
        market=market, rank=None, name="X", currency="EGP", open=None, high=None,
        low=None, high_52w=None, low_52w=None, close=1.0, change_pct=None,
        value_traded=value, volume_traded=None, trades=None, listed_shares=None,
        market_cap=None, paid_capital=None, trailing_pe=None, sector_pe=None,
        dividend_yield=None, net_profit=None, net_profit_date=None,
    )


def test_turnover_reconciles_against_the_reports_own_total() -> None:
    check = check_turnover([stock(1_000.0), stock(2_000.0)], stated_total=3_000.0)

    assert check.passed is True
    assert check.relative_error == pytest.approx(0.0)


def test_a_partial_parse_fails_the_reconciliation() -> None:
    """The point of the check. Silently dropping rows still yields a
    plausible CSV; it does not still match a published total."""
    check = check_turnover([stock(1_000.0)], stated_total=3_000.0)

    assert check.passed is False
    assert check.relative_error == pytest.approx(2 / 3)


def test_a_missing_stated_total_is_not_a_pass() -> None:
    """Same rule as the benchmark anchors: an unrun check is not a passed
    check."""
    check = check_turnover([stock(1_000.0)], stated_total=None)

    assert check.passed is False
    assert "not a pass" in check.note


def test_section_markers_separate_the_two_boards() -> None:
    assert set(SECTION_MARKERS.values()) == {"MAIN", "SME"}


# ---- the operator's own copy of the document ---------------------------
#
# The PDF is never committed (EGX's terms prohibit redistribution), and
# neither are the figures read from it. The structural test below asserts
# only layout facts (page count, row counts) and cross-column identities
# that hold for any issue. The exact-value test reads the operator's recorded
# figures from a local, git-ignored JSON file (under egx_data/, see
# .gitignore) and skips when that file is absent.

REAL_PDF = os.environ.get(
    "EGX_DAILY_PDF", str(Path.home() / "Downloads" / "DiscDoc_ID1022_24-Aug-2026_ENG.pdf")
)

#: Keys: egx30_close, egx30_change_pct, cib_close, cib_listed_shares.
REAL_EXPECTED = os.environ.get(
    "EGX_DAILY_EXPECTED",
    str(
        Path(__file__).resolve().parents[3]
        / "egx_data" / "expected" / "egx_daily_2026-08-24.json"
    ),
)


@pytest.mark.skipif(not Path(REAL_PDF).exists(), reason="EGX daily report PDF not present")
def test_the_real_report_parses_and_reconciles() -> None:
    """End to end on the 2026-08-24 issue.

    The turnover assertion is the substantive one: it cannot pass unless the
    right rows were found on the right pages and read from the right columns.
    The bracketing and market-capital identities catch a column read from the
    wrong position without pinning any figure in this repository.
    """
    report = parse_daily_report(REAL_PDF)

    assert report.provenance.trading_date == date(2026, 8, 24)
    assert report.provenance.pdf_pages == 57

    egx30 = next(q for q in report.indices if q.name.startswith("EGX30 "))
    assert egx30.close is not None and egx30.change_pct is not None
    assert egx30.low is not None and egx30.high is not None
    assert egx30.low <= egx30.close <= egx30.high

    main = [s for s in report.stocks if s.market == "MAIN"]
    sme = [s for s in report.stocks if s.market == "SME"]
    assert len(main) == 220, "214 ranked rows plus the 6 multi-ISIN rows"
    assert len(sme) == 14

    assert report.turnover_check is not None
    assert report.turnover_check.passed is True
    assert report.completeness["complete"] is True
    assert report.completeness["rows_rejected"] == 0

    cib = next(s for s in main if "Commercial International Bank" in s.name)
    assert cib.currency == "EGP"
    assert cib.close is not None and cib.listed_shares is not None
    assert cib.low is not None and cib.high is not None
    assert cib.low <= cib.close <= cib.high
    assert cib.market_cap == pytest.approx(cib.close * cib.listed_shares, rel=1e-9)


@pytest.mark.skipif(
    not (Path(REAL_PDF).exists() and Path(REAL_EXPECTED).exists()),
    reason="EGX daily report PDF or the operator's local expected values not present",
)
def test_the_real_report_matches_the_operators_recorded_values() -> None:
    """The exact figures, checked against values the operator recorded from
    the printed report and keeps outside version control."""
    expected = json.loads(Path(REAL_EXPECTED).read_text(encoding="utf-8"))
    report = parse_daily_report(REAL_PDF)

    egx30 = next(q for q in report.indices if q.name.startswith("EGX30 "))
    assert egx30.close == expected["egx30_close"]
    assert egx30.change_pct == expected["egx30_change_pct"]

    main = [s for s in report.stocks if s.market == "MAIN"]
    cib = next(s for s in main if "Commercial International Bank" in s.name)
    assert cib.close == expected["cib_close"]
    assert cib.currency == "EGP"
    assert cib.listed_shares == expected["cib_listed_shares"]


# ---- regressions found in the 2026-08-25 review -------------------------


def test_every_declared_column_is_actually_mapped_from_the_real_header() -> None:
    """Found by review. (The header layout is verbatim from the report; it
    holds no figures, and all row figures in this module are synthetic.) ``dividend_yield`` keyed on the fragment "dy", the
    header cell is "DY%", and the short-fragment guard required an exact
    match -- so all 234 securities returned None, indistinguishable from a
    report that stated no yields."""
    from govdata.parsers.egx_daily import unmapped_columns

    columns = map_columns(ANNEX5_HEADER)

    assert unmapped_columns(columns) == [], "a header change must be a named gap"
    assert "dividend_yield" in columns


def test_the_dividend_yield_column_is_read() -> None:
    columns = map_columns(ANNEX5_HEADER)

    assert to_number(CIB_ROW[columns["dividend_yield"]]) == 4.42
