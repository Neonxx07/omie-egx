"""D5 dividends: notice parsing, split scaling, total return. Made-up notices and prices."""

from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from warehouse.dividends import adjusted_amount, parse_notice, total_return


def _notice(heading: str, content: str) -> dict[str, object]:
    return {"code": 1, "dateStamp": "2026-07-09T10:00:00", "heading": heading, "content": content}


def test_cash_notice_in_dollars_with_ex_date() -> None:
    row = parse_notice(_notice(
        "B Investments Holding (BINV.CA) Declares Cash Dividends",
        "ISIN Code: EGS691T1C010 Reuters Code: BINV.CA Type of Dividend : Cash Coupon No. : 13 "
        "Dividend per Share: US $ 0.0305126121&nbsp; Payment Date : 26/07/2026 Dividend Date : 20/07/2026 "
        "Ex-Dividend Date : 21/07/2026"))
    assert row is not None
    assert (row["isin"], row["ticker"], row["kind"], row["currency"], row["coupon"]) == \
        ("EGS691T1C010", "BINV", "cash", "USD", 13)
    assert row["amount"] == pytest.approx(0.0305126121)
    assert (row["dividend_date"], row["ex_date"], row["payment_date"]) == \
        (date(2026, 7, 20), date(2026, 7, 21), date(2026, 7, 26))


def test_missing_ex_date_stays_missing_and_bonds_and_other_notices_are_skipped() -> None:
    row = parse_notice(_notice("Gourmet (GOUR.CA) Declares Cash Dividends",
                               "ISIN Code: EGS540S1C014 Dividend per Share : EGP 0.216914645 "
                               "Payment Date : 29/07/2026 Dividend Date : 26/07/2026"))
    assert row is not None and row["ex_date"] is None and row["currency"] == "EGP"
    assert parse_notice(_notice("Al Ahly Securitization Declares Bond Dividends for Coupon No. (7)",
                                "ISIN Code : EGB69801S292 Coupon Amount : EGP 1.60185")) is None
    assert parse_notice(_notice("Release Regarding Treasury Stocks", "ISIN Code : EGS696S1C016")) is None


def test_stock_dividend_is_new_shares_per_share() -> None:
    row = parse_notice(_notice("Heibco (HBCO.CA) Declares a Stock Dividends (SMEs Market)",
                               "ISIN Code: EGS23OD1C015 Stock Symbol (ticker): HBCO.CA Dividend: 0.8 Share for each "
                               "Underlying Share Dividend (Due) Date: 15/07/2026 Ex-Dividend Date: 16/07/2026"))
    assert row is not None and (row["kind"], row["amount"], row["ticker"]) == ("stock", 0.8, "HBCO")
    assert row["dividend_date"] == date(2026, 7, 15)


def test_only_later_splits_scale_the_amount() -> None:
    splits = [(date(2024, 2, 8), 1.1), (date(2025, 2, 20), 1.15)]
    assert adjusted_amount(2.0, date(2025, 1, 1), splits) == pytest.approx(2.0 / 1.15)
    assert adjusted_amount(2.0, date(2024, 1, 1), splits) == pytest.approx(2.0 / 1.1 / 1.15)
    assert adjusted_amount(2.0, date(2025, 2, 20), splits) == 2.0          # same day: already on the new scale


def test_total_return_adds_the_dividend_on_its_ex_session_only() -> None:
    closes = pl.DataFrame({"isin": ["A"] * 3, "trade_date": [date(2026, 1, d) for d in (4, 5, 6)],
                           "close": [10.0, 9.5, 9.5]})
    divs = pl.DataFrame({"isin": ["A"], "ex_session": [date(2026, 1, 5)], "amount_adj": [0.5]})
    out = total_return(closes, divs)
    assert out["price_index"].to_list() == pytest.approx([1.0, 0.95, 0.95])
    assert out["tr_index"].to_list() == pytest.approx([1.0, 1.0, 1.0])     # the drop is the dividend
    assert out["dividend"].to_list() == [0.0, 0.5, 0.0]
