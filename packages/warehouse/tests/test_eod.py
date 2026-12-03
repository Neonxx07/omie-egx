"""D1 (ADR 0057): end-of-day table from market-watch snapshots. Made-up data only."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

from warehouse.daily import session_due, write_capture
from warehouse.eod import load_eod, validate
from warehouse.layout import Warehouse

CAIRO = ZoneInfo("Africa/Cairo")


def cairo(*args: int) -> datetime:
    return datetime(*args, tzinfo=CAIRO)


def row(isin: str, session: str, close: float, prev: float, prev_day: str, *, high: float | None = None,
        low: float | None = None) -> dict[str, object]:
    return {"isin": isin, "reuters": f"{isin[-4:]}.CA", "writeTime": session.replace("-", "") + "1535",
            "openPrice": prev, "high": high if high is not None else max(close, prev),
            "low": low if low is not None else min(close, prev), "closePrice": close, "prevClose": prev,
            "lastTradeDate": prev_day + "T00:00:00", "volume": 1000, "value": 5000.0, "trades": 10, "mc": 1e9}


def put(root: Path, folder: str, rows: list[dict[str, object]], captured: datetime, *,
        total: int | None = None, name: str = "market-watch") -> None:
    day = root / "raw" / "daily" / folder
    day.mkdir(parents=True, exist_ok=True)
    body = {"data": {"data": rows, "totalCount": len(rows) if total is None else total,
                     "pageNumber": 1, "pageSize": 1000, "totalPages": 1}, "success": True}
    (day / f"{name}.json").write_text(json.dumps(body))
    (day / f"{name}.meta.json").write_text(json.dumps({"captured_at": captured.isoformat()}))


# ---------------------------------------------------------------- the capture side


def test_a_capture_is_never_overwritten(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    first = write_capture(w, "2026-11-16", "market-watch", '{"a": 1}')
    again = write_capture(w, "2026-11-16", "market-watch", '{"a": 1}')
    other = write_capture(w, "2026-11-16", "market-watch", '{"a": 2}')
    assert first == again, "the same bytes are not written twice"
    assert other.name == "market-watch.v2.json" and json.loads(first.read_text()) == {"a": 1}
    assert (other.parent / "market-watch.v2.meta.json").exists()


def index(session: str, finished: datetime) -> dict[str, object]:
    return {"x": {"sessions": {"market-watch": session}, "finished_at": finished.isoformat()}}


def test_the_latest_finished_session_is_due_until_held() -> None:
    monday_night = cairo(2026, 11, 16, 23, 35)
    assert session_due({}, monday_night) == "2026-11-16"
    assert session_due(index("2026-11-16", monday_night), monday_night) is None
    tuesday_early = cairo(2026, 11, 17, 3, 35)
    assert session_due(index("2026-11-15", cairo(2026, 11, 15, 17, 37)), tuesday_early) == "2026-11-16"


def test_nothing_is_due_while_a_session_trades_and_a_weekend_points_to_thursday() -> None:
    assert session_due({}, cairo(2026, 11, 17, 11, 0)) is None
    assert session_due({}, cairo(2026, 11, 14, 12, 0)) == "2026-11-12", "Saturday: Thursday's session"


def test_a_holiday_is_recognised_only_after_the_market_has_settled() -> None:
    early = index("2026-10-07", cairo(2026, 10, 8, 15, 40))
    assert session_due(early, cairo(2026, 10, 8, 16, 35)) == "2026-10-08", "15:40 may be before EGX writes"
    settled = index("2026-10-07", cairo(2026, 10, 8, 17, 30))
    assert session_due(settled, cairo(2026, 10, 8, 18, 35)) is None, "an earlier session after 17:00: holiday"


# ---------------------------------------------------------------- the table


def test_rows_load_append_only_with_provenance(tmp_path: Path) -> None:
    put(tmp_path, "2026-11-15", [row("EGS00001C011", "2026-11-15", 10.0, 9.5, "2026-11-12")],
        cairo(2026, 11, 15, 17, 37))
    silver = tmp_path / "silver"
    report = load_eod([tmp_path], silver, today=date(2026, 11, 17))
    table = pl.read_parquet(silver / "eod_prices.parquet")
    assert report.rows_added == 1 and report.complete
    got = table.row(0, named=True)
    assert got["session"] == date(2026, 11, 15) and got["close"] == 10.0 and got["open"] is None
    assert got["prev_close_date"] == date(2026, 11, 12) and got["source_sha256"]

    again = load_eod([tmp_path], silver, today=date(2026, 11, 17))
    assert again.rows_added == 0 and again.duplicates == 1


def test_a_different_value_for_a_held_row_becomes_a_revision_not_an_overwrite(tmp_path: Path) -> None:
    put(tmp_path, "2026-11-15", [row("EGS00001C011", "2026-11-15", 10.0, 9.5, "2026-11-12")],
        cairo(2026, 11, 15, 17, 37))
    silver = tmp_path / "silver"
    load_eod([tmp_path], silver, today=date(2026, 11, 17))
    put(tmp_path, "2026-11-16", [row("EGS00001C011", "2026-11-15", 10.2, 9.5, "2026-11-12")],
        cairo(2026, 11, 15, 20, 0), name="market-watch.v2")
    report = load_eod([tmp_path], silver, today=date(2026, 11, 17))
    assert report.revisions == 1
    assert pl.read_parquet(silver / "eod_prices.parquet")["close"].to_list() == [10.0]
    assert pl.read_parquet(silver / "revisions.parquet")["close"].to_list() == [10.2]


def test_an_intraday_snapshot_is_not_loaded(tmp_path: Path) -> None:
    put(tmp_path, "2026-11-16", [row("EGS00001C011", "2026-11-16", 10.0, 9.5, "2026-11-15")],
        cairo(2026, 11, 16, 12, 0))
    report = load_eod([tmp_path], tmp_path / "silver", today=date(2026, 11, 17))
    assert report.rows_added == 0 and "intraday" in next(iter(report.snapshots_skipped.values()))


def test_a_cut_short_answer_is_partial(tmp_path: Path) -> None:
    put(tmp_path, "2026-11-15", [row("EGS00001C011", "2026-11-15", 10.0, 9.5, "2026-11-12")],
        cairo(2026, 11, 15, 17, 37), total=224)
    report = load_eod([tmp_path], tmp_path / "silver", today=date(2026, 11, 17))
    assert not report.complete and report.coverage[0].rows == 1 and report.coverage[0].total_count == 224


def test_missed_sessions_holidays_and_recovered_closes(tmp_path: Path) -> None:
    a, b = "EGS00001C011", "EGS00002C012"
    put(tmp_path, "2026-10-07", [row(a, "2026-10-07", 10.0, 9.0, "2026-10-06"), row(b, "2026-10-07", 5.0, 5.0, "2026-10-06")],
        cairo(2026, 10, 7, 17, 30))
    # 10-08 is a holiday: the next snapshot's previous close is dated 10-07.
    put(tmp_path, "2026-10-11", [row(a, "2026-10-11", 11.0, 10.0, "2026-10-07")], cairo(2026, 10, 11, 17, 30))
    # 10-12 is missed: the 10-13 snapshot's previous close is dated 10-12.
    put(tmp_path, "2026-10-13", [row(a, "2026-10-13", 12.0, 11.5, "2026-10-12"), row(b, "2026-10-13", 5.1, 5.0, "2026-10-07")],
        cairo(2026, 10, 13, 17, 30))
    silver = tmp_path / "silver"
    report = load_eod([tmp_path], silver, today=date(2026, 10, 14))
    assert report.missed_sessions == ["2026-10-12"]
    assert report.no_session_days == ["2026-10-08"]
    recovered = pl.read_parquet(silver / "recovered_closes.parquet")
    assert recovered.select("isin", "session", "close").rows() == [(a, date(2026, 10, 12), 11.5)]
    assert "close_only" in recovered["flag"][0]
    eleven = next(c for c in report.coverage if c.session == "2026-10-11")
    assert eleven.not_traded == [b], "listed before, absent, seen again later: it did not trade"
    held = pl.read_parquet(silver / "eod_prices.parquet")
    assert date(2026, 10, 12) not in held["session"].to_list(), "a recovered close is never a price row"


def test_validation_flags_are_kept_not_dropped() -> None:
    base = {"session": date(2026, 11, 15), "traded": True, "volume": 1.0, "value": 1.0, "trades": 1.0}
    assert validate({**base, "close": 13.0, "prev_close": 10.0, "high": 13.0, "low": 12.0}, date(2026, 11, 17)) == ["extreme_move"]
    assert validate({**base, "close": 11.0, "prev_close": 10.0, "high": 10.5, "low": 10.0}, date(2026, 11, 17)) == ["close_outside_range"]
    assert "future_session" in validate({**base, "close": 1.0, "prev_close": 1.0, "high": 1.0, "low": 1.0}, date(2026, 11, 1))
    assert "nonpositive_close" in validate({**base, "close": 0.0, "prev_close": 1.0, "high": 1.0, "low": 0.0}, date(2026, 11, 17))


def test_today_in_utc_is_cairo_aware() -> None:
    # 23:30 UTC on Monday is 01:30 Tuesday in Cairo: Monday's session is due, not Tuesday's.
    assert session_due({}, datetime(2026, 11, 16, 23, 30, tzinfo=timezone.utc)) == "2026-11-16"


# ---------------------------------------------------------------- run states (2026-11-18)

from warehouse.eod import (  # noqa: E402
    LoadReport,
    Coverage,
    expected_session,
    quality,
    run_state,
    universe,
)


def _report(*, capture: tuple[str, str] | None = None, cut: bool = False) -> LoadReport:
    report = LoadReport(latest_capture=capture)
    if cut:
        report.coverage.append(Coverage("2026-11-17", 100, 224, 1, 224, 100, []))
    return report


def test_the_expected_session_turns_at_three_in_cairo_and_skips_the_weekend() -> None:
    assert expected_session(cairo(2026, 11, 18, 14, 59)) == date(2026, 11, 17)
    assert expected_session(cairo(2026, 11, 18, 15, 0)) == date(2026, 11, 18)
    assert expected_session(cairo(2026, 11, 21, 12, 0)) == date(2026, 11, 19)      # Saturday -> Thursday
    assert expected_session(cairo(2026, 11, 22, 9, 0)) == date(2026, 11, 19)       # Sunday morning
    # 23:30 UTC Wednesday is 01:30 Thursday in Cairo: Wednesday's session.
    assert expected_session(datetime(2026, 11, 18, 23, 30, tzinfo=timezone.utc)) == date(2026, 11, 18)


def test_every_run_ends_in_one_named_state() -> None:
    held = date(2026, 11, 17)
    assert run_state(_report(), held, cairo(2026, 11, 18, 10, 0))[0] == "success"   # trading, 17th held
    state, reason = run_state(_report(capture=("2026-11-18T15:20:00+02:00", "2026-11-17")), held,
                              cairo(2026, 11, 18, 15, 20))
    assert state == "awaiting_source" and "2026-11-18" in reason
    assert run_state(_report(), date(2026, 11, 19), cairo(2026, 11, 20, 12, 0))[0] == "no_expected_session"
    # A capture after 17:00 still showing the 17th: the 18th was a holiday, not a miss.
    state, reason = run_state(_report(capture=("2026-11-18T17:30:00+02:00", "2026-11-17")), held,
                              cairo(2026, 11, 18, 18, 0))
    assert state == "no_expected_session" and "holiday" in reason
    assert run_state(_report(cut=True), held, cairo(2026, 11, 18, 10, 0))[0] == "partial"
    assert run_state(_report(), held, cairo(2026, 11, 18, 10, 0), new_gaps=["2026-11-16"])[0] == "partial"
    assert run_state(_report(), held, cairo(2026, 11, 18, 10, 0), error="OSError: disk")[0] == "failed"
    assert run_state(None, None, cairo(2026, 11, 18, 10, 0))[0] == "failed"


def test_the_same_isin_twice_in_one_snapshot_keeps_the_first(tmp_path: Path) -> None:
    a = "EGS00001C011"
    put(tmp_path, "2026-11-15", [row(a, "2026-11-15", 10.0, 9.5, "2026-11-12"),
                                 row(a, "2026-11-15", 99.0, 9.5, "2026-11-12")],
        cairo(2026, 11, 15, 17, 37))
    silver = tmp_path / "silver"
    report = load_eod([tmp_path], silver, today=date(2026, 11, 17))
    assert report.duplicate_in_snapshot == 1 and report.revisions == 0
    assert pl.read_parquet(silver / "eod_prices.parquet")["close"].to_list() == [10.0]
    assert report.summary()["normalization_version"].startswith("eod-v1")
    assert report.latest_capture == ("2026-11-15T17:37:00+02:00", "2026-11-15")


def _table(rows: list[tuple[str, date, float, float, float, float, float]]) -> pl.DataFrame:
    """(isin, session, close, high, low, volume, value) rows, all traded."""
    return pl.DataFrame([{"isin": i, "ticker": i[-4:], "session": s, "close": c, "high": h, "low": lo,
                          "prev_close": c, "volume": v, "value": val, "traded": True}
                         for i, s, c, h, lo, v, val in rows])


def test_the_universe_is_dated_and_never_calls_an_absence_a_delisting() -> None:
    days = [date(2026, 10, 1) + timedelta(days=i) for i in range(25)]
    rows = [("A", d, 1.0, 1.0, 1.0, 1.0, 1.0) for d in days]
    rows += [("B", d, 1.0, 1.0, 1.0, 1.0, 1.0) for d in days[:22]]     # absent 3 sessions
    rows += [("C", d, 1.0, 1.0, 1.0, 1.0, 1.0) for d in days[:2]]      # absent 23 sessions
    master = pl.DataFrame({"isin": ["A", "C"], "currency": ["EGP", "USD"], "security_type": ["equity"] * 2})
    u = universe(_table(rows), master, days[-1])
    got = {r["isin"]: (r["status"], r["sessions_absent"], r["currency"]) for r in u.iter_rows(named=True)}
    assert got == {"A": ("traded", 0, "EGP"), "B": ("not_traded", 3, None), "C": ("inactive", 23, "USD")}
    assert set(u["as_of"].to_list()) == {days[-1]}
    assert universe(_table(rows), None, days[10]).filter(pl.col("isin") == "C")["sessions_absent"][0] == 9


def test_quality_finds_each_problem_and_skips_value_checks_for_dollar_listings() -> None:
    d = [date(2026, 10, 1) + timedelta(days=i) for i in range(8)]
    rows = [("EGP1", day, 10.0 + i, 10.0 + i, 10.0 + i, 100.0, 100.0 * (10.0 + i)) for i, day in enumerate(d[:6])]
    rows.append(("EGP1", d[6], 20.0, 20.0, 20.0, 5000.0, 100000.0))        # volume 50x its median
    rows.append(("EGP1", d[7], 20.0, 20.0, 20.0, 5000.0, 100000.0))        # same row again: stale
    rows += [("USD1", day, 1.0, 1.0, 1.0, 100.0 * k, 5200.0 * k)          # value in EGP: not flagged
             for k, day in enumerate(d[:2], start=1)]
    rows.append(("BAD1", d[0], 10.0, 10.5, 9.5, 100.0, 50.0))               # value/volume 0.5: flagged
    result = quality(_table(rows), {"USD1": "USD"})
    assert result["usd_quoted_rows"] == 2
    assert result["value_outside_range"]["keys"] == [["BAD1", "2026-10-01"]]
    assert result["volume_spike"]["keys"] == [["EGP1", "2026-10-07"], ["EGP1", "2026-10-08"]]  # both 50x the median
    assert result["repeated_row"]["keys"] == [["EGP1", "2026-10-08"]]
    assert result["duplicate_key"]["count"] == 0 and result["high_below_low"]["count"] == 0
    dup = quality(_table(rows[:1] + rows[:1]))
    assert dup["duplicate_key"]["count"] == 1
