"""Insider bulletin parsing -- SYNTHETIC bulletins in EGX's two printed forms."""

from datetime import date

from trader.insiders import buying_starts, inline_trades, pdf_trades, role, side

INLINE = ("Company Name : Example Mills<br />Position : Board Member  <br />Type of Transaction : Buy<br />"
          "Volume : 30,000<br /><br />Company Name : Sample &amp; Sons<br />Position : Related Parties <br />"
          "Type of Transaction : Sell<br />Volume : 1,200<br /><br />Company Name : Broken Co<br />"
          "Position : Board Member<br />Type of Transaction : 25000<br />Volume : 5")

PDF = ("Company Name Position Transaction Volume \r\nExample Mills related parties for \r\ninsider sell 24400\r\n"
       "Long Name Holding For \r\nInvestment\r\nrelated parties for \r\nMajor Shareholder sell 1,000\r\n"
       "Sample Co insider buy 26\r\nSample Co Major Shareholder buy 229000\r\n"
       "Trading of Insiders, Major Shareholders & Their Related Parties on Listed \r\n"
       "Companies: Trading Session01/07/2026")


def test_the_inline_form_gives_one_row_per_complete_block() -> None:
    assert inline_trades(INLINE) == [
        {"company": "Example Mills", "position": "Board Member", "role": "insider", "side": "buy", "shares": 30000},
        {"company": "Sample & Sons", "position": "Related Parties", "role": "related", "side": "sell", "shares": 1200},
    ]


def test_the_pdf_form_keeps_wrapped_names_and_long_positions() -> None:
    rows = pdf_trades(PDF)
    assert [(r["company"], r["role"], r["side"], r["shares"]) for r in rows] == [
        ("Example Mills", "related", "sell", 24400),
        ("Long Name Holding For Investment", "related", "sell", 1000),
        ("Sample Co", "insider", "buy", 26),
        ("Sample Co", "major_holder", "buy", 229000),
    ]


def test_roles_and_sides_fold_the_printed_variants() -> None:
    assert [role(p) for p in ("Related partie", "relaties parties", "Company Managemnt", "Top Contributor",
                              "The Reward and Motivation System", "main shreholder", "Auditor")] == [
        "related", "related", "insider", "major_holder", "employee_scheme", "major_holder", "other"]
    assert (side(" Buy "), side("bbuy"), side("SELL"), side("25000")) == ("buy", "buy", "sell", None)


def test_a_buying_start_needs_a_quiet_90_days_and_buying_at_least_selling() -> None:
    d = date
    rows = [("A", d(2020, 1, 1), 100, 0),     # start
            ("A", d(2020, 2, 1), 50, 0),      # 31 days later: same episode
            ("A", d(2020, 6, 1), 10, 500),    # quiet since Feb but net seller: no start, yet it resets the gap
            ("A", d(2020, 7, 1), 100, 0),     # 30 days after a buy: no start
            ("A", d(2020, 12, 1), 100, 0),    # 153 days after the last buy: start
            ("B", d(2020, 3, 1), 0, 900),     # sells only: never an event
            ("B", d(2020, 3, 2), 5, 5)]       # equal: start
    assert buying_starts(rows) == [("A", d(2020, 1, 1)), ("A", d(2020, 12, 1)), ("B", d(2020, 3, 2))]


def test_the_pdf_form_reads_every_printed_variant_without_swallowing_rows() -> None:
    text = ("Company Name Position Transa Volume Alpha Pharma related parties of insider buy 10 "
            "Beta Hotels main sharholder sell 82,732 Beta Hotels main shareholder buy 5 "
            "Gamma Housing ESOP Sell 5247541 Delta Bank insider sold 3731 "
            "Epsilon Fund related parties of main shareholder buy 500000 Zeta Co major shareholder bought 7 "
            "Trading of Insiders, Major Shareholders & Their Related Parties on Listed Companies: Trading Session 15/12/2026")
    rows = pdf_trades(text)
    assert [(r["company"], r["role"], r["side"], r["shares"]) for r in rows] == [
        ("Alpha Pharma", "related", "buy", 10),
        ("Beta Hotels", "major_holder", "sell", 82732),
        ("Beta Hotels", "major_holder", "buy", 5),
        ("Gamma Housing", "employee_scheme", "sell", 5247541),
        ("Delta Bank", "insider", "sell", 3731),
        ("Epsilon Fund", "related", "buy", 500000),
        ("Zeta Co", "major_holder", "buy", 7),
    ]
