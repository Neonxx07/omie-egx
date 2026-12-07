from __future__ import annotations

from datetime import date

from trader.buybacks import isins, kind, program_starts


def test_kind_reads_the_heading_first() -> None:
    assert kind("Release from X (X.CA) Regarding the Purchase of Treasury Stocks") == "buy"
    assert kind("Release from X (X.CA) Regarding the Sale of Treasury Stocks") == "sale"
    assert kind("Trading of Insiders, Major Shareholders & Their Related Parties") == "insider_bulletin"
    assert kind("Release from X Regarding Decisions of the BoD Meeting") == "other"


def test_a_vague_heading_is_decided_by_the_text_english_then_arabic() -> None:
    vague = "Release from X (X.CA) Concerning Treasury Stocks"
    assert kind(vague, content="Name<br />Content : <br />Release regarding the purchase of treasury stocks") == "buy"
    assert kind(vague, content="Content : selling treasury stocks") == "sale"
    assert kind(vague, content="Content : a form", content_ar="مضمون الاعلان : بيان بشأن شراء أسهم خزينة") == "buy"
    assert kind(vague, content="Content : a form", content_ar="مضمون الاعلان : بيع أسهم خزينة") == "sale"
    assert kind(vague, content="Content : the purchase and sale of treasury stocks") == "unclear"
    assert kind(vague, content="Content : a form") == "unclear"
    # the company name before the 'Content' marker never decides ("Buyer Holding" is a name)
    assert kind(vague, content="Company Name : Buyer Holding<br />Content : a form") == "unclear"


def test_an_arabic_only_treasury_heading_is_still_a_treasury_notice() -> None:
    assert kind("Release from X", heading_ar="بيان بشأن أسهم الخزينة",
                content_ar="مضمون : شراء أسهم خزينة") == "buy"


def test_isins_takes_the_field_and_the_text_once_each() -> None:
    assert isins("EGS69082C013", "ISIN Code : EGS69082C013 - EGS69081C023<br>") == ["EGS69082C013", "EGS69081C023"]
    assert isins(None, None) == []


def test_a_program_starts_after_ninety_quiet_days() -> None:
    buys = [("A", date(2024, 1, 1)), ("A", date(2024, 1, 2)), ("A", date(2024, 3, 31)),   # 89 days: same program
            ("A", date(2024, 7, 1)),                                                       # 92 days quiet: new
            ("B", date(2024, 1, 2)), ("B", date(2024, 1, 2))]                              # duplicates count once
    assert program_starts(buys) == [("A", date(2024, 1, 1)), ("A", date(2024, 7, 1)), ("B", date(2024, 1, 2))]
