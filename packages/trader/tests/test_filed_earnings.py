"""Filed TTM earnings (trader.filed_earnings) — SYNTHETIC forms shaped like EGX's (test-only)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from trader.filed_earnings import filed_earnings, pe_check


def _forms(root: Path, rows: list[dict[str, object]]) -> None:
    d = root / "silver" / "statement_announcements"
    d.mkdir(parents=True)
    base = {"comparative_net_profit": None, "currency": "Egyptian Pound", "scope": "consolidated"}
    pl.DataFrame([{**base, **r} for r in rows]).write_parquet(d / "statement_announcements.parquet")


def form(isin: str, start: str, end: str, profit: float, **kw: object) -> dict[str, object]:
    return {"isin": isin, "announced_at": f"{end}T10:00:00", "period_start": start, "period_end": end,
            "net_profit": profit, **kw}


def test_ttm_is_fy_plus_ytd_minus_the_same_ytd_a_year_earlier(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2024-01-01", "2024-12-31", 979.0), form("A", "2025-01-01", "2025-06-30", 190.0),
                      form("A", "2025-01-01", "2025-12-31", 356.0), form("A", "2026-01-01", "2026-06-30", 147.5)])
    e = filed_earnings(tmp_path)["A"]
    assert e.fy_egp == 356.0 and e.ttm_egp == pytest.approx(356.0 + 147.5 - 190.0) and "FY2025" in e.basis
    ttm_pe, warn = pe_check(2810.0, 3.06, e)
    assert ttm_pe == pytest.approx(2810 / 313.5) and warn and "different year" in warn


def test_the_forms_own_comparative_fills_a_missing_earlier_form(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2025-01-01", "2025-12-31", 356.0),
                      form("A", "2026-01-01", "2026-06-30", 147.5, comparative_net_profit=190.0)])
    e = filed_earnings(tmp_path)["A"]
    assert e.ttm_egp == pytest.approx(313.5) and "comparative" in e.basis


def test_the_group_figure_wins_over_a_parent_only_form_filed_later(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2025-01-01", "2025-12-31", 100.0, scope="consolidated"),
                      {**form("A", "2025-01-01", "2025-12-31", 900.0, scope="standalone"),
                       "announced_at": "2025-12-31T10:08:00"}])
    assert filed_earnings(tmp_path)["A"].fy_egp == 100.0


def test_without_the_pieces_nothing_is_estimated(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2026-01-01", "2026-06-30", 147.5)])
    e = filed_earnings(tmp_path)["A"]
    assert e.ttm_egp is None and "no FY2025" in e.basis and pe_check(1000.0, 5.0, e) == (None, None)


def test_a_dollar_filer_without_a_rate_is_said_not_summed(tmp_path: Path) -> None:
    _forms(tmp_path, [form("V", "2025-01-01", "2025-12-31", 186.0, currency="US Dollar")])
    e = filed_earnings(tmp_path)["V"]
    assert e.ttm_egp is None and "no EGP rate" in e.basis and e.currency == "US Dollar"


def test_a_twelve_month_loss_warns_about_egx_pe(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2025-01-01", "2025-12-31", 100.0), form("A", "2025-01-01", "2025-06-30", 80.0),
                      form("A", "2026-01-01", "2026-06-30", -50.0)])
    e = filed_earnings(tmp_path)["A"]
    assert e.ttm_egp == pytest.approx(-30.0)
    assert pe_check(1000.0, 4.0, e)[1] is not None and "loss" in str(pe_check(1000.0, 4.0, e)[1])


def test_a_form_too_old_to_stand_for_twelve_months_is_said(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2022-01-01", "2022-12-31", 100.0), form("A", "2022-01-01", "2022-09-30", 80.0),
                      form("A", "2023-01-01", "2023-09-30", 90.0)])
    e = filed_earnings(tmp_path)["A"]
    ttm_pe, warn = pe_check(1000.0, 5.0, e)
    assert ttm_pe is None and warn and "too old" in warn


# --- Corrections of 2026-11-07 (roadmap verification): fiscal years, impossible forms, one basis, point in time.

def test_a_june_fiscal_year_is_read_from_the_companys_own_forms(tmp_path: Path) -> None:
    # EAST's shape: years to 30 June, half-years to 31 December (42 filers close their year in June).
    _forms(tmp_path, [form("E", "2023-07-01", "2024-06-30", 9181.5), form("E", "2024-07-01", "2024-12-31", 5382.3),
                      form("E", "2024-07-01", "2025-06-30", 9710.7), form("E", "2025-07-01", "2025-12-31", 6048.7)])
    e = filed_earnings(tmp_path)["E"]
    assert e.ttm_egp == pytest.approx(9710.7 + 6048.7 - 5382.3) and "FY2024/25" in e.basis
    assert e.fy_end == date(2025, 6, 30) and e.fy_egp == pytest.approx(9710.7)


def test_a_form_announced_before_its_period_ends_is_never_used(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2025-01-01", "2025-12-31", 356.0),
                      {**form("A", "2026-01-01", "2026-09-30", 999.0), "announced_at": "2026-05-29T11:35:57"}])
    e = filed_earnings(tmp_path)["A"]
    assert e.ttm_egp == pytest.approx(356.0) and e.ytd_end == date(2025, 12, 31)


def test_as_of_sees_only_the_forms_announced_by_then(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2024-01-01", "2024-06-30", 400.0), form("A", "2024-01-01", "2024-12-31", 979.0),
                      form("A", "2025-01-01", "2025-06-30", 190.0), form("A", "2025-01-01", "2025-12-31", 356.0)])
    assert filed_earnings(tmp_path, as_of=date(2025, 7, 1))["A"].ttm_egp == pytest.approx(979.0 + 190.0 - 400.0)
    assert filed_earnings(tmp_path)["A"].ttm_egp == pytest.approx(356.0)
    assert "A" not in filed_earnings(tmp_path, as_of=date(2024, 6, 29))


def test_bases_are_never_mixed_and_a_unit_slip_is_not_used(tmp_path: Path) -> None:
    # EAST, half to 2025-12-31: the group form reads 6.05 million against 6.05 billion on the company's own.
    _forms(tmp_path, [form("E", "2024-07-01", "2024-12-31", 5382.3e6, scope="standalone"),
                      form("E", "2024-07-01", "2025-06-30", 9710.7e6, scope="standalone"),
                      form("E", "2025-07-01", "2025-12-31", 6048.7e6, scope="standalone",
                           comparative_net_profit=5382.3e6),
                      {**form("E", "2025-07-01", "2025-12-31", 6.0485e6, comparative_net_profit=5.3823e6),
                       "announced_at": "2026-08-06T14:57:13"}])
    e = filed_earnings(tmp_path)["E"]
    assert e.scope == "company" and e.ttm_egp == pytest.approx((9710.7 + 6048.7 - 5382.3) * 1e6)


def test_a_comparative_that_disagrees_with_the_earlier_form_builds_nothing(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2024-01-01", "2024-06-30", 190.0), form("A", "2024-01-01", "2024-12-31", 356.0),
                      form("A", "2025-01-01", "2025-06-30", 147.5, comparative_net_profit=0.19)])
    e = filed_earnings(tmp_path)["A"]
    assert e.ttm_egp is None and "disagree" in e.basis
    assert pe_check(1000.0, 5.0, e) == (None, None)


def test_stand_alone_quarter_forms_are_not_taken_for_the_year_to_date(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2025-01-01", "2025-06-30", 190.0), form("A", "2025-01-01", "2025-12-31", 356.0),
                      form("A", "2026-01-01", "2026-06-30", 147.5), form("A", "2026-04-01", "2026-06-30", 60.0),
                      form("A", "2026-07-01", "2026-09-30", 80.0)])
    e = filed_earnings(tmp_path)["A"]
    assert e.ttm_egp == pytest.approx(356.0 + 147.5 - 190.0) and e.ytd_end == date(2026, 6, 30)


def test_dollar_forms_are_converted_at_the_rate_in_force_on_as_of(tmp_path: Path) -> None:
    import duckdb

    root = tmp_path / "egx_data"
    _forms(root, [form("V", "2025-01-01", "2025-12-31", 186.0, currency="US Dollar")])
    with duckdb.connect(str(tmp_path / "omie_egx.duckdb")) as con:
        con.execute("create table macro_observations (series_id varchar, effective_date date, value double)")
        con.execute("insert into macro_observations values ('EGP_PER_USD', '2025-12-31', 50.0), "
                    "('EGP_PER_USD', '2026-11-01', 52.3)")
    assert filed_earnings(root, as_of=date(2026, 1, 15))["V"].ttm_egp == pytest.approx(186.0 * 50.0)
    assert filed_earnings(root, as_of=date(2026, 11, 5))["V"].fx == pytest.approx(52.3)


def test_staleness_is_judged_on_as_of(tmp_path: Path) -> None:
    _forms(tmp_path, [form("A", "2022-01-01", "2022-12-31", 100.0)])
    e = filed_earnings(tmp_path)["A"]
    assert pe_check(1000.0, 10.0, e, as_of=date(2023, 6, 30))[0] == pytest.approx(10.0)
    assert pe_check(1000.0, 10.0, e)[0] is None


def test_a_restated_comparative_is_preferred_to_the_form_filed_a_year_earlier(tmp_path: Path) -> None:
    # LCSW: H1 2025 was filed at 148.0m and restated to 190.0m in the H1 2026 form.
    _forms(tmp_path, [form("L", "2025-01-01", "2025-06-30", 148.0), form("L", "2025-01-01", "2025-12-31", 356.3),
                      form("L", "2026-01-01", "2026-06-30", 147.5, comparative_net_profit=190.0)])
    e = filed_earnings(tmp_path)["L"]
    assert e.ttm_egp == pytest.approx(356.3 + 147.5 - 190.0) and e.scope == "group"


def test_a_form_without_a_scope_takes_the_basis_its_comparative_repeats(tmp_path: Path) -> None:
    # MEGM: the 2026 forms state no scope; their comparatives are the group figures filed a year earlier.
    _forms(tmp_path, [form("M", "2024-01-01", "2024-12-31", 1070.0),
                      form("M", "2025-01-01", "2025-09-30", 864.4),
                      form("M", "2025-01-01", "2025-09-30", 256.1, scope="standalone"),
                      form("M", "2025-01-01", "2025-12-31", 1107.7, scope=None),
                      form("M", "2026-01-01", "2026-09-30", 662.1, scope=None, comparative_net_profit=864.4)])
    e = filed_earnings(tmp_path)["M"]
    assert e.scope == "group" and e.ttm_egp == pytest.approx(1107.7 + 662.1 - 864.4)


def test_a_group_is_never_judged_on_its_parent_only_accounts(tmp_path: Path) -> None:
    # A group reporter whose group year is missing: no figure, rather than the parent's.
    _forms(tmp_path, [form("O", "2024-01-01", "2024-12-31", 200.0),
                      form("O", "2025-01-01", "2025-12-31", -22.8, scope="standalone"),
                      form("O", "2026-01-01", "2026-06-30", 127.0, comparative_net_profit=110.0),
                      form("O", "2026-01-01", "2026-06-30", 5.2, scope="standalone", comparative_net_profit=-29.2)])
    e = filed_earnings(tmp_path)["O"]
    assert e.ttm_egp is None and "same basis" in e.basis


def test_a_group_whose_newest_group_form_is_missing_uses_its_last_quarter_not_its_parent(tmp_path: Path) -> None:
    _forms(tmp_path, [form("G", "2025-01-01", "2025-03-31", 40.0), form("G", "2025-01-01", "2025-12-31", 300.0),
                      form("G", "2026-01-01", "2026-03-31", 90.0, comparative_net_profit=40.0),
                      form("G", "2026-01-01", "2026-06-30", 7.0, scope="standalone", comparative_net_profit=5.0)])
    e = filed_earnings(tmp_path)["G"]
    assert e.scope == "group" and e.ttm_egp == pytest.approx(300.0 + 90.0 - 40.0) and e.ytd_end == date(2026, 3, 31)
