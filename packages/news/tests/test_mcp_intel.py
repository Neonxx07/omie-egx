"""ESTHMR MCP acquisition (news.mcp_intel) — SYNTHETIC responses shaped like the 2026-11-07 audit (test-only)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from news.mcp_intel import USEFUL, IntelStore, PlannedCall, annotate, normalise, plan

KNOWN = {"FERC", "SMFR", "OLFI", "COMI"}

MOVED = {"session": "2026-11-05",
         "rose": [{"ticker": "FERC", "change": 19.99, "close": 72.0, "volumeVsUsual": 16.5, "sector": "Basic Resources",
                   "filings": [], "newsCount": 0},
                  {"ticker": "SMFR", "change": 18.5, "close": 227.7, "volumeVsUsual": 7.1, "sector": "Trade",
                   "filings": [{"date": "2026-11-05", "kind": "Regulator statement", "title": "Release from FRA"}],
                   "newsCount": 0}],
         "fell": [], "flows": [{"group": "Non-Arab foreigners", "net": 222554239}]}
NEWS = {"items": [
    {"published": "2026-11-07T10:30:24Z", "outlet": "Al Mal News", "headline": "Central Bank: Foreign currency deposits "
     "rise to 3.521 trillion pounds", "event": "macro", "link": "https://almalnews.com/1"},
    {"published": "2026-11-07T07:15:37Z", "outlet": "Al Mal News", "headline": "Egg prices today, Saturday, 7-11-2026 "
     "in Egypt", "link": "https://almalnews.com/2"},
    {"published": "2026-11-07T09:00:00Z", "outlet": "Al Borsa", "headline": "Ferchem Misr (FERC.CA) signs a new export "
     "contract", "event": "contract", "link": "https://alborsaanews.com/3"}]}
FILINGS = {"filings": [], "recent": [{"date": "2026-11-03", "ticker": "SMFR", "heading": "Release from Samad Misr "
           "-EGYFERT (SMFR.CA) Regarding the Company's Natural Gas Supplies", "kindName": "Statement",
           "url": "https://www.egx.com.eg/ar/NewsDetails.aspx?NewsID=296995"}]}


def store(tmp_path: Path) -> IntelStore:
    return IntelStore(tmp_path)


def test_what_moved_becomes_move_events_with_what_was_on_record() -> None:
    ev = normalise("what_moved", {}, MOVED, known=KNOWN, retrieved="2026-11-07T12:00:00+00:00")
    moves = [e for e in ev if e.kind == "move"]
    assert [e.tickers for e in moves] == [["FERC"], ["SMFR"]]
    assert moves[0].extracted["on_record"] is False and moves[1].extracted["on_record"] is True
    assert moves[0].published == "2026-11-05" and moves[0].retrieved.startswith("2026-11-07"), "kept apart"
    assert any(e.kind == "macro" and "foreigners" in e.title for e in ev)


def test_news_keeps_the_outlet_link_and_finds_tickers_in_headlines() -> None:
    ev = {e.url: e for e in normalise("market_news", {}, NEWS, known=KNOWN)}
    assert ev["https://alborsaanews.com/3"].tickers == ["FERC"]
    assert ev["https://alborsaanews.com/3"].source == "outlet: Al Borsa"


def test_noise_and_unrelated_news_score_low_and_company_events_high(tmp_path: Path) -> None:
    s = store(tmp_path)
    s.record(PlannedCall("market_news", {}, "", 3, "market_news"), NEWS, known=KNOWN, focus={"OLFI"}, movers={"FERC"})
    by = {e["url"]: e for e in s.events().values()}
    assert by["https://almalnews.com/2"]["relevance"] < 0, "egg prices are noise"
    assert by["https://alborsaanews.com/3"]["relevance"] >= USEFUL, "a contract by today's mover"
    assert by["https://almalnews.com/1"]["relevance"] < USEFUL


def test_the_same_event_is_stored_once_and_the_call_log_measures_yield(tmp_path: Path) -> None:
    s = store(tmp_path)
    c = PlannedCall("search_filings", {"query": "natural gas"}, "theme", 2, "search_filings:gas")
    first = s.record(c, FILINGS, known=KNOWN, focus=set(), movers={"SMFR"})
    again = s.record(c, FILINGS, known=KNOWN, focus=set(), movers={"SMFR"})
    assert (first["new"], again["new"]) == (1, 0) and len(s.events()) == 1
    assert first["anomaly_linked"] == 1 and first["response_sha256"]
    y = s.yields()["search_filings"]
    assert y["calls"] == 2 and y["useful"] == 1 and y["useful_per_call"] == pytest.approx(0.5)


def test_no_response_is_stored_only_its_hash(tmp_path: Path) -> None:
    s = store(tmp_path)
    s.record(PlannedCall("what_moved", {}, "", 0, "what_moved"), MOVED, known=KNOWN, focus=set(), movers=set())
    text = s.calls_path.read_text()
    assert "Release from FRA" not in text and "response_sha256" in text


def test_an_interpretation_is_labelled_and_never_replaces_evidence(tmp_path: Path) -> None:
    s = store(tmp_path)
    s.record(PlannedCall("search_filings", {}, "", 2, "x"), FILINGS, known=KNOWN, focus=set(), movers=set())
    [eid] = s.events()
    annotate(s, eid, "supplies probably resumed", confidence="hypothesis")
    e = s.events()[eid]
    assert e["interpretation"][0]["confidence"] == "hypothesis" and "Natural Gas" in e["evidence"]["heading"]
    with pytest.raises(ValueError):
        annotate(s, eid, "it is certain", confidence="fact")


def test_an_unknown_tool_is_refused() -> None:
    with pytest.raises(ValueError):
        normalise("post_to_group_chat", {}, {}, known=KNOWN)


def test_plan_puts_unexplained_movers_first_and_stays_in_omies_share(tmp_path: Path) -> None:
    s = store(tmp_path)
    calls = plan(s, day=date(2026, 11, 7), focus=["OLFI", "COMI"], unexplained=["FERC"])
    assert calls[0].tool == "what_moved"
    order = [c.company for c in calls if c.company]
    assert order[0] == "FERC" and set(order) == {"FERC", "OLFI", "COMI"}
    capped = plan(s, day=date(2026, 11, 7), focus=[f"T{i:03d}" for i in range(60)], unexplained=[])
    assert len({c.company for c in capped if c.company}) <= 20, "half of the 40-company allowance"


def test_plan_respects_cadence_and_what_was_already_used_today(tmp_path: Path) -> None:
    s = store(tmp_path)
    day = date(2026, 11, 7)
    for c in plan(s, day=day, focus=["OLFI"], unexplained=[]):
        s.record(c, {}, known=KNOWN, focus=set(), movers=set(), now=f"{day}T10:00:00+00:00")
    again = plan(s, day=day, focus=["OLFI"], unexplained=[])
    assert again == [], "layer 1 is daily and OLFI weekly: nothing more today"
    tomorrow = plan(s, day=date(2026, 11, 8), focus=["OLFI"], unexplained=[])
    assert "what_moved" in {c.tool for c in tomorrow} and not any(c.company == "OLFI" for c in tomorrow)


def test_a_small_insider_trade_in_an_unfollowed_stock_is_minor_and_rescoring_applies_it(tmp_path: Path) -> None:
    s = store(tmp_path)
    resp = {"days": 7, "rows": [{"ticker": "COMI", "latest": "2026-11-04", "bought": 1, "sold": 0, "netShares": 1435},
                                {"ticker": "OLFI", "latest": "2026-11-04", "bought": 1, "sold": 0, "netShares": 1435}]}
    s.record(PlannedCall("insider_activity", {}, "", 1, "insider_activity"), resp, known=KNOWN, focus={"OLFI"},
             movers=set())
    by = {e["tickers"][0]: e for e in s.events().values()}
    assert by["COMI"]["relevance"] < USEFUL <= by["OLFI"]["relevance"]
    from news.mcp_intel import rescore
    assert rescore(s, focus={"OLFI"}) == 0, "nothing changed, nothing rewritten"
