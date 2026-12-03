"""Value screen v2 (trader.value_v2) and v2 on the paper engine — SYNTHETIC stock-info and forms (test-only)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pytest

from trader.paper import RULES_SHA256, PaperLedger, Snapshot, advance
from trader.value_v2 import RULES_V2, RULES_V2_SHA256, filed_value_screen

SESSIONS = [date(2026, 10, 1) + timedelta(days=k) for k in range(10)]
T = SESSIONS[-1]


def isin(k: int) -> str:
    return f"EGS{k:05d}C010"


def write(root: Path, *, skip: dict[int, int] | None = None, pe: dict[int, float] | None = None,
          vt: dict[int, float] | None = None, forms: list[dict[str, object]] | None = None) -> None:
    """60 stocks, 10 sessions; market cap EGP 1bn each; ``skip`` k -> sessions not traded."""
    rows = []
    for k in range(1, 61):
        for n, d in enumerate(SESSIONS):
            if n < (skip or {}).get(k, 0):
                continue
            rows.append({"isin": isin(k), "reuters": f"S{k:02d}.CA", "sector": "X", "trade_date": d, "close": 10.0,
                         "value_traded": (vt or {}).get(k, 5e6), "market_cap": 1e9, "pe": (pe or {}).get(k, 10.0),
                         "dividend_yield": None, "listed_shares": 1e8})
    d = root / "silver" / "stock_info_history"
    d.mkdir(parents=True)
    pl.DataFrame(rows).write_parquet(d / "stock_info_history.parquet")
    f = root / "silver" / "statement_announcements"
    f.mkdir(parents=True)
    base = {"comparative_net_profit": None, "currency": "EGP", "scope": "consolidated"}
    pl.DataFrame([{**base, **x} for x in (forms or [])]).write_parquet(f / "statement_announcements.parquet")


def fy(k: int, profit: float, *, year: int = 2025, announced: str = "2026-03-01T10:00:00") -> dict[str, object]:
    return {"isin": isin(k), "announced_at": announced, "period_start": f"{year}-01-01",
            "period_end": f"{year}-12-31", "net_profit": profit}


def test_v2_ranks_on_filed_earnings_not_on_egx_pe(tmp_path: Path) -> None:
    # Stock 1 looks cheapest on EGX's P/E (2.0) but filed little; stock 2 filed the most.
    write(tmp_path, pe={1: 2.0}, forms=[fy(1, 50e6), fy(2, 200e6), fy(3, 120e6)])
    rows = filed_value_screen(tmp_path)
    assert [r.ticker for r in rows] == ["S02", "S03", "S01"]
    assert rows[0].pe == pytest.approx(5.0) and "EGX P/E 10.0" in rows[0].notes[0]


def test_no_filed_twelve_months_or_a_loss_is_not_ranked(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, -5e6), fy(2, 100e6)])
    assert [r.ticker for r in filed_value_screen(tmp_path)] == ["S02"]


def test_forms_announced_after_the_data_date_are_not_seen(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6), fy(2, 100e6, announced="2026-10-11T10:00:00")])
    assert [r.ticker for r in filed_value_screen(tmp_path)] == ["S01"]


def test_illiquid_or_rarely_traded_stocks_are_not_ranked(tmp_path: Path) -> None:
    write(tmp_path, skip={1: 3}, vt={2: 5e5}, forms=[fy(1, 100e6), fy(2, 100e6), fy(3, 100e6)])
    assert [r.ticker for r in filed_value_screen(tmp_path)] == ["S03"], "7 of 10 sessions < 80%; EGP 0.5m < 1m"


def test_a_filed_pe_below_three_is_flagged(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 400e6), fy(2, 100e6)])
    rows = filed_value_screen(tmp_path)
    assert rows[0].ticker == "S01" and rows[0].flags and "suspiciously low" in rows[0].flags[0]
    assert not rows[1].flags


def test_a_quarantine_counts_only_inside_the_window(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6), fy(2, 100e6)])
    rows = {r.ticker: r for r in filed_value_screen(tmp_path, quarantined_since={isin(1): SESSIONS[2],
                                                                                 isin(2): date(2026, 1, 1)})}
    assert rows["S01"].flags and not rows["S02"].flags


def test_v2_runs_on_the_same_engine_with_its_own_frozen_rules(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(k, 100e6 + k) for k in range(1, 13)])
    lg = PaperLedger(tmp_path / "v2.jsonl", clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    mk = {d: {isin(k): Snapshot(10.0, 1e8) for k in range(1, 61)} for d in [date(2026, 11, 1), date(2026, 11, 2)]}
    rows = filed_value_screen(tmp_path)
    advance(lg, mk, egx30={}, egx70={}, risk_free=lambda d: 0.0, screen=lambda: rows, rules=RULES_V2)
    first, formation = lg.lines()[0], [e for e in lg.lines() if e["event"] == "formation"][0]
    assert first["rules_sha256"] == RULES_V2_SHA256 != RULES_SHA256 and first["rules"]["version"] == 2
    assert len(formation["selected"]) == 10 and "notes" in formation["selected"][0]
    with pytest.raises(RuntimeError, match="new ledger"):
        advance(lg, mk, egx30={}, egx70={}, risk_free=lambda d: 0.0, screen=lambda: rows)
