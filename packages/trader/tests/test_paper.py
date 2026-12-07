"""The live paper portfolio's rules (trader.paper) — SYNTHETIC markets and screens (test-only)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from trader.paper import RULES, RULES_SHA256, PaperLedger, Snapshot, advance, report
from trader.value import ValueRow

D0 = date(2026, 11, 2)


def day(n: int) -> date:
    return D0 + timedelta(days=n)


def row(k: int, *, flags: tuple[str, ...] = ()) -> ValueRow:
    return ValueRow(isin=f"EGS{k:05d}C010", ticker=f"S{k:02d}", sector="X", trade_date=D0, close=10.0,
                    pe=2.0 + k, earnings_yield=1 / (2.0 + k), dividend_yield=None, market_cap=None,
                    median_value_traded=5e6, sector_median_pe=None, sector_percentile=None, market_percentile=1.0,
                    flags=flags)


def market(days: list[date], *, price: float = 10.0, n: int = 15,
           over: dict[str, dict[str, Snapshot]] | None = None) -> dict:
    out: dict = {}
    for d in days:
        out[d] = {f"EGS{k:05d}C010": Snapshot(price, 1e6) for k in range(1, n + 1)}
        out[d].update((over or {}).get(d.isoformat(), {}))
    return out


def ledger(tmp_path: Path, decided: date = date(2026, 11, 1)) -> PaperLedger:
    return PaperLedger(tmp_path / "paper.jsonl", clock=lambda: datetime.combine(decided, datetime.min.time(),
                                                                                 tzinfo=timezone.utc))


def run(lg: PaperLedger, mk: dict, screen: list[ValueRow] | None = None, *, rf: float = 0.0,
        egx30: dict | None = None, egx70: dict | None = None) -> list[dict]:
    rows = screen if screen is not None else [row(k) for k in range(1, 16)]
    return advance(lg, mk, egx30=egx30 or {}, egx70=egx70 or {}, risk_free=lambda d: rf, screen=lambda: rows)


def events(lg: PaperLedger, kind: str) -> list[dict]:
    return [e for e in lg.lines() if e["event"] == kind]


def test_the_rules_are_frozen_in_the_first_line(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    first = lg.lines()[0]
    assert first["event"] == "genesis" and first["rules_sha256"] == RULES_SHA256 and first["rules"]["slots"] == 10


def test_a_ledger_with_other_rules_refuses_to_continue(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    lines = lg.path.read_text().splitlines()
    first = json.loads(lines[0])
    first["rules_sha256"] = "0" * 64
    lg.path.write_text("\n".join([json.dumps(first), *lines[1:]]) + "\n")
    with pytest.raises(RuntimeError):
        run(lg, market([day(0), day(1)]))


def test_formation_takes_the_top_ten_without_flags_and_keeps_the_whole_ranking(tmp_path: Path) -> None:
    screen = [row(1, flags=("P/E too low",)), *[row(k) for k in range(2, 16)]]
    lg = ledger(tmp_path)
    run(lg, market([day(0)]), screen)
    [f] = events(lg, "formation")
    assert f["id"] == "2026-11" and f["data_date"] == day(0).isoformat()
    assert [x["ticker"] for x in f["selected"]] == [f"S{k:02d}" for k in range(2, 12)]
    assert f["ranking"][0]["flags"] == ["P/E too low"] and len(f["ranking"]) == 11
    assert not events(lg, "trade"), "nothing is bought on the formation session"


def test_entry_is_at_the_next_sessions_close_after_costs_in_whole_shares(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    run(lg, market([day(0), day(1)], price=10.0) | {day(1): {f"EGS{k:05d}C010": Snapshot(12.5, 1e6)
                                                               for k in range(1, 16)}})
    buys = events(lg, "trade")
    assert len(buys) == 10 and {b["session"] for b in buys} == {day(1).isoformat()}
    assert all(b["price"] == 12.5 and b["value"] + b["cost"] <= 10_000 < b["value"] + b["cost"] + 2 * 12.5
               for b in buys), "the most whole shares that fit EGP 10,000 a slot with their costs"
    [m] = events(lg, "mark")
    assert m["rebalance"] and m["value"] == pytest.approx(100_000 - sum(b["cost"] for b in buys))


def test_entry_waits_for_the_first_close_after_the_decision(tmp_path: Path) -> None:
    """EGX's stock-info lags a session: data for day 0 is decided on day 1, after day 1's close."""
    lg = ledger(tmp_path, decided=day(1))
    run(lg, market([day(0)]))
    assert events(lg, "formation")[0]["decided_on"] == day(1).isoformat()
    run(lg, market([day(0), day(1)]))
    assert events(lg, "trade") == [], "day 1's close was already known when the portfolio was decided"
    run(lg, market([day(0), day(1), day(2)]))
    assert {t["session"] for t in events(lg, "trade")} == {day(2).isoformat()}


def test_running_twice_writes_nothing_twice(tmp_path: Path) -> None:
    lg, mk = ledger(tmp_path), market([day(0), day(1), day(2)])
    run(lg, market([day(0)]))
    run(lg, mk)
    n = len(lg.lines())
    assert run(lg, mk) == [] and len(lg.lines()) == n


def test_missed_runs_are_caught_up_session_by_session(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    run(lg, market([day(k) for k in range(6)]))
    assert [m["session"] for m in events(lg, "mark")] == [day(k).isoformat() for k in range(1, 6)]
    assert len(events(lg, "trade")) == 10, "one entry, not one per missed session"


def test_a_stock_that_does_not_trade_at_entry_leaves_its_slot_in_cash(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    mk = market([day(0), day(1)])
    del mk[day(1)]["EGS00001C010"]
    run(lg, mk)
    [cash] = events(lg, "slot_in_cash")
    assert cash["ticker"] == "S01" and len(events(lg, "trade")) == 9
    assert 10_000 <= events(lg, "mark")[-1]["cash"] < 10_000 + 9 * 30, "its tenth, plus each slot's rounding"


def test_a_new_dividend_is_credited_once_net_of_tax(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    paid = Snapshot(10.0, 1e6, dividend=0.5, pay_date=day(5))
    mk = market([day(k) for k in range(5)], over={day(3).isoformat(): {"EGS00001C010": paid},
                                              day(4).isoformat(): {"EGS00001C010": paid}})
    run(lg, mk)
    [d] = events(lg, "dividend")
    bought = next(t["shares"] for t in events(lg, "trade") if t["isin"] == "EGS00001C010")
    assert d["session"] == day(3).isoformat() and d["shares"] == bought
    assert d["gross"] == 0.5 * bought and d["net"] == pytest.approx(0.5 * bought * (1 - RULES["dividend_tax"]))


def test_the_dividend_already_paid_before_entry_is_not_credited(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    old = Snapshot(10.0, 1e6, dividend=0.5, pay_date=date(2026, 5, 1))
    mk = market([day(k) for k in range(4)], over={d.isoformat(): {"EGS00001C010": old} for d in (day(1), day(2))})
    run(lg, mk)
    assert events(lg, "dividend") == []


def test_a_bonus_issue_multiplies_the_shares_and_a_cash_increase_does_not(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    mk = market([day(k) for k in range(4)], over={
        d.isoformat(): {"EGS00001C010": Snapshot(5.0, 2e6), "EGS00002C010": Snapshot(10.0, 1.5e6)}
        for d in (day(2), day(3))})
    run(lg, mk)
    changes = {e["isin"]: e for e in events(lg, "share_change")}
    assert changes["EGS00001C010"]["applied"] and changes["EGS00001C010"]["ratio"] == 2
    assert not changes["EGS00002C010"]["applied"]
    last = events(lg, "mark")[-1]["positions"]
    bought = {t["isin"]: t["shares"] for t in events(lg, "trade")}
    assert last["EGS00001C010"][0] == 2 * bought["EGS00001C010"]
    assert last["EGS00002C010"][0] == bought["EGS00002C010"]
    assert len(events(lg, "share_change")) == 2, "each change once"


def test_the_next_month_rebalances_and_closes_the_period_against_benchmarks(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    nov, dec = [day(k) for k in range(3)], [date(2026, 12, 1), date(2026, 12, 2)]
    run(lg, market(nov[:1]))
    run(lg, market(nov), egx30={d: 100.0 for d in nov}, egx70={d: 50.0 for d in nov})
    december = [row(k) for k in range(6, 16)] + [row(k) for k in range(1, 6)]
    run(lg, market(nov + dec[:1]), december, rf=0.2)
    assert [f["id"] for f in events(lg, "formation")] == ["2026-11", "2026-12"]
    mk = market(nov + dec)
    run(lg, mk, december, rf=0.2, egx30={**{d: 100.0 for d in nov}, dec[1]: 110.0},
        egx70={**{d: 50.0 for d in nov}, dec[1]: 45.0})
    [p] = events(lg, "period_close")
    assert p["from"] == nov[1].isoformat() and p["to"] == dec[1].isoformat()
    assert p["egx30"] == pytest.approx(0.10) and p["egx70"] == pytest.approx(-0.10) and p["tbill"] > 0
    sold = {t["ticker"] for t in events(lg, "trade") if t["side"] == "sell"}
    bought_dec = {t["ticker"] for t in events(lg, "trade") if t["side"] == "buy" and t["session"] == dec[1].isoformat()}
    assert sold == {"S01", "S02", "S03", "S04", "S05"} and bought_dec == {"S11", "S12", "S13", "S14", "S15"}


def test_a_position_that_cannot_be_sold_is_sold_when_it_trades(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    nov, dec = [day(0), day(1)], [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)]
    run(lg, market(nov[:1]))
    run(lg, market(nov))
    december = [row(k) for k in range(2, 16)]
    run(lg, market(nov + dec[:1]), december)
    mk = market(nov + dec)
    del mk[dec[1]]["EGS00001C010"]
    run(lg, mk, december)
    [pending] = events(lg, "pending_sale")
    sale = [t for t in events(lg, "trade") if t["isin"] == "EGS00001C010" and t["side"] == "sell"]
    assert pending["session"] == dec[1].isoformat() and [t["session"] for t in sale] == [dec[2].isoformat()]


def test_a_tampered_ledger_is_refused_and_reported(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    run(lg, market([day(0), day(1)]))
    text = lg.path.read_text().replace('"price": 10.0', '"price": 9.0', 1)
    lg.path.write_text(text)
    assert report(lg)[0].startswith("PAPER LEDGER BROKEN")
    with pytest.raises(RuntimeError):
        run(lg, market([day(0), day(1), day(2)]))


def test_the_report_states_returns_costs_and_benchmarks(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    assert "buys at the next session's close" in report(lg)[0]
    run(lg, market([day(0), day(1), day(2)]), egx30={day(1): 100.0, day(2): 105.0})
    text = "\n".join(report(lg))
    assert "EGX 30 +5.0%" in text and "EGX 70 EWI n/a" in text and "costs paid EGP" in text
    assert "not a recommendation" in text


def test_a_cost_change_is_recorded_once_and_only_later_trades_use_it(tmp_path: Path) -> None:
    from trader.costs import BROKER_2026, BROKER_2026_LAW153, order_cost

    lg = ledger(tmp_path)
    run(lg, market([day(0)]))
    run(lg, market([day(0), day(1)]))
    old = events(lg, "trade")
    assert all(b["cost"] == pytest.approx(order_cost(b["value"], BROKER_2026)) for b in old)

    rows = [row(k) for k in range(1, 16)]
    mk = market([day(0), day(1), day(2)])
    with pytest.raises(ValueError):
        advance(lg, mk, egx30={}, egx70={}, risk_free=lambda d: 0.0, screen=lambda: rows, costs=BROKER_2026_LAW153)
    for _ in range(2):
        advance(lg, mk, egx30={}, egx70={}, risk_free=lambda d: 0.0, screen=lambda: rows,
                costs=BROKER_2026_LAW153, costs_words="owner: switch")
    [change] = events(lg, "costs_changed")
    assert change["source"] == BROKER_2026_LAW153.source and change["owner_words"] == "owner: switch"
    assert lg.lines()[0]["rules_sha256"] == RULES_SHA256          # the frozen rules are untouched
    assert [b["cost"] for b in events(lg, "trade")[: len(old)]] == [b["cost"] for b in old]
    assert not lg.verify()


def test_trades_after_the_change_pay_the_new_stamp(tmp_path: Path) -> None:
    from trader.costs import BROKER_2026_LAW153, order_cost

    lg = ledger(tmp_path)
    rows = [row(k) for k in range(1, 16)]
    advance(lg, market([day(0)]), egx30={}, egx70={}, risk_free=lambda d: 0.0, screen=lambda: rows,
            costs=BROKER_2026_LAW153, costs_words="owner: switch")
    advance(lg, market([day(0), day(1)]), egx30={}, egx70={}, risk_free=lambda d: 0.0, screen=lambda: rows,
            costs=BROKER_2026_LAW153, costs_words="owner: switch")
    buys = events(lg, "trade")
    assert len(buys) == 10
    assert all(b["cost"] == pytest.approx(order_cost(b["value"], BROKER_2026_LAW153)) for b in buys)


# --- D8 currency fix (2026-12-07) -------------------------------------------------------------

def test_dollar_closes_become_pounds_and_a_dollar_row_without_a_rate_is_left_out(tmp_path: Path) -> None:
    import polars as pl

    from trader.paper import market_from_history

    rows = [{"isin": f"EGS{k:05d}C010", "trade_date": d, "close": 10.0, "listed_shares": 1e6,
             "last_cash_dividend": None, "last_dividend_pay_date": None, "currency": "L.E"}
            for d in (day(0), day(10)) for k in range(1, 51)]
    rows += [{"isin": "USD01", "trade_date": d, "close": 2.0, "listed_shares": 1e6, "last_cash_dividend": 0.1,
              "last_dividend_pay_date": None, "currency": "US$"} for d in (day(0), day(10))]
    path = tmp_path / "info.parquet"
    pl.DataFrame(rows, infer_schema_length=None).write_parquet(path)
    mk = market_from_history(path, {day(0): 50.0})            # no rate within 5 days of day(10)
    snap = mk[day(0)]["USD01"]
    assert (snap.close, snap.native_close, snap.currency) == (100.0, 2.0, "USD") and snap.dividend == pytest.approx(5.0)
    assert mk[day(0)]["EGS00001C010"].close == 10.0 and "USD01" not in mk[day(10)]


def test_a_ledger_from_before_the_fix_recounts_its_dollar_shares_once(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    lg.append([{"event": "genesis", "rules": RULES, "rules_sha256": RULES_SHA256, "capital": 2000.0},
               {"event": "formation", "id": "2026-11", "data_date": day(0), "decided_on": day(0), "selected": []},
               # before the fix: EGP 2,000 "bought" 1,000 shares at the USD price 2.0 taken as pounds
               {"event": "trade", "formation": "2026-11", "session": day(1), "isin": "USD01", "ticker": "U",
                "side": "buy", "shares": 1000.0, "price": 2.0, "value": 2000.0, "cost": 0.0},
               {"event": "rebalanced", "formation": "2026-11", "session": day(1)},
               {"event": "mark", "session": day(1), "value": 2000.0, "cash": 0.0, "positions": {},
                "tbill": 1.0, "rebalance": True}])
    usd = {day(1): Snapshot(100.0, 1e6, currency="USD", native_close=2.0),      # rate 50
           day(2): Snapshot(102.0, 1e6, currency="USD", native_close=2.0)}      # rate 51: the dollar rose 2%
    mk = {d: {"USD01": s} for d, s in usd.items()}
    run(lg, mk)
    (fix,) = events(lg, "currency_correction")
    assert fix["shares_before"] == 1000.0 and fix["shares_after"] == pytest.approx(20.0)
    assert events(lg, "mark")[-1]["value"] == pytest.approx(2040.0)            # the dollar's 2% is now counted
    run(lg, mk | {day(3): {"USD01": Snapshot(102.0, 1e6, currency="USD", native_close=2.0)}})
    assert len(events(lg, "currency_correction")) == 1 and len(events(lg, "currency_fix")) == 1


def test_a_holding_with_no_close_at_all_is_never_valued_at_zero(tmp_path: Path) -> None:
    lg = ledger(tmp_path)
    lg.append([{"event": "genesis", "rules": RULES, "rules_sha256": RULES_SHA256, "capital": 1000.0},
               {"event": "currency_fix"},
               {"event": "formation", "id": "2026-11", "data_date": day(0), "decided_on": day(0), "selected": []},
               {"event": "trade", "formation": "2026-11", "session": day(1), "isin": "GONE", "ticker": "G",
                "side": "buy", "shares": 10.0, "price": 10.0, "value": 100.0, "cost": 0.0},
               {"event": "rebalanced", "formation": "2026-11", "session": day(1)}])
    with pytest.raises(RuntimeError, match="no close held for GONE"):
        run(lg, market([day(2)]))
