"""Insider bulletin parsing -- SYNTHETIC bulletins in EGX's two printed forms."""

from trader.insiders import inline_trades, pdf_trades, role, side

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
