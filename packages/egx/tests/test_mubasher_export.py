"""Mubasher statement exports: parsing and ISIN matching.

Everything here is the sample from the task file -- no company data and no
file outside ``tmp_path``. No network.
"""

from __future__ import annotations

from datetime import date

import pytest

from egxdata.mubasher_export import identify, parse_export

SAMPLE = '''"Income Statement"
"Value in Millions (EGP)"
"Calendar Year","2025","2024","2023"
"From Date","01-Jan-2025","01-Jan-2024","01-Jan-2023"
"To Date","31-Dec-2025","31-Dec-2024","31-Dec-2023"
"Period Length","12 Months","12 Months","12 Months"
"Disclosure URL","https://ir.feedgfm.com/filecontent//2B88.pdf","https://ir.feedgfm.com/filecontent//E1A1.pdf","https://ir.feedgfm.com/filecontent//A7A8.pdf"
"Net interest income","107,699.63","91,064.22","52,929.66"
"Other expense","","(23,702.99)","(6,590.74)"
"Net Income (loss) after tax","82,258.82","55,256.73","29,668.87"
"Net income (loss)","82,238.85","55,196.39","29,634.54"
"Reported EPS, basic","18.250","16.390","8.590"
'''

NET_INCOME_ONLY = '''"Income Statement"
"Value in Millions (EGP)"
"Calendar Year","2025","2024"
"From Date","01-Jan-2025","01-Jan-2024"
"To Date","31-Dec-2025","31-Dec-2024"
"Period Length","12 Months","12 Months"
"Net Income (loss) after tax","1,000.00","1,000.00"
"Net income (loss)","500.00","500.00"
'''


def test_the_sample_is_scaled_signed_and_keeps_each_column() -> None:
    rows = parse_export(SAMPLE)

    # Other expense has a blank 2025 cell, so it contributes two rows, not three.
    assert len(rows) == 14
    assert {row.statement for row in rows} == {"Income Statement"}
    assert {row.currency for row in rows} == {"EGP"}

    interest = [row for row in rows if row.line == "Net interest income"]
    assert [row.value for row in interest] == pytest.approx(
        [107_699.63e6, 91_064.22e6, 52_929.66e6]
    )
    assert interest[0].period_from == date(2025, 1, 1)
    assert interest[0].period_to == date(2025, 12, 31)
    assert interest[0].months == 12
    assert interest[1].period_from == date(2024, 1, 1)
    assert interest[2].period_to == date(2023, 12, 31)
    assert interest[0].disclosure_url == "https://ir.feedgfm.com/filecontent//2B88.pdf"
    assert interest[1].disclosure_url == "https://ir.feedgfm.com/filecontent//E1A1.pdf"
    assert interest[2].disclosure_url == "https://ir.feedgfm.com/filecontent//A7A8.pdf"

    expense = [row for row in rows if row.line == "Other expense"]
    assert [row.value for row in expense] == pytest.approx([-23_702.99e6, -6_590.74e6])

    eps = [row for row in rows if row.line == "Reported EPS, basic"]
    assert [row.value for row in eps] == pytest.approx([18.250, 16.390, 8.590])


def test_other_scales_and_currencies_and_no_scale_line() -> None:
    thousands = '''"Balance Sheet"
"Value in Thousands (USD)"
"Calendar Year","2025"
"From Date","01-Jan-2025"
"To Date","31-Dec-2025"
"Period Length","12 Months"
"Total assets","1,234.50"
'''
    rows = parse_export(thousands)
    assert rows[0].value == pytest.approx(1_234_500.0)
    assert rows[0].currency == "USD"

    units = '''"Balance Sheet"
"Calendar Year","2025"
"From Date","01-Jan-2025"
"To Date","31-Dec-2025"
"Period Length","12 Months"
"Total assets","1,234.50"
'''
    rows = parse_export(units)
    assert rows[0].value == pytest.approx(1_234.50)
    assert rows[0].currency == ""


def test_an_unknown_layout_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown layout"):
        parse_export('"Something else"\n"Total","1"\n')


def test_identify_requires_one_isin_matching_at_least_two_periods() -> None:
    rows = parse_export(SAMPLE)
    unique = {
        "A": {
            (date(2025, 1, 1), date(2025, 12, 31)): [82_258_820_000.0],
            (date(2024, 1, 1), date(2024, 12, 31)): [55_256_730_000.0],
        },
        "B": {(date(2023, 1, 1), date(2023, 12, 31)): [29_668_870_000.0]},
    }
    assert identify(rows, unique) == "A"

    one_year = {"A": {(date(2025, 1, 1), date(2025, 12, 31)): [82_258_820_000.0]}}
    assert identify(rows, one_year) is None

    ambiguous = {
        "A": unique["A"],
        "B": unique["A"],
    }
    assert identify(rows, ambiguous) is None

    through_the_other_line = {"A": {
        (date(2025, 1, 1), date(2025, 12, 31)): [500_000_000.0],
        (date(2024, 1, 1), date(2024, 12, 31)): [500_000_000.0],
    }}
    assert identify(parse_export(NET_INCOME_ONLY), through_the_other_line) == "A"
