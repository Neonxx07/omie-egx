"""C6: tonight's cards (roadmap §11a rules 17-25). No network; nothing is traded.

    .venv/bin/python tools/omie_cards.py            # write tonight's cards
    .venv/bin/python tools/omie_cards.py --dry-run  # print them, write nothing

Today's situations -> the types C3 passed (``trader.card.evidence_from``) -> one card per
stock (``pick``, ``make_card``) -> holdings first, then the largest edge, at most 5 ->
``egx_data/journal/cards.jsonl`` (hash-chained, before any outcome) and
``egx_data/cards/<session>.md``. Market rule (owner 2026-11-28): EGX 30 against its
200-session average (``trader.regime``), until C8 step 3 replaces it.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_cards_forward import ROOT, load_inputs, rules_sha256  # noqa: E402
from trader.card import Card, Stock, evidence_from, make_card, no_signal, pick  # noqa: E402
from trader.card_journal import CardJournal  # noqa: E402
from trader.case_count import COST_SESSIONS, round_trip_cost, verdicts  # noqa: E402
from trader.eod_join import join_daily  # noqa: E402
from trader.eye import _index_series  # noqa: E402
from trader.findings import read_findings  # noqa: E402
from trader.regime import regime_state  # noqa: E402
from trader.situations import situations  # noqa: E402
from trader.value_quality import clean_market_cap  # noqa: E402

JOURNAL = ROOT / "journal" / "cards.jsonl"
MAX_CARDS = 5                     # rule 23
ORDER_EGP = 1_000.0               # rule 25's example order: one 10% slot of the 10,000 EGP
TREND = 200


def market_rule(days: list[date], close: Any) -> tuple[str, str]:
    """("stocks" | "tbills", the line the owner reads). No history means no buys."""
    if len(close) <= 250:
        return "tbills", "Market rule: not enough EGX 30 history; stay in T-bills. No buys."
    state = regime_state(days, close)
    if state.in_market[TREND]:
        return "stocks", f"Market rule: EGX 30 {state.close:,.0f} is above its {TREND}-day average " \
                         f"{state.averages[TREND]:,.0f}. Buys allowed."
    return "tbills", f"Market rule: EGX 30 {state.close:,.0f} is below its {TREND}-day average " \
                     f"{state.averages[TREND]:,.0f}. Stay in T-bills. No buys."


#: C9 movement facts: today's registered feature levels, in plain words.
MOVES = {("trend", "above"): "price above its 200-day average", ("trend", "below"): "price below its 200-day average",
         ("stretch", "high"): "more than 15% above its 50-day average",
         ("stretch", "low"): "more than 15% below its 50-day average",
         ("volume", "spike"): "trading at least 3x its usual value"}
FINDING_DAYS = 400                # a fundamentals finding older than this is not today's reason
MOVE_DAYS = 7                     # a big move older than this is not today's reason


def reasons(today: pl.DataFrame, findings: pl.DataFrame, session: date) -> dict[str, list[str]]:
    """C9: each stock's "Also:" lines - today's movement, then its latest fundamentals findings."""
    out: dict[str, list[str]] = {}
    for row in today.iter_rows(named=True):
        moves = [m for k in ("trend", "stretch", "volume") if (m := MOVES.get((k, str(row.get(k)))))]
        if moves:
            out.setdefault(str(row["isin"]), []).append("Movement: " + "; ".join(moves) + ".")
    recent = (findings.filter((pl.col("known_at") <= session)
                              & (pl.col("known_at") > session - timedelta(days=FINDING_DAYS))
                              & ((pl.col("agent") != "movement")
                                 | (pl.col("known_at") > session - timedelta(days=MOVE_DAYS))))
              .sort("known_at").unique(["isin", "check"], keep="last").sort("isin", "known_at"))
    for isin, claim, known in recent.select("isin", "claim", "known_at").iter_rows():
        out.setdefault(str(isin), []).append(f"{str(claim).rstrip('.')} (known {known}).")
    return out


def choose(today: pl.DataFrame, table: pl.DataFrame, verdict: pl.DataFrame, stocks: dict[str, Stock],
           market: str, why: dict[str, list[str]] | None = None) -> tuple[list[Card], list[str]]:
    """Rules 19 and 23: (at most 5 cards, the holdings' one-line no-signal notes)."""
    cards: list[Card] = []
    quiet: list[str] = []
    types = dict(today.select("isin", "types").iter_rows())
    for isin, stock in stocks.items():
        found = [ev for t in (types.get(isin) or []) if (ev := evidence_from(table, verdict, str(t)))]
        ev = pick(stock, found)
        # shortcut: no card is scored live yet (C7), so every card says "0 live calls"; count them once C7 scores.
        card = make_card(stock, ev, market=market, live_calls=0, live_hits=0,
                         reasons=(why or {}).get(isin, ())) if ev else None
        if card and (stock.held or card.expects == "rise"):   # rule 19: others only buy/watch cards
            cards.append(card)
        elif stock.held:
            quiet.append((no_signal(stock.ticker) if isin in types
                          else f"{stock.ticker}: not in the card pool tonight (financial, too thin, or missing data).")
                         + "".join(f"\n  * Also: {r}" for r in (why or {}).get(isin, ())))
    held = {s.ticker for s in stocks.values() if s.held}
    cards.sort(key=lambda c: (c.ticker not in held, -(c.shown - c.usual)))
    return cards[:MAX_CARDS], quiet


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C6 nightly cards. No network.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    journal = CardJournal(JOURNAL)
    if problems := journal.verify():
        print(f"Cards journal is broken, nothing written: {problems[0]}")
        return 2

    inputs = load_inputs()
    joined = join_daily(inputs["mub"], inputs["eod"], inputs["quarantine"])  # type: ignore[arg-type]
    daily = clean_market_cap(joined.daily)
    frame = situations(inputs["fund"], daily, inputs["sectors"], joined.quarantined)  # type: ignore[arg-type]
    session: date = daily["trade_date"].max()  # type: ignore[assignment]
    today = frame.filter(pl.col("trade_date") == session)
    table = pl.read_parquet(sorted((ROOT / "research").glob("cards_count_*.parquet"))[-1])
    verdict = verdicts(table)
    market, market_line = market_rule(*_index_series(ROOT)[:2])

    from trader.holdings import HOLDINGS_FILE, _resolve
    names: dict[str, str] = {}             # held ISIN -> the ticker in holdings.json
    if (ROOT / HOLDINGS_FILE).exists():
        isins = _resolve(ROOT)
        names = {isins[t]: t for p in json.loads((ROOT / HOLDINGS_FILE).read_text())["positions"]
                 if (t := str(p["ticker"])) in isins}
    held = set(names)
    wanted = held | set(today.filter(pl.col("types").list.len() > 0)["isin"].to_list())
    stocks: dict[str, Stock] = {}
    for (isin,), g in daily.filter(pl.col("isin").is_in(list(wanted)) & (pl.col("trade_date") <= session)) \
            .sort("trade_date").group_by("isin"):
        g = g.tail(COST_SESSIONS)
        if g["trade_date"][-1] != session:
            continue                     # did not trade tonight: no card from a stale close
        close = g["close"].fill_null(strategy="forward")
        stocks[str(isin)] = Stock(
            ticker=str(g["ticker"].drop_nulls()[-1]) if g["ticker"].drop_nulls().len() else str(isin),
            close=float(g["close"][-1]), day=session, held=isin in held,
            round_trip=round_trip_cost(g["high"].fill_null(close).to_list(), g["low"].fill_null(close).to_list()),
            median_value_traded=statistics.median(g["turnover"].fill_null(0).to_list()), order_egp=ORDER_EGP)

    why = reasons(today, read_findings(ROOT, as_of=session), session)
    cards, quiet = choose(today, table, verdict, stocks, market, why)
    gone = [names[i] for i in held if i not in stocks]
    passed = verdict.filter(pl.col("status") == "passes")["type"].to_list()

    done = {(str(x.get("session")), str(x.get("ticker")), str(x.get("type"))) for x in journal.lines()}
    rules = rules_sha256()
    events: list[dict[str, object]] = [{"event": "card", "session": c.day, "ticker": c.ticker, "type": c.type_id, "expects": c.expects,
               "shown": c.shown, "usual": c.usual, "target": c.target, "low": c.low, "high": c.high,
               "sell_target": c.sell_target, "action": c.action, "market": market, "rules_sha256": rules}
              for c in cards if (c.day.isoformat(), c.ticker, c.type_id) not in done]

    text = [f"# Cards for {session}", "", market_line,
            f"Types that passed their check (C3): {', '.join(passed) or 'none'}.", ""]
    for c in cards:
        text += list(c.lines) + [""]
    text += [f"* {q}" for q in quiet]
    text += [f"* {i}: no price for {session}, no card." for i in gone]
    text += ["", "No change in your other stocks."]
    if not args.dry_run:
        journal.append(events)
        out = ROOT / "cards" / f"{session}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(text) + "\n", encoding="utf-8")
    print("\n".join(text))
    print(f"Cards: {len(cards)} shown, {0 if args.dry_run else len(events)} journalled, market {market}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
