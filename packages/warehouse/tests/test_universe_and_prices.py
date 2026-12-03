"""The observed universe and the raw price history.

Offline throughout: market-watch captures are written to a temporary
warehouse, and the price fetcher is injected.
"""

from __future__ import annotations

import gzip
import json
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from warehouse.layout import Warehouse
from warehouse.price_history import (
    REFINE_PRECISION_DAYS,
    REFINE_STEPS,
    WINDOW_LADDER,
    BackfillRun,
    backfill,
    build_silver_daily_prices,
    last_refusals,
    parse_price_points,
)
from warehouse.universe import (
    build_universe,
    normalize_market_watch,
    session_from_write_time,
    ticker_from_reuters,
)
from warehouse.validation.price_schemas import PriceValidationError, validate_daily_prices

COMI = "EGS60121C018"
USD_ISIN = "EGS69101C011"


def mw_row(isin: str = COMI, **over: object) -> dict[str, object]:
    row: dict[str, object] = {
        "isin": isin, "reuters": "COMI.CA", "secId": 1, "name": "CIB", "nameA": "سي آي بي",
        "sector": "Banks", "sectorA": "بنوك", "symbolType": "C", "marketCode": "NOPL",
        "curr": "Egyptian Pound", "mc": 1.0e11, "netProfit": 5.0e9,
        "lastTradeDate": "2026-10-06T00:00:00", "writeTime": 202610071534,
        "case30": "Y", "egx70": "N", "egx100": "Y", "egx20": None,
    }
    row.update(over)
    return row


def write_capture(w: Warehouse, day: str, rows: list[dict[str, object]]) -> None:
    folder = w.raw / "daily" / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "market-watch.json").write_text(
        json.dumps({"data": {"data": rows}, "success": True}), encoding="utf-8")


def wh(tmp_path: Path) -> Warehouse:
    w = Warehouse(root=tmp_path)
    w.ensure()
    return w


# ------------------------------------------------------------- universe


def test_session_is_taken_from_write_time() -> None:
    assert session_from_write_time(202610071534) == date(2026, 10, 7)
    assert session_from_write_time("garbage") is None
    assert session_from_write_time(None) is None


def test_session_is_never_taken_from_last_trade_date() -> None:
    """lastTradeDate lags the prices by one session (EGX_ENDPOINT_INVENTORY)."""
    [record] = normalize_market_watch([mw_row()], "2026-10-08", "r")
    assert record["observed_session"] == date(2026, 10, 7)
    assert record["last_trade_date_reported"] == "2026-10-06"


@pytest.mark.parametrize("code,ticker", [
    ("COMI.CA", "COMI"), ("NDRL.CA.", "NDRL"), ("EGBKRSK01CV", None),
    ("", None), (None, None), ("comi.CA", None),
])
def test_a_ticker_is_derived_only_from_a_clean_reuters_code(code, ticker) -> None:
    assert ticker_from_reuters(code) == ticker


def test_an_unstated_index_flag_stays_null_not_false() -> None:
    """'Not stated' is not 'not a member'."""
    [record] = normalize_market_watch([mw_row()], "2026-10-08", "r")
    assert record["in_egx30"] is True and record["in_egx70"] is False
    assert record["in_egx20"] is None and record["in_tamayuz"] is None


def test_currency_is_mapped_only_from_labels_egx_uses() -> None:
    rows = [mw_row(USD_ISIN, curr="US Dollar ($)"), mw_row("EGS12345C017", curr="Euro")]
    usd, other = normalize_market_watch(rows, "2026-10-08", "r")
    assert usd["currency"] == "USD"
    assert other["currency"] is None and other["currency_label"] == "Euro"


def test_a_row_that_cannot_be_keyed_is_dropped_and_counted(tmp_path: Path) -> None:
    w = wh(tmp_path)
    write_capture(w, "2026-10-08", [mw_row(), mw_row(isin=""), mw_row("EGS12345C017", writeTime=None)])
    result = build_universe(w)
    assert result.securities == 1 and result.dropped_rows == 2


def test_universe_is_a_set_of_dated_observations(tmp_path: Path) -> None:
    w = wh(tmp_path)
    write_capture(w, "2026-10-08", [mw_row(), mw_row(USD_ISIN, curr="US Dollar ($)")])
    write_capture(w, "2026-10-09", [mw_row(writeTime=202610081534)])
    result = build_universe(w)
    assert result.observations == 3 and result.securities == 2

    latest = pl.read_parquet(w.silver_securities())
    comi = latest.filter(pl.col("isin") == COMI).row(0, named=True)
    gone = latest.filter(pl.col("isin") == USD_ISIN).row(0, named=True)
    assert comi["last_observed_session"] == date(2026, 10, 8)
    # Not seen in the second capture: still present, with its last sighting.
    assert gone["last_observed_session"] == date(2026, 10, 7)


def test_recapturing_a_session_does_not_duplicate_it(tmp_path: Path) -> None:
    w = wh(tmp_path)
    write_capture(w, "2026-10-08", [mw_row()])
    write_capture(w, "2026-10-10", [mw_row()])     # a weekend re-capture of the same session
    assert build_universe(w).observations == 1


def test_universe_manifest_declares_survivorship(tmp_path: Path) -> None:
    w = wh(tmp_path)
    write_capture(w, "2026-10-08", [mw_row()])
    build_universe(w)
    notes = json.loads((w.manifests / "securities.json").read_text())["notes"]
    assert any("SURVIVOR-BIASED" in n for n in notes)


def test_universe_without_captures_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        build_universe(wh(tmp_path))


# ------------------------------------------------------------ price parsing


def body(rows: list[dict[str, object]], total: int | None = None, **env: object) -> str:
    doc = {"data": rows, "success": True, "message": None,
           "totalCount": len(rows) if total is None else total}
    doc.update(env)
    return json.dumps(doc)


def point(day: str, close: float = 100.0, volume: int = 1000, isin: str = COMI) -> dict[str, object]:
    return {"isinCode": isin, "name": "CIB", "nameAr": "x",
            "tradeDate": f"{day}T00:00:00", "closePrice": close, "tradeVolume": volume}


def test_a_clean_response_parses() -> None:
    rows, problem = parse_price_points(body([point("2026-10-06"), point("2026-10-07")]), COMI)
    assert problem is None and len(rows) == 2
    assert rows[0]["trade_date"] == date(2026, 10, 6)


def test_a_row_for_a_different_security_is_rejected() -> None:
    """Otherwise one company's history is written under another's name."""
    _, problem = parse_price_points(body([point("2026-10-07", isin="EGS00000C000")]), COMI)
    assert problem and "identity mismatch" in problem


def test_a_truncated_response_is_rejected() -> None:
    _, problem = parse_price_points(body([point("2026-10-07")], total=500), COMI)
    assert problem and "incomplete" in problem


def test_a_block_page_is_rejected() -> None:
    _, problem = parse_price_points("<html>Request Rejected</html>", COMI)
    assert problem and "not JSON" in problem


def test_reported_failure_is_rejected() -> None:
    _, problem = parse_price_points(body([], success=False, message="nope"), COMI)
    assert problem and "failure" in problem


# ------------------------------------------------------------ price schema


def frame(**over: object) -> pl.DataFrame:
    base: dict[str, object] = {
        "isin": [COMI], "trade_date": [date(2026, 10, 7)], "open": [None], "high": [None],
        "low": [None], "close": [100.0], "volume": [1.0], "value": [None], "trades": [None],
        "price_basis": ["raw_unadjusted"], "currency": ["EGP"], "source": ["s"],
        "ingestion_run_id": ["r"],
    }
    base.update(over)
    return pl.DataFrame(base, schema_overrides={
        "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
        "value": pl.Float64, "trades": pl.Float64})


def test_a_price_without_its_basis_is_refused() -> None:
    """ADR 0045: raw consumed as returns turns every bonus issue into a crash."""
    with pytest.raises(PriceValidationError):
        validate_daily_prices(frame().drop("price_basis"))
    with pytest.raises(PriceValidationError):
        validate_daily_prices(frame(price_basis=["probably_fine"]))


def test_close_only_series_is_legitimate() -> None:
    assert validate_daily_prices(frame()).height == 1


def test_a_non_positive_close_is_refused() -> None:
    with pytest.raises(PriceValidationError):
        validate_daily_prices(frame(close=[0.0]))


# ------------------------------------------------------------ backfill


def fetcher(responses: dict[str, tuple[int | None, str, str]]):
    calls: list[str] = []

    def _f(url: str):
        calls.append(url)
        for isin, response in responses.items():
            if f"isin={isin}" in url:
                return response
        return (None, "", "unknown isin")
    _f.calls = calls  # type: ignore[attr-defined]
    return _f


GOOD = (200, body([point("2026-10-06", 99.0), point("2026-10-07", 100.0)]), "")


def test_backfill_writes_raw_bronze_silver_and_a_manifest(tmp_path: Path) -> None:
    w = wh(tmp_path)
    run = backfill(w, fetcher({COMI: GOOD}), [(COMI, "EGP")], run_date="2026-10-09")
    assert run.exit_code == 0 and run.silver_rows == 2

    raw = w.raw_price_history("2026-10-09", COMI)
    assert json.loads(gzip.decompress(raw.read_bytes()))["totalCount"] == 2
    meta = json.loads(raw.with_name(f"{COMI}.meta.json").read_text())
    assert meta["authenticated"] is False and len(meta["sha256"]) == 64

    silver = pl.read_parquet(w.silver_daily_prices())
    assert set(silver["price_basis"]) == {"raw_unadjusted"}
    assert set(silver["currency"]) == {"EGP"}
    assert silver["open"].null_count() == 2, "OHLC is not fabricated from the close"
    manifest = json.loads((w.manifests / "daily_prices_egx.json").read_text())
    assert any("UNADJUSTED" in n for n in manifest["notes"])


TIMEOUT = (None, "", "TimeoutError: The read operation timed out")


def test_one_bad_security_does_not_end_the_run(tmp_path: Path) -> None:
    w = wh(tmp_path)
    other = "EGS12345C017"
    # GOOD carries COMI's ISIN on its rows, so for `other` it is an identity mismatch.
    f = fetcher({other: GOOD, "EGS99999C019": TIMEOUT, COMI: GOOD})
    run = backfill(w, f, [(other, "EGP"), ("EGS99999C019", "EGP"), (COMI, "EGP")],
                   run_date="2026-10-09")
    assert [o.status for o in run.outcomes] == ["rejected", "unreachable", "ok"]
    assert run.exit_code == 1 and run.silver_rows == 2


@pytest.mark.parametrize("response", [
    (200, "<html>Request Rejected</html>", ""), (403, "", "HTTP 403"),
    (429, "", "HTTP 429"), (None, "", "ConnectionResetError: reset by peer"),
])
def test_a_block_is_recorded_and_the_backfill_goes_on(tmp_path: Path, response) -> None:
    other = "EGS12345C017"
    f = fetcher({COMI: response, other: GOOD})
    run = backfill(wh(tmp_path), f, [(COMI, "EGP"), (other, "EGP")], run_date="2026-10-09")
    assert len(f.calls) >= 2, "the next security is still asked"
    assert run.outcomes[0].status == "blocked" and run.outcomes[0].blocked
    assert run.stopped_reason is None and run.exit_code == 1


def test_three_consecutive_failures_stop_the_backfill(tmp_path: Path) -> None:
    isins = [f"EGS0000{i}C01{i}" for i in range(5)]
    f = fetcher({isin: TIMEOUT for isin in isins})
    run = backfill(wh(tmp_path), f, [(i, "EGP") for i in isins], run_date="2026-10-09")
    assert len(f.calls) == 3
    assert run.stopped_reason and "consecutive" in run.stopped_reason


def test_a_success_resets_the_failure_count(tmp_path: Path) -> None:
    a, b, c, d = "EGS00001C011", "EGS00002C012", COMI, "EGS00003C013"
    f = fetcher({a: TIMEOUT, b: TIMEOUT, c: GOOD, d: TIMEOUT})
    run = backfill(wh(tmp_path), f, [(a, "EGP"), (b, "EGP"), (c, "EGP"), (d, "EGP")],
                   run_date="2026-10-09")
    assert run.stopped_reason is None and len(f.calls) == 4


def test_a_rejected_response_is_kept_raw_as_evidence(tmp_path: Path) -> None:
    w = wh(tmp_path)
    other = "EGS12345C017"
    backfill(w, fetcher({other: GOOD}), [(other, "EGP")], run_date="2026-10-09")
    assert w.raw_price_history("2026-10-09", other).exists()
    assert not w.bronze_egx_prices(other).exists()


def test_a_rerun_skips_what_is_done_unless_refreshed(tmp_path: Path) -> None:
    w = wh(tmp_path)
    f = fetcher({COMI: GOOD})
    backfill(w, f, [(COMI, "EGP")], run_date="2026-10-09")
    again = backfill(w, f, [(COMI, "EGP")], run_date="2026-10-09")
    assert again.outcomes[0].status == "already_done" and len(f.calls) == 1
    backfill(w, f, [(COMI, "EGP")], run_date="2026-10-09", refresh=True)
    assert len(f.calls) == 2


def test_a_raising_fetcher_is_recorded(tmp_path: Path) -> None:
    def explode(url: str):
        raise RuntimeError("boom")
    run = backfill(wh(tmp_path), explode, [(COMI, "EGP")], run_date="2026-10-09")
    assert run.outcomes[0].status == "error"


def test_silver_is_rebuilt_from_bronze_alone(tmp_path: Path) -> None:
    w = wh(tmp_path)
    backfill(w, fetcher({COMI: GOOD}), [(COMI, "EGP")], run_date="2026-10-09")
    w.silver_daily_prices().unlink()
    assert build_silver_daily_prices(w) == 2


def test_the_run_summary_is_logged(tmp_path: Path) -> None:
    w = wh(tmp_path)
    run = backfill(w, fetcher({COMI: GOOD}), [(COMI, "EGP")], run_date="2026-10-09")
    assert isinstance(run, BackfillRun)
    logged = json.loads((w.manifests / "price_backfill_2026-10-09.json").read_text())
    assert logged["fetched"] == 1


SERVER_ERROR = (200, json.dumps({"data": None, "success": False,
                                 "message": "Server Error: 500"}), "")


def fake_egx(first: date, cutoff: date | None = None,
             run_date: date = date(2026, 10, 29), tolerance: int = 4):
    """EGX as measured on 2026-10-29. A window starting more than a few days
    before ``cutoff`` answers ``Server Error: 500``; any other window returns
    every weekday from the later of its start and ``first``. For GOUR the
    cutoff is its first session; for KRDI there is none (3,650 days answered,
    first row five years later); COMI's archive answers any window."""
    calls: list[int] = []

    def f(url: str):
        days = int(url.split("date=")[1])
        calls.append(days)
        start = run_date - timedelta(days=days)
        if cutoff is not None and start < cutoff - timedelta(days=tolerance):
            return SERVER_ERROR
        begin = max(start, first)
        sessions = [begin + timedelta(days=i) for i in range((run_date - begin).days + 1)]
        return (200, body([point(d.isoformat()) for d in sessions if d.weekday() < 5]), "")
    f.calls = calls  # type: ignore[attr-defined]
    return f


def test_a_security_older_than_the_archive_costs_one_request(tmp_path: Path) -> None:
    f = fake_egx(first=date(2005, 7, 10))
    run = backfill(wh(tmp_path), f, [(COMI, "EGP")], run_date="2026-10-29")
    assert f.calls == [12000] and run.outcomes[0].status == "ok"


def test_a_young_security_steps_down_until_its_whole_history_answers(tmp_path: Path) -> None:
    """A 500 means the window starts before the listing; it is EGX's answer, not a refusal."""
    w = wh(tmp_path)
    f = fake_egx(first=date(2022, 1, 25), cutoff=date(2019, 6, 1))
    run = backfill(w, f, [(COMI, "EGP")], run_date="2026-10-29")
    outcome = run.outcomes[0]
    assert f.calls == [12000, 3650, 1825]
    assert outcome.status == "ok" and outcome.first_date == "2022-01-25"
    assert "whole history" in outcome.detail


def test_a_window_at_the_listing_edge_is_bisected_to_the_first_session(tmp_path: Path) -> None:
    """GOUR: listed 2026-02-10; 264 days answers, 270 does not."""
    w = wh(tmp_path)
    f = fake_egx(first=date(2026, 2, 10), cutoff=date(2026, 2, 10))
    run = backfill(w, f, [(COMI, "EGP")], run_date="2026-10-29")
    outcome = run.outcomes[0]
    assert outcome.status == "ok" and outcome.first_date == "2026-02-10", outcome.detail
    assert "2026-02-10" in outcome.detail
    assert len(f.calls) <= 1 + len(WINDOW_LADDER) + REFINE_STEPS
    held = pl.read_parquet(w.bronze_egx_prices(COMI))
    assert str(held["trade_date"].min()) == "2026-02-10", "bronze keeps the longest answer"
    raw = json.loads(gzip.decompress(w.raw_price_history("2026-10-29", COMI).read_bytes()))
    assert raw["success"] is True, "a refused window does not overwrite the raw answer"


def test_unconfirmed_older_history_is_said_not_hidden(tmp_path: Path) -> None:
    """Bisection stops at REFINE_PRECISION_DAYS; whatever is left unasked is reported."""
    f = fake_egx(first=date(2005, 7, 10), cutoff=date(2011, 3, 2))  # AIFI-like
    run = backfill(wh(tmp_path), f, [(COMI, "EGP")], run_date="2026-10-29")
    outcome = run.outcomes[0]
    assert outcome.status == "ok"
    gap = (date.fromisoformat(outcome.first_date) - date(2011, 3, 2)).days
    assert abs(gap) <= REFINE_PRECISION_DAYS + 4
    assert "history starts" in outcome.detail or "unconfirmed" in outcome.detail


def test_the_step_down_is_bounded_not_a_loop(tmp_path: Path) -> None:
    calls: list[str] = []

    def f(url: str):
        calls.append(url)
        return SERVER_ERROR

    run = backfill(wh(tmp_path), f, [(COMI, "EGP")], run_date="2026-10-09")
    assert len(calls) == 1 + len(WINDOW_LADDER) and run.outcomes[0].status == "rejected"
    assert "no window answered" in run.outcomes[0].detail


def test_young_securities_in_a_row_do_not_stop_the_run(tmp_path: Path) -> None:
    """Only silence and garbage count toward MAX_CONSECUTIVE_FAILURES."""
    isins = [f"EGS0000{i}C01{i}" for i in range(4)]
    run = backfill(wh(tmp_path), lambda url: SERVER_ERROR, [(i, "EGP") for i in isins],
                   run_date="2026-10-09")
    assert run.stopped_reason is None and len(run.outcomes) == 4


def test_the_budget_is_checked_inside_a_step_down(tmp_path: Path) -> None:
    from warehouse.egx_http import RequestLedger

    ledger = RequestLedger(tmp_path / "coord")
    ledger.add(35)
    inner = fake_egx(first=date(2026, 2, 10), cutoff=date(2026, 2, 10))

    def counting(url: str):
        ledger.add(1)
        return inner(url)

    run = backfill(wh(tmp_path), counting, [(COMI, "EGP")], run_date="2026-10-29",
                   ledger=ledger, budget=40)
    assert ledger.today() <= 40
    assert "budget" in run.outcomes[0].detail


def test_a_refusal_is_kept_as_evidence(tmp_path: Path) -> None:
    w = wh(tmp_path)
    backfill(w, fetcher({COMI: (200, "<html>Request Rejected id 123</html>", "")}),
             [(COMI, "EGP")], run_date="2026-10-09")
    saved = json.loads((w.raw_price_history("2026-10-09", COMI).parent
                        / f"{COMI}.refusal.json").read_text())
    assert "Request Rejected" in saved["body_head"] and saved["http_status"] == 200


# --------------------------------------------- a refused security does not stall the queue

REJECTED = (200, "<html><head><title>Request Rejected</title></head></html>", "")
OLFI = "EGS30AL1C012"


def two_good(*isins: str) -> dict[str, tuple[int | None, str, str]]:
    return {i: (200, body([point("2026-10-06", 99.0, isin=i), point("2026-10-07", 100.0, isin=i)]), "")
            for i in isins}


def test_a_refused_security_does_not_stall_the_rest(tmp_path: Path) -> None:
    """The 2026-10-09..11-04 stall: OLFI first in the queue, refused every night."""
    w, other = wh(tmp_path), "EGS12345C017"
    first = backfill(w, fetcher({OLFI: REJECTED, **two_good(other)}), [(OLFI, "EGP"), (other, "EGP")],
                     run_date="2026-11-03")
    assert first.stopped_reason is None
    assert [o.status for o in first.outcomes] == ["blocked", "ok"]


def test_a_refused_security_is_asked_last(tmp_path: Path) -> None:
    w, a, b = wh(tmp_path), "EGS12345C017", "EGS67890C014"
    backfill(w, fetcher({OLFI: REJECTED}), [(OLFI, "EGP")], run_date="2026-11-03")
    f = fetcher({OLFI: REJECTED, **two_good(a, b)})
    run = backfill(w, f, [(OLFI, "EGP"), (a, "EGP"), (b, "EGP")], run_date="2026-11-04")
    assert [o.isin for o in run.outcomes] == [a, b, OLFI], "asked again, after everyone else"
    assert run.outcomes[-1].blocked and run.stopped_reason is None


def test_every_refused_security_is_recorded(tmp_path: Path) -> None:
    w, a, b = wh(tmp_path), "EGS12345C017", "EGS67890C014"
    f = fetcher({OLFI: REJECTED, a: REJECTED, b: REJECTED})
    run = backfill(w, f, [(OLFI, "EGP"), (a, "EGP"), (b, "EGP")], run_date="2026-11-04")
    assert [o.status for o in run.outcomes] == ["blocked"] * 3 and run.stopped_reason is None


def test_missed_nights_resume_where_collection_left_off(tmp_path: Path) -> None:
    w, a, b = wh(tmp_path), "EGS12345C017", "EGS67890C014"
    backfill(w, fetcher({OLFI: REJECTED, **two_good(a, b)}), [(OLFI, "EGP"), (a, "EGP"), (b, "EGP")],
             run_date="2026-11-01")
    after = fetcher({OLFI: two_good(OLFI)[OLFI]})
    late = backfill(w, after, [(OLFI, "EGP"), (a, "EGP"), (b, "EGP")], run_date="2026-11-20", skip_held=True)
    assert [o.status for o in late.outcomes] == ["already_held", "already_held", "ok"]
    assert len(after.calls) == 1


def test_nothing_is_collected_twice_across_nights(tmp_path: Path) -> None:
    w, a = wh(tmp_path), "EGS12345C017"
    backfill(w, fetcher(two_good(a)), [(a, "EGP")], run_date="2026-11-04", skip_held=True)
    f = fetcher(two_good(a))
    again = backfill(w, f, [(a, "EGP")], run_date="2026-11-05", skip_held=True)
    assert f.calls == [] and [o.status for o in again.outcomes] == ["already_held"]
    silver = pl.read_parquet(w.silver_daily_prices()).filter(pl.col("isin") == a)
    assert silver.height == 2, "each session once"


def test_last_refusals_reads_the_kept_evidence(tmp_path: Path) -> None:
    w = wh(tmp_path)
    for day in ("2026-10-09", "2026-11-04"):
        backfill(w, fetcher({OLFI: REJECTED}), [(OLFI, "EGP")], run_date=day, refresh=True)
    assert last_refusals(w) == {OLFI: date(2026, 11, 4)}
