"""The vertical slice end to end on PostgreSQL: scan → signal evidence → plan →
paper trade → track record. SYNTHETIC market data only (test-only)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from omie_web import services
from omie_web.app import create_app
from omie_web.db import migrate
from omie_web.models import AuditLog, SignalRecord
from omie_web.settings import PUBLIC_SITE_ENABLED, Settings
from trader.data import Series

DAYS = [date(2014, 1, 5) + timedelta(days=i) for i in range(3000)]


def sawtooth(n_cycles: int = 51, end_in_rise: int = 25) -> np.ndarray:
    out, level = [], 100.0
    for c in range(n_cycles):
        for _ in range(30 if c < n_cycles - 1 else end_in_rise):
            level *= 1.01
            out.append(level)
        if c < n_cycles - 1:
            for _ in range(20):
                level *= 0.99
                out.append(level)
    return np.asarray(out)


def synthetic_market(_root: Path) -> list[Series]:
    close = sawtooth()
    n = len(close)
    noise = 100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, n)))
    return [Series("EGSAAAAAA001", "SYNA", DAYS[:n], close, np.ones(n), set(), "categoryA", False),
            Series("EGSBBBBBB001", "SYNB", DAYS[:n], noise, np.ones(n), set(), "categoryD", False)]


@pytest.fixture(scope="session")
def migrated(pg_url: str) -> str:
    migrate(pg_url)
    return pg_url


@pytest.fixture()
def db(migrated: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated)
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE audit_log, paper_trades, plans, signals, scan_runs, owner_limits "
                          "RESTART IDENTITY CASCADE"))
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture()
def client(migrated: str, db: sessionmaker[Session]) -> TestClient:
    app = create_app(Settings(database_url=migrated, warehouse_root=Path("unused")), loader=synthetic_market)
    return TestClient(app)


def token(client: TestClient) -> str:
    match = re.search(r'name="token" value="([^"]+)"', client.get("/").text)
    assert match
    return match.group(1)


# ---------------------------------------------------------------- schema and services

def test_migrations_create_the_application_schema(migrated: str) -> None:
    tables = set(inspect(create_engine(migrated)).get_table_names())
    assert {"scan_runs", "signals", "owner_limits", "plans", "paper_trades", "audit_log",
            "alembic_version"} <= tables


def test_a_scan_stores_each_signal_with_the_evidence_it_was_emitted_with(db: sessionmaker[Session]) -> None:
    with db() as s:
        run = services.run_scan(s, Path("unused"), loader=synthetic_market)
        s.commit()
        sigs = {x.ticker: x for x in run.signals if x.setup == "breakout_20d"}
        assert run.securities == 2 and run.family_size == 8
        a = sigs["SYNA"]
        assert a.status == "actionable" and a.occurrences >= 30 and a.q_value <= 0.10
        assert a.base_rate is not None and a.hit_rate is not None and a.hit_rate > a.base_rate
        assert a.t0_eligible and "EGX BFF market-watch daily captures" in a.inputs
        assert s.query(AuditLog).filter_by(action="scan").count() == 1


def test_plan_is_sized_by_the_engine_inside_the_owners_limits(db: sessionmaker[Session]) -> None:
    with db() as s:
        services.set_limits(s, 100_000, 0.01, 0.20)
        plan = services.create_plan(s, isin="EGSAAAAAA001", ticker="SYNA", direction="BUY",
                                    entry=50.0, stop=48.0, target=54.0)
        assert (plan.shares, plan.binding_limit, plan.max_loss) == (400, "position cap", 800.0)
        assert plan.limits_snapshot["placeholder"] is False
        with pytest.raises(ValueError, match="losing side"):
            services.create_plan(s, isin="X", ticker="X", direction="BUY", entry=50, stop=52, target=60)
        with pytest.raises(ValueError, match="winning side"):
            services.create_plan(s, isin="X", ticker="X", direction="SELL", entry=50, stop=52, target=55)


def test_paper_trade_round_trip_feeds_the_track_record(db: sessionmaker[Session]) -> None:
    with db() as s:
        services.run_scan(s, Path("unused"), loader=synthetic_market)
        sig = s.query(SignalRecord).filter_by(ticker="SYNA", setup="breakout_20d").one()
        plan = services.create_plan(s, isin=sig.isin, ticker=sig.ticker, direction="BUY",
                                    entry=50.0, stop=48.0, target=54.0, signal_id=sig.id)
        trade = services.open_paper_trade(s, plan.id)
        services.close_paper_trade(s, trade.id, 54.0, "target")
        with pytest.raises(ValueError, match="already closed"):
            services.close_paper_trade(s, trade.id, 55.0, "again")
        [row] = services.track_record(s)
        assert (row.setup, row.closed, row.wins) == ("breakout_20d", 1, 1)
        assert row.average_r == pytest.approx(2.0) and row.total_pnl == pytest.approx(4.0 * plan.shares)


# ---------------------------------------------------------------- the website

def test_the_whole_slice_through_the_pages(client: TestClient) -> None:
    tok = token(client)
    assert client.post("/scan", data={"token": tok}, follow_redirects=False).status_code == 303
    home = client.get("/").text
    assert "SYNA" in home and "Actionable" in home
    sig_id = re.search(r'href="/signals/(\d+)">SYNA</a> · breakout_20d', home).group(1)  # type: ignore[union-attr]
    page = client.get(f"/signals/{sig_id}").text
    assert "independent past occurrences" in page and "Base rate" in page and "q (luck-adjusted)" in page
    resp = client.post("/plans", data={"token": tok, "isin": "EGSAAAAAA001", "ticker": "SYNA",
                                       "direction": "BUY", "entry": "50", "stop": "48", "target": "54",
                                       "signal_id": sig_id}, follow_redirects=False)
    assert resp.status_code == 303
    plan_url = resp.headers["location"]
    assert "Binding limit" in client.get(plan_url).text
    assert client.post(f"{plan_url}/open", data={"token": tok}, follow_redirects=False).status_code == 303
    journal = client.get("/journal").text
    trade_id = re.search(r'/trades/(\d+)/close', journal).group(1)  # type: ignore[union-attr]
    client.post(f"/trades/{trade_id}/close", data={"token": tok, "close_price": "54"})
    assert "breakout_20d" in client.get("/journal").text


def test_an_invalid_plan_is_shown_as_an_error_not_saved(client: TestClient) -> None:
    resp = client.post("/plans", data={"token": token(client), "isin": "X", "ticker": "X", "direction": "BUY",
                                       "entry": "50", "stop": "55", "target": "60"})
    assert resp.status_code == 200 and "losing side" in resp.text


def test_arabic_pages_are_right_to_left(client: TestClient) -> None:
    page = client.get("/?lang=ar").text
    assert 'dir="rtl"' in page and "الماسح" in page
    assert 'dir="rtl"' in client.get("/journal").text, "the language choice is remembered"


def test_a_post_without_the_form_token_is_refused(client: TestClient) -> None:
    assert client.post("/scan", data={"token": "forged"}).status_code == 403


def test_a_foreign_host_is_refused(client: TestClient) -> None:
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_there_is_no_public_mode() -> None:
    assert PUBLIC_SITE_ENABLED is False
    from omie_web.settings import BIND_HOST
    assert BIND_HOST == "127.0.0.1"
