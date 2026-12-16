"""Corporate actions: checked against EGX's raw step, never trusted blindly.

SYNTHETIC — not market data. Prices are invented; the behaviours mirror what
ADR 0045 measured on a real bonus issue (factor 1.1, ex-date 2025-12-17) and
what the 2026-10-18 rights-issue review found.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from warehouse.corporate_actions import (
    DISCONTINUITY_THRESHOLD,
    build_adjusted_prices,
    check_identity,
    check_split,
    collect_corporate_actions,
    collect_eodhd_actions,
    documented_actions_path,
    eodhd_actions_path,
    load_documented_actions,
    rights_factor,
    screen_discontinuities,
)
from warehouse.layout import Warehouse

COMI = "EGS60121C018"


def test_a_bonus_issue_step_is_consistent() -> None:
    """Synthetic 110.00 → 97.00 on the ex-date: implied 1.134, within 6% of 1.1."""
    raw = {date(2025, 12, 16): 110.00, date(2025, 12, 17): 97.00}
    check = check_split(raw, date(2025, 12, 17), 1.1)
    assert check.status == "consistent"
    assert check.implied_factor == pytest.approx(110.0 / 97.0, abs=1e-6)


def test_a_factor_the_prices_do_not_show_is_inconsistent() -> None:
    raw = {date(2025, 12, 16): 110.00, date(2025, 12, 17): 108.50}
    assert check_split(raw, date(2025, 12, 17), 1.5).status == "inconsistent"


def test_an_action_before_the_series_is_outside_history() -> None:
    raw = {date(2016, 10, 10): 50.0, date(2016, 10, 11): 51.0}
    assert check_split(raw, date(2010, 7, 15), 2.0).status == "outside_history"


def test_the_first_session_after_a_non_trading_ex_date_is_used() -> None:
    raw = {date(2025, 12, 16): 110.00, date(2025, 12, 18): 98.00}
    check = check_split(raw, date(2025, 12, 17), 1.1)
    assert check.checked_session == date(2025, 12, 18) and check.status == "consistent"


def test_identity_is_confirmed_by_prices_not_names() -> None:
    days = [date(2026, 9, 1) + timedelta(days=i) for i in range(20)]
    raw = {d: 100.0 + i for i, d in enumerate(days)}
    assert check_identity(raw, dict(raw))[0] is True
    other_company = {d: 7.0 for d in days}
    assert check_identity(raw, other_company)[0] is False


def wh_with_prices(tmp_path: Path, isin: str, raw: dict[date, float]) -> Warehouse:
    w = Warehouse(root=tmp_path)
    w.ensure()
    frame = pl.DataFrame({
        "isin": [isin] * len(raw), "trade_date": list(raw),
        "close": list(raw.values()), "volume": [1000.0] * len(raw),
        "price_basis": ["raw_unadjusted"] * len(raw), "currency": ["EGP"] * len(raw),
    })
    w.silver_daily_prices().parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(w.silver_daily_prices())
    return w


def comi_world():
    days = [date(2025, 11, 1) + timedelta(days=i) for i in range(80)]
    ex = date(2025, 12, 17)
    raw = {d: (110.0 if d < ex else 100.0) for d in days}
    yahoo = {d: 100.0 for d in days}          # split-adjusted, matches EGX after ex
    return days, ex, raw, yahoo


def test_collect_applies_a_consistent_split_and_adjusts_history(tmp_path: Path) -> None:
    days, ex, raw, yahoo = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    out = collect_corporate_actions(
        w, [(COMI, "COMI")], load=lambda t: (yahoo, [(ex, 1.1)], [date(2026, 1, 5)]), pause=0)
    assert out["split_checks"]["consistent"] == 1

    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    before = adj.filter(pl.col("trade_date") < ex)["close"].unique().to_list()
    after = adj.filter(pl.col("trade_date") >= ex)["close"].unique().to_list()
    assert before == [pytest.approx(110.0 / 1.1)] and after == [pytest.approx(100.0)]
    assert set(adj["price_basis"]) == {"adjusted"}


def test_an_inconsistent_split_is_stored_but_not_applied(tmp_path: Path) -> None:
    days, ex, raw, yahoo = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    collect_corporate_actions(w, [(COMI, "COMI")], load=lambda t: (yahoo, [(ex, 2.0)], []), pause=0)
    actions = pl.read_parquet(w.silver / "corporate_actions" / "corporate_actions.parquet")
    row = actions.row(0, named=True)
    assert row["check_status"] == "inconsistent" and row["apply"] is False

    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert set(adj["adjustment_factor"]) == {1.0}


def test_a_ticker_for_a_different_company_contributes_no_actions(tmp_path: Path) -> None:
    days, ex, raw, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    out = collect_corporate_actions(
        w, [(COMI, "COMI")], load=lambda t: ({d: 3.0 for d in days}, [(ex, 1.1)], []), pause=0)
    assert out["securities"][0]["status"] == "identity_unconfirmed"
    assert out["actions"] == 0

    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert set(adj["actions_checked"]) == {False}, "unchecked is not the same as action-free"


def test_dividends_are_dates_only_and_never_applied(tmp_path: Path) -> None:
    days, ex, raw, yahoo = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    collect_corporate_actions(w, [(COMI, "COMI")],
                              load=lambda t: (yahoo, [], [date(2025, 12, 1)]), pause=0)
    actions = pl.read_parquet(w.silver / "corporate_actions" / "corporate_actions.parquet")
    row = actions.row(0, named=True)
    assert row["kind"] == "cash_dividend" and row["factor"] is None and row["apply"] is False


def test_a_dead_ticker_does_not_end_the_run(tmp_path: Path) -> None:
    days, ex, raw, yahoo = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)

    def load(ticker: str):
        raise RuntimeError("no data")
    out = collect_corporate_actions(w, [(COMI, "COMI")], load=load, pause=0)
    assert out["securities"][0]["status"] == "unreachable"


# ------------------------------------------------- actions Yahoo does not carry

RIGHTS = "EGS00000R017"   # synthetic ISIN


def test_rights_factor_is_cum_price_over_terp() -> None:
    """1 new per old at 2.00 with cum 10.00: TERP = (10 + 2) / 2 = 6, factor 10/6."""
    assert rights_factor(10.0, 2.0, 1.0) == pytest.approx(10.0 / 6.0)
    assert rights_factor(10.0, 10.0, 1.0) == pytest.approx(1.0), "at-the-money rights change nothing"
    with pytest.raises(ValueError):
        rights_factor(10.0, 2.0, 0.0)


def test_the_screen_flags_only_unexplained_jumps() -> None:
    days = [date(2022, 3, 1) + timedelta(days=i) for i in range(6)]
    raw = dict(zip(days, [20.0, 20.4, 20.0, 4.0, 4.1, 4.0]))   # −80% on day 3
    [gap] = screen_discontinuities(RIGHTS, raw, explained=[])
    assert gap.session == days[3] and gap.log_return < -DISCONTINUITY_THRESHOLD
    assert screen_discontinuities(RIGHTS, raw, explained=[days[3]]) == []


def test_ordinary_moves_are_not_flagged() -> None:
    days = [date(2022, 3, 1) + timedelta(days=i) for i in range(4)]
    raw = dict(zip(days, [20.0, 18.0, 20.0, 21.0]))           # ±10%
    assert screen_discontinuities(RIGHTS, raw, explained=[]) == []


def write_ledger(w: Warehouse, rows: list[str]) -> None:
    path = documented_actions_path(w)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("isin,kind,ex_date,factor,new_per_old,subscription_price,source_ref\n"
                    + "\n".join(rows) + "\n", encoding="utf-8")


def rights_world() -> tuple[dict[date, float], date]:
    days = [date(2022, 3, 1) + timedelta(days=i) for i in range(40)]
    ex = date(2022, 3, 21)
    return {d: (10.0 if d < ex else 6.0) for d in days}, ex   # TERP of 1-for-1 at 2.00


def test_a_documented_rights_issue_with_terms_is_applied_by_terp(tmp_path: Path) -> None:
    raw, ex = rights_world()
    w = wh_with_prices(tmp_path, RIGHTS, raw)
    collect_corporate_actions(w, [], pause=0)
    write_ledger(w, [f"{RIGHTS},rights_issue,{ex},,1,2.00,synthetic filing 1"])
    out = build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert set(adj["close"].round(9).to_list()) == {6.0}, "history continuous after TERP"
    assert out["documented_applied"] == 1 and out["quarantined"] == 0


def test_a_documented_rights_issue_without_terms_is_quarantined(tmp_path: Path) -> None:
    raw, ex = rights_world()
    w = wh_with_prices(tmp_path, RIGHTS, raw)
    collect_corporate_actions(w, [], pause=0)
    write_ledger(w, [f"{RIGHTS},rights_issue,{ex},,,,synthetic filing 2"])
    build_adjusted_prices(w)
    q = pl.read_parquet(w.gold / "corporate_action_quarantine" / "quarantine.parquet")
    assert q.rows(named=True)[0]["kind"] == "documented_rights_issue"
    assert q.height == 1, "the documented date explains the jump: not also an unexplained gap"


def test_an_undocumented_jump_is_quarantined_not_adjusted(tmp_path: Path) -> None:
    raw, _ = rights_world()
    w = wh_with_prices(tmp_path, RIGHTS, raw)
    collect_corporate_actions(w, [], pause=0)
    out = build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    q = pl.read_parquet(w.gold / "corporate_action_quarantine" / "quarantine.parquet")
    assert set(adj["adjustment_factor"]) == {1.0}, "a price jump is never turned into a factor"
    assert q["kind"].to_list() == ["unexplained_discontinuity"] and out["quarantined"] == 1


def test_the_ledger_rejects_unsourced_or_unknown_rows(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    write_ledger(w, [f"{RIGHTS},rights_issue,2022-03-21,,,,"])
    with pytest.raises(ValueError, match="source_ref"):
        load_documented_actions(documented_actions_path(w))
    write_ledger(w, [f"{RIGHTS},merger_magic,2022-03-21,,,,x"])
    with pytest.raises(ValueError, match="unknown kind"):
        load_documented_actions(documented_actions_path(w))


def test_an_absent_ledger_means_no_documented_actions(tmp_path: Path) -> None:
    assert load_documented_actions(tmp_path / "missing.csv") == []


# ------------------------------------------------- EODHD, the second calendar


def _yahoo_covers_nothing(w: Warehouse) -> None:
    collect_corporate_actions(w, [], load=lambda t: ({}, [], []), pause=0)


def test_an_eodhd_split_is_applied_only_when_egx_prices_show_it(tmp_path: Path) -> None:
    days, ex, raw, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    _yahoo_covers_nothing(w)
    out = collect_eodhd_actions(w, [(COMI, "COMI")], load=lambda t: [(ex, 1.1), (days[5], 3.0)])
    assert out["consistent"] == 1 and out["inconsistent"] == 1

    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert adj.filter(pl.col("trade_date") < ex)["close"].unique().to_list() == [pytest.approx(100.0)]
    assert adj["actions_checked"].all(), "an action calendar now exists for it"


def test_an_empty_eodhd_calendar_still_counts_as_checked(tmp_path: Path) -> None:
    _, _, raw, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    _yahoo_covers_nothing(w)
    collect_eodhd_actions(w, [(COMI, "COMI")], load=lambda t: [])
    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert adj["actions_checked"].all()


def test_yahoo_stays_first_where_it_covers_the_security(tmp_path: Path) -> None:
    days, ex, raw, yahoo = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    collect_corporate_actions(w, [(COMI, "COMI")], load=lambda t: (yahoo, [], [days[3]]), pause=0)
    collect_eodhd_actions(w, [(COMI, "COMI")], load=lambda t: [(ex, 1.1)])
    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert set(adj["adjustment_factor"]) == {1.0}


def test_a_dead_eodhd_ticker_is_recorded_and_the_rest_continue(tmp_path: Path) -> None:
    _, _, raw, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)

    def load(ticker: str):
        if ticker == "DEAD":
            raise RuntimeError("404")
        return []
    out = collect_eodhd_actions(w, [("EGS00000000X", "DEAD"), (COMI, "COMI")], load=load)
    assert out["fetched"] == [COMI] and "EGS00000000X" in out["failed"]


def test_a_documented_action_replaces_the_calendars_event_for_it(tmp_path: Path) -> None:
    """EODHD files a rights issue as a split; applying both would adjust twice."""
    days, ex, raw, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    _yahoo_covers_nothing(w)
    collect_eodhd_actions(w, [(COMI, "COMI")], load=lambda t: [(ex, 1.1)])
    documented_actions_path(w).parent.mkdir(parents=True, exist_ok=True)
    documented_actions_path(w).write_text(
        "isin,kind,ex_date,factor,new_per_old,subscription_price,source_ref\n"
        f"{COMI},split_or_bonus,{ex.isoformat()},1.1,,,test\n")
    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert sorted(set(round(f, 6) for f in adj["adjustment_factor"])) == [1.0, 1.1], "applied once, not 1.21"


def test_an_announced_action_waits_for_its_ex_session(tmp_path: Path) -> None:
    """Today's prices are still cum: adjusting them now would split one regime in two."""
    days, _, _, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, {d: 100.0 for d in days})
    _yahoo_covers_nothing(w)
    future = days[-1] + timedelta(days=14)
    documented_actions_path(w).parent.mkdir(parents=True, exist_ok=True)
    documented_actions_path(w).write_text(
        "isin,kind,ex_date,factor,new_per_old,subscription_price,source_ref\n"
        f"{COMI},split_or_bonus,{future.isoformat()},1.5,,,bulletin\n")
    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert set(adj["adjustment_factor"]) == {1.0}


class _NotHeld(Exception):
    not_found = True


def test_a_symbol_eodhd_does_not_hold_is_recorded_once_and_stays_unchecked(tmp_path: Path) -> None:
    _, _, raw, _ = comi_world()
    w = wh_with_prices(tmp_path, COMI, raw)
    _yahoo_covers_nothing(w)

    def missing(ticker: str) -> list[tuple[date, float]]:
        raise _NotHeld("404")

    out = collect_eodhd_actions(w, [(COMI, "COMI")], load=missing)
    assert out["not_covered"] == [COMI] and out["failed"] == {}
    assert pl.read_parquet(eodhd_actions_path(w))["kind"].to_list() == ["not_covered"]
    build_adjusted_prices(w)
    adj = pl.read_parquet(w.gold / "adjusted_prices" / "adjusted_prices.parquet")
    assert not adj["actions_checked"].any(), "no calendar was read: it must not count as checked"
