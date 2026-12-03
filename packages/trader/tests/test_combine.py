"""The combine table (trader.combine) — SYNTHETIC statements and announcements (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from trader.combine import FIELDS, as_of, combine


def _year_start(end: date) -> date:
    return date(end.year - 1, end.month, end.day) + timedelta(days=1)


def line(
    field: str,
    value: float,
    *,
    isin: str = "A",
    period_to: date = date(2023, 12, 31),
    months: int = 12,
    **kw: object,
) -> dict[str, object]:
    statement, name = FIELDS[field]
    return {
        "isin": isin,
        "statement": statement,
        "line": name,
        "period_from": _year_start(period_to),
        "period_to": period_to,
        "months": months,
        "value": value,
        **kw,
    }


def statements(rows: list[dict[str, object]]) -> pl.DataFrame:
    base: dict[str, object] = {
        "isin": "A",
        "ticker": "AAA",
        "statement": "Income Statement",
        "line": "Net income (loss)",
        "path": "",
        "period_from": date(2023, 1, 1),
        "period_to": date(2023, 12, 31),
        "months": 12,
        "value": 100.0,
        "currency": "Egyptian Pound",
        "disclosure_url": "",
        "file_sha256": "sha",
        "imported_at": "2024-03-01T10:00:00",
    }
    return pl.DataFrame([{**base, **row} for row in rows])


def announcement(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "isin": "A",
        "announced_at": "2024-03-05T09:00:00",
        "shape": "results",
        "scope": "consolidated",
        "period_start": "2023-01-01",
        "period_end": "2023-12-31",
        "net_profit": 100.0,
    }
    return {**base, **kw}


def announcements(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(rows)


def test_two_years_every_field_mapped_and_three_month_rows_ignored() -> None:
    rows: list[dict[str, object]] = []
    for i, field in enumerate(FIELDS):
        rows.append(line(field, 100.0 + i, period_to=date(2022, 12, 31), file_sha256=f"y22-{field}"))
        rows.append(line(field, 200.0 + i, period_to=date(2023, 12, 31), file_sha256=f"y23-{field}"))
    rows.append(line("total_assets", 999.0, period_to=date(2023, 12, 31), months=3))
    table = combine(statements(rows), announcements([]))

    assert table.height == 2
    assert table["fiscal_year_end"].to_list() == [date(2022, 12, 31), date(2023, 12, 31)]
    assert table["source_sha256"].to_list() == ["y22-net_income", "y23-net_income"]
    row = table.filter(pl.col("fiscal_year_end") == date(2023, 12, 31)).row(0, named=True)
    for i, field in enumerate(FIELDS):
        assert row[field] == 200.0 + i


def test_a_duplicate_line_is_the_copy_imported_last() -> None:
    rows = [
        line("net_income", 120.0, file_sha256="new", imported_at="2024-03-01T10:00:00"),
        line("net_income", 100.0, file_sha256="old", imported_at="2024-02-01T10:00:00"),
    ]
    row = combine(statements(rows), announcements([])).row(0, named=True)
    assert row["net_income"] == 120.0 and row["source_sha256"] == "new"


def test_known_at_is_the_earliest_results_announcement_for_the_year() -> None:
    rows = [line("net_income", 100.0), line("net_income", 200.0, isin="B")]
    anns = [
        announcement(announced_at="2024-04-01T10:00:00"),
        announcement(announced_at="2024-03-05T09:00:00"),
        announcement(announced_at="2023-09-01T09:00:00", period_start="2023-07-01"),  # half-year: not the year
        announcement(announced_at="2023-12-01T09:00:00", shape="dividend"),             # not a results form
    ]
    table = combine(statements(rows), announcements(anns))
    a = table.filter(pl.col("isin") == "A").row(0, named=True)
    b = table.filter(pl.col("isin") == "B").row(0, named=True)
    assert a["known_at"] == date(2024, 3, 5) and a["known_at_source"] == "egx_announcement"
    assert b["known_at"] == date(2024, 4, 9) and b["known_at_source"] == "fallback_100d"


def test_egx_net_profit_matches_in_thousands_is_false_at_ten_percent_off_and_null_when_missing() -> None:
    rows = [
        line("net_income", 500_000_000.0, isin="T"),
        line("net_income", 100.0, isin="F"),
        line("net_income", 100.0, isin="N"),
        line("net_income", 100.0, isin="Z"),
    ]
    anns = [
        announcement(isin="T", net_profit=500_000.0),   # thousands of pounds
        announcement(isin="F", net_profit=90.0),        # 10% off
        announcement(isin="Z", net_profit=None),
    ]
    table = combine(statements(rows), announcements(anns)).rows(named=True)
    by_isin = {row["isin"]: row for row in table}
    assert by_isin["T"]["egx_match"] is True
    assert by_isin["F"]["egx_match"] is False
    assert by_isin["N"]["egx_net_profit"] is None and by_isin["N"]["egx_match"] is None
    assert by_isin["Z"]["egx_net_profit"] is None and by_isin["Z"]["egx_match"] is None


def test_the_consolidated_scope_is_preferred_to_the_standalone_one() -> None:
    anns = [
        announcement(announced_at="2024-03-01T09:00:00", scope="standalone", net_profit=900.0),
        announcement(announced_at="2024-04-01T09:00:00", scope="consolidated", net_profit=100.0),
    ]
    row = combine(statements([line("net_income", 100.0)]), announcements(anns)).row(0, named=True)
    assert row["egx_net_profit"] == 100.0
    assert row["known_at"] == date(2024, 3, 1)      # the earliest announcement still dates the year


def test_shares_est_needs_a_positive_result_from_income_and_eps() -> None:
    rows = [
        line("net_income", 100.0, isin="A"), line("eps", 2.0, isin="A"),
        line("net_income", 100.0, isin="B"), line("eps", 0.0, isin="B"),
        line("net_income", 100.0, isin="C"),
    ]
    by_isin = {row["isin"]: row for row in combine(statements(rows), announcements([])).rows(named=True)}
    assert by_isin["A"]["shares_est"] == 50.0
    assert by_isin["B"]["shares_est"] is None
    assert by_isin["C"]["shares_est"] is None


def test_an_announcement_too_close_to_the_year_end_is_ignored() -> None:
    year_end = date(2023, 12, 31)
    too_soon = announcement(announced_at="2023-12-31T09:00:00")
    real = announcement(announced_at="2024-02-09T09:00:00")     # 40 days after the year end
    rows = [line("net_income", 100.0)]

    both = combine(statements(rows), announcements([too_soon, real])).row(0, named=True)
    assert both["known_at"] == date(2024, 2, 9)
    assert both["known_at_source"] == "egx_announcement"

    only_soon = combine(statements(rows), announcements([too_soon])).row(0, named=True)
    assert only_soon["known_at"] == year_end + timedelta(days=100)
    assert only_soon["known_at_source"] == "fallback_100d"


def test_as_of_hides_a_year_the_market_did_not_know_yet() -> None:
    rows = [line("net_income", 100.0, period_to=date(2022, 12, 31)), line("net_income", 200.0)]
    anns = [
        announcement(announced_at="2023-03-01T09:00:00", period_start="2022-01-01", period_end="2022-12-31"),
        announcement(announced_at="2024-05-01T09:00:00"),
    ]
    table = combine(statements(rows), announcements(anns))

    early = as_of(table, date(2023, 12, 31))
    assert early.height == 1 and early["fiscal_year_end"].to_list() == [date(2022, 12, 31)]
    later = as_of(table, date(2024, 6, 1))
    assert later.height == 1 and later["fiscal_year_end"].to_list() == [date(2023, 12, 31)]
    assert as_of(table, date(2022, 12, 31)).is_empty()
