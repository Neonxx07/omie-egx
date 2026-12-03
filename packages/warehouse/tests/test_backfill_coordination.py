"""Backfill coordination: cross-day resume, a shared lock and a shared daily
request budget with the daily collector. SYNTHETIC responses only."""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

from warehouse.egx_http import DAILY_REQUEST_BUDGET, CollectionLock, RequestLedger
from warehouse.layout import Warehouse
from warehouse.price_history import backfill
from warehouse.staging import ENTRY_POINT

from test_universe_and_prices import COMI, GOOD, body, fetcher, point  # type: ignore[import-not-found]

OTHER = "EGS38191C010"


def wh(tmp_path: Path) -> Warehouse:
    w = Warehouse(root=tmp_path / "wh")
    w.ensure()
    return w


def test_the_lock_is_exclusive_and_released(tmp_path: Path) -> None:
    first, second = CollectionLock(tmp_path), CollectionLock(tmp_path)
    assert first.acquire()
    assert not second.acquire(wait_seconds=0), "a second job must not run at the same time"
    first.release()
    assert second.acquire()
    second.release()


def test_the_lock_excludes_another_process(tmp_path: Path) -> None:
    lock = CollectionLock(tmp_path)
    assert lock.acquire()
    probe = ("import sys; from pathlib import Path; from warehouse.egx_http import CollectionLock; "
             f"sys.exit(0 if CollectionLock(Path({str(tmp_path)!r})).acquire() else 7)")
    assert subprocess.run([sys.executable, "-c", probe]).returncode == 7
    lock.release()
    assert subprocess.run([sys.executable, "-c", probe]).returncode == 0


def test_the_ledger_counts_per_day_and_survives_reopening(tmp_path: Path) -> None:
    ledger = RequestLedger(tmp_path)
    ledger.add(3, day=date(2026, 10, 27))
    ledger.add(2, day=date(2026, 10, 27))
    ledger.add(1, day=date(2026, 10, 28))
    again = RequestLedger(tmp_path)
    assert again.today(date(2026, 10, 27)) == 5 and again.today(date(2026, 10, 28)) == 1


def test_pending_mode_resumes_across_days_without_asking_again(tmp_path: Path) -> None:
    w = wh(tmp_path)
    backfill(w, fetcher({COMI: GOOD}), [(COMI, "EGP")], run_date="2026-10-27")
    f = fetcher({COMI: GOOD, OTHER: (200, body([point("2026-10-07", isin=OTHER)]), "")})
    run = backfill(w, f, [(COMI, "EGP"), (OTHER, "EGP")], run_date="2026-10-28", skip_held=True)
    assert [o.status for o in run.outcomes] == ["already_held", "ok"]
    assert len(f.calls) == 1 and OTHER in f.calls[0]


def test_without_pending_a_new_day_refetches(tmp_path: Path) -> None:
    """The original same-day checkpoint behaviour is unchanged."""
    w = wh(tmp_path)
    backfill(w, fetcher({COMI: GOOD}), [(COMI, "EGP")], run_date="2026-10-27")
    f = fetcher({COMI: GOOD})
    backfill(w, f, [(COMI, "EGP")], run_date="2026-10-28")
    assert len(f.calls) == 1


def test_the_daily_budget_stops_the_backfill_before_it_is_exceeded(tmp_path: Path) -> None:
    ledger = RequestLedger(tmp_path)
    ledger.add(DAILY_REQUEST_BUDGET - 3)
    calls: list[str] = []

    def counting(url: str):
        calls.append(url)
        ledger.add(1)
        return GOOD
    isins = [COMI, OTHER, "EGS30291C016"]
    run = backfill(wh(tmp_path), counting, [(i, "EGP") for i in isins], run_date="2026-10-27",
                   ledger=ledger, budget=DAILY_REQUEST_BUDGET)
    # 37 used: 37+2 and 38+2 fit (room kept for a possible fallback); 39+2 would not.
    assert len(calls) == 2
    assert run.stopped_reason and "budget" in run.stopped_reason
    assert ledger.today() <= DAILY_REQUEST_BUDGET


def test_the_scheduled_job_takes_the_lock_and_counts_its_requests() -> None:
    assert "CollectionLock" in ENTRY_POINT and "RequestLedger" in ENTRY_POINT
    assert "wait_seconds=1200" in ENTRY_POINT, "the perishable capture waits rather than skips"
    compile(ENTRY_POINT, "run_daily.py", "exec")
