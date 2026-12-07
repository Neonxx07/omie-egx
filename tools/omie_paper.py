"""The live paper portfolio (``trader.paper``): bring it up to date, report it, verify it.

    .venv/bin/python tools/omie_paper.py            # the report (reads only)
    .venv/bin/python tools/omie_paper.py --update   # what the nightly brief does: catch up, then report
    .venv/bin/python tools/omie_paper.py --verify   # check the ledger's hash chain
    .venv/bin/python tools/omie_paper.py --assess   # today's full assessment, printed (not saved)
    .venv/bin/python tools/omie_paper.py --v2       # v2 (filed earnings): its rules hash, approval, report
    .venv/bin/python tools/omie_paper.py --approve-v2 "the owner's words"   # record the owner's yes (once)

v2 (``trader.value_v2``) runs beside v1 on its own ledger
``egx_data/paper/value_filed_top10_v2.jsonl``, only after the owner's
written approval of its rules' SHA-256 is recorded in
``egx_data/reference/owner_settings.json``; its first formation is the first
run in the calendar month after the approval.

Reads data already on this laptop; makes no request. The ledger is
``egx_data/paper/value_top10_v1.jsonl``: private, append-only, never edited.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_value import quarantine_dates  # noqa: E402

from trader.eye import _index_series, _risk_free, load_owner_settings  # noqa: E402
from trader.costs import BROKER_2026_LAW153  # noqa: E402
from trader.paper import LEDGER_FILE, RULES, Market, PaperLedger, advance, fx_on, market_from_history, report  # noqa: E402

#: Owner, 2026-11-14: every paper ledger trades at the Law 153/2026 stamp duty (0.05% per side) from now on.
COSTS = BROKER_2026_LAW153
COSTS_WORDS = "switch the paper portfolios to the correct stamp duty (owner, 2026-11-14)"
from trader.value import value_screen  # noqa: E402
from trader.value_v2 import LEDGER_FILE_V2, RULES_V2, RULES_V2_SHA256, filed_value_screen  # noqa: E402

ROOT = Path("egx_data")
STOCK_INFO = Path("silver") / "stock_info_history" / "stock_info_history.parquet"
ANNOUNCEMENTS = Path("silver") / "statement_announcements" / "statement_announcements.parquet"


def _rates(root: Path) -> dict[date, float]:
    """Session -> EGP per USD from EGX's CASE30 / CASE30USD (D8)."""
    import polars as pl
    from warehouse.currency import egp_per_usd

    path = root / "silver" / "index_daily" / "index_daily.parquet"
    return egp_per_usd(pl.read_parquet(path)) if path.exists() else {}


def _market(root: Path) -> Market:
    return market_from_history(root / STOCK_INFO, _rates(root))


def latest_line(root: Path, ledger: PaperLedger) -> list[str]:
    """EGX's stock-info lags a session, so the ledger's last mark is a session behind the nightly
    end-of-day closes (``eod_prices``). This values the same holdings at the newest EGX session,
    beside the ledger, never in it. Holdings without a close that session keep the ledger's price."""
    import polars as pl

    lines = ledger.lines()
    marks = [e for e in lines if e["event"] == "mark"]
    path = root / "silver" / "eod_prices" / "eod_prices.parquet"
    if not marks or not path.exists():
        return []
    eod = pl.read_parquet(path, columns=["isin", "session", "close", "traded"]).filter(pl.col("traded"))
    newest = eod["session"].max()
    last = marks[-1]
    if not isinstance(newest, date) or newest <= date.fromisoformat(last["session"]):
        return []
    closes = dict(eod.filter(pl.col("session") == newest).select("isin", "close").iter_rows())
    from warehouse.currency import quote_currencies

    currencies, fx = quote_currencies(root), fx_on(_rates(root), newest)
    after = lines[max(i for i, e in enumerate(lines) if e["event"] == "mark") + 1:]
    recount = {e["isin"]: float(e["shares_after"]) for e in after if e["event"] == "currency_correction"}
    value, priced = float(last["cash"]), 0
    for isin, (n, ledger_price, _) in last["positions"].items():
        if isin in recount:                 # D8 fix written after the last mark: its ledger price was dollars
            n, ledger_price = recount[isin], None
        c = closes.get(isin)
        if c and currencies.get(isin) == "USD":
            c = c * fx if fx else None
        if c:
            priced += 1
        if not c and ledger_price is None:
            return [f"  newest EGX session {newest}: {isin} has no EGP close that session; not valued"]
        value += n * (c or ledger_price)
    return [f"  newest EGX session {newest} (not yet in the ledger, which waits for EGX's stock-info): EGP "
            f"{value:,.0f}, {value / last['value'] - 1:+.2%} on the last mark; {priced} of "
            f"{len(last['positions'])} holdings priced that session"]


def captured_closes(root: Path, source: str) -> dict[date, float]:
    """An index's daily closes from the daily captures of ``source`` (``index-data`` shape)."""
    out: dict[date, float] = {}
    for path in sorted((root / "raw" / "daily").glob(f"*/{source}.json")):
        try:
            live = json.loads(path.read_text(encoding="utf-8"))["data"]["liveIndex"]
            out[date.fromisoformat(str(live["indexDay"])[:10])] = float(live["indexClose"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"


ASSESSMENTS = Path("paper") / "assessments"
#: The month-end assessment is written on the first run on or after this day of the formation month's end.
MONTH_END_DAY = 30


def _disclosures(root: Path) -> list[dict[str, str]]:
    from news.store import NewsStore

    if not (root / "news").exists():
        return []
    return [{"isin": i.isin or "", "published": str(i.published_at), "title": i.title}
            for i in NewsStore(root / "news").items() if i.isin]


def assessment(root: Path = ROOT, *, today: date | None = None) -> tuple[str, list[str]]:
    """Today's assessment as text, and its integrity problems."""
    from trader.data import _market_watch
    from trader.paper_monitor import assess, render

    lg = PaperLedger(root / LEDGER_FILE)
    a = assess(lg, _market(root), egx70=captured_closes(root, "index-data-egx70"),
               market_watch=_market_watch(root), disclosures=_disclosures(root))
    return render(a, written=today or date.today()), a.integrity


def save_assessments(root: Path = ROOT, *, today: date | None = None) -> list[str]:
    """One dated file a day, never overwritten; the month-end assessment once, on or after the 30th."""
    today = today or date.today()
    text, problems = assessment(root, today=today)
    folder = root / ASSESSMENTS
    folder.mkdir(parents=True, exist_ok=True)
    notes = []
    daily = folder / f"{today}.md"
    if not daily.exists():
        daily.write_text(text, encoding="utf-8")
        notes.append(f"  assessment saved: {daily}")
    if today.day >= MONTH_END_DAY or (today.month == 2 and today.day >= 28):
        month_end = folder / f"{today:%Y-%m}_month_end.md"
        if not month_end.exists():
            month_end.write_text(text.replace("# Paper portfolio assessment", "# Month-end assessment", 1),
                                 encoding="utf-8")
            notes.append(f"  MONTH-END assessment saved: {month_end} (interpretation to be added on review)")
    return [f"  PAPER RECORD PROBLEM: {x}" for x in problems] + notes


def update(root: Path = ROOT) -> list[str]:
    """Catch the ledger up to the latest session held; the report lines, plus what happened tonight."""
    lg = PaperLedger(root / LEDGER_FILE)
    days, close, _ = _index_series(root)
    written = advance(
        lg, _market(root),
        egx30=dict(zip(days, (float(x) for x in close))), egx70=captured_closes(root, "index-data-egx70"),
        risk_free=_risk_free(root, load_owner_settings(root)),
        screen=lambda: value_screen(root, quarantined_since=quarantine_dates(root)),
        inputs={"stock_info_history_sha256": _sha256(root / STOCK_INFO),
                "statement_announcements_sha256": _sha256(root / ANNOUNCEMENTS)},
        costs=COSTS, costs_words=COSTS_WORDS)
    news = []
    for e in written:
        if e["event"] == "formation":
            news.append(f"  NEW MONTH: formed {e['id']} from {e['data_date']}; buys at the next session's close: "
                        + ", ".join(x["ticker"] for x in e["selected"]))
        elif e["event"] == "dividend":
            news.append(f"  dividend: {e['ticker']} EGP {e['net']:,.0f} net")
        elif e["event"] == "share_change":
            news.append(f"  share count change in {e['isin']}: x{e['ratio']:.3f}, "
                        + ("applied" if e["applied"] else "NOT applied (no matching price move): check it"))
        elif e["event"] in ("slot_in_cash", "pending_sale"):
            news.append(f"  {e['event'].replace('_', ' ')}: {e.get('ticker', e['isin'])} ({e['reason']})")
    return report(lg) + latest_line(root, lg) + news + save_assessments(root) + usd_line(root, lg) + update_v2(root) + update_10k(root)


SETTINGS = Path("reference") / "owner_settings.json"


def _settings(root: Path) -> dict[str, object]:
    path = root / SETTINGS
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def v2_state(root: Path = ROOT, *, today: date | None = None) -> tuple[bool, str]:
    """(may v2 advance tonight, why) — never before the owner's approval of exactly these rules."""
    today = today or date.today()
    if (root / LEDGER_FILE_V2).exists():
        return True, "running"
    approval = _settings(root).get("paper_v2_approval")
    if not isinstance(approval, dict):
        return False, (f"v2 rules written (SHA-256 {RULES_V2_SHA256[:12]}…), awaiting the owner's approval: "
                       "docs/research/paper_portfolio_v2_rules.md")
    if approval.get("rules_sha256") != RULES_V2_SHA256:
        return False, "the recorded approval is for different v2 rules: not started (approve these rules again)"
    approved = date.fromisoformat(str(approval["approved_on"]))
    if (today.year, today.month) <= (approved.year, approved.month):
        return False, f"approved {approved}; the first formation is the first run of next month"
    return True, "starting"


def approve_v2(words: str, root: Path = ROOT, *, today: date | None = None) -> str:
    """Record the owner's approval of the v2 rules' SHA-256, once; it is never changed afterwards."""
    path = root / SETTINGS
    settings = _settings(root)
    if "paper_v2_approval" in settings:
        return f"already recorded: {settings['paper_v2_approval']}"
    settings["paper_v2_approval"] = {"rules_sha256": RULES_V2_SHA256, "approved_on": str(today or date.today()),
                                     "words": words}
    path.write_text(json.dumps(settings, indent=1), encoding="utf-8")
    return f"recorded: v2 rules {RULES_V2_SHA256} approved on {today or date.today()}"


def usd_line(root: Path, ledger: PaperLedger) -> list[str]:
    """The record in US dollars at EGX's rate on the first and last marks (RULES_V2 reported_also).

    Until 2026-12-07 this read a Yahoo series in the database that stopped on 2026-10-08, so every
    later mark used that day's rate; EGX's own daily rate (D8) is used now, at most 5 days old."""
    marks = [e for e in ledger.lines() if e["event"] == "mark"]
    if len(marks) < 2:
        return []
    rates = _rates(root)
    first = next(m for m in marks if m["rebalance"])
    a, b = (fx_on(rates, date.fromisoformat(m["session"])) for m in (first, marks[-1]))
    if not a or not b:
        return ["  in US dollars: no EGX rate within 5 days of the first or last mark"]
    usd = (marks[-1]["value"] / b) / (first["value"] / a) - 1
    return [f"  in US dollars (EGX rate {a:.2f} → {b:.2f}): portfolio {usd:+.1%}"]


def update_v2(root: Path = ROOT, *, today: date | None = None) -> list[str]:
    go, why = v2_state(root, today=today)
    if not go:
        return [f"  Paper portfolio v2: {why}"]
    lg = PaperLedger(root / LEDGER_FILE_V2)
    days, close, _ = _index_series(root)
    advance(lg, _market(root),
            egx30=dict(zip(days, (float(x) for x in close))), egx70=captured_closes(root, "index-data-egx70"),
            risk_free=_risk_free(root, load_owner_settings(root)),
            screen=lambda: filed_value_screen(root, quarantined_since=quarantine_dates(root)),
            inputs={"stock_info_history_sha256": _sha256(root / STOCK_INFO),
                    "statement_announcements_sha256": _sha256(root / ANNOUNCEMENTS)}, rules=RULES_V2,
            costs=COSTS, costs_words=COSTS_WORDS)
    return report(lg, RULES_V2) + latest_line(root, lg) + usd_line(root, lg)


#: The owner's 10k reality test (2026-11-14): v1's rules at EGP 10,000, its own ledger, so the gap
#: to v1 shows what small size costs (whole shares, the fixed EGP 2 per order). Paper only.
RULES_10K: dict[str, object] = {**RULES, "name": "value top 10, monthly, equal weight — EGP 10,000 test",
                                "initial_capital_egp": 10_000.0, "started": "2026-11-14",
                                "purpose": "owner's 10k reality test: v1 rules at small size"}
LEDGER_FILE_10K = Path("paper") / "value_top10_v1_10k.jsonl"


def update_10k(root: Path = ROOT) -> list[str]:
    """Catch the 10k test up; no approval gate (the owner asked for it on 2026-11-14)."""
    if not (root / STOCK_INFO).exists():
        return ["  Paper test EGP 10,000: no market data held yet"]
    lg = PaperLedger(root / LEDGER_FILE_10K)
    days, close, _ = _index_series(root)
    advance(lg, _market(root),
            egx30=dict(zip(days, (float(x) for x in close))), egx70=captured_closes(root, "index-data-egx70"),
            risk_free=_risk_free(root, load_owner_settings(root)),
            screen=lambda: value_screen(root, quarantined_since=quarantine_dates(root)),
            inputs={"stock_info_history_sha256": _sha256(root / STOCK_INFO),
                    "statement_announcements_sha256": _sha256(root / ANNOUNCEMENTS)}, rules=RULES_10K,
            costs=COSTS, costs_words=COSTS_WORDS)
    return ["  Paper test EGP 10,000:"] + report(lg, RULES_10K) + latest_line(root, lg) + usd_line(root, lg)


def currency_note(ledger_path: Path) -> list[str]:
    """D8 (2026-11-21): name the holdings quoted in US dollars. The ledger (never edited)
    values them at their USD price as if it were pounds, so their EGP value also moves with
    the dollar; this line shows by how much since the first session marked."""
    from warehouse.currency import egp_per_usd, quote_currencies, rate_on

    import polars as pl

    if not ledger_path.exists():
        return []
    lines = [json.loads(x) for x in ledger_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    marks = [x for x in lines if x.get("event") == "mark"]
    if not marks:
        return []
    fixed = next((i for i, x in enumerate(lines) if x.get("event") == "currency_fix"), None)
    if fixed is not None:
        before = [x for x in lines[:fixed] if x.get("event") == "mark"]
        since = before[-1]["session"] if before else "the start"
        return [f"  dollar-quoted holdings are valued in pounds at EGX's daily rate after {since} (D8 fix, "
                "2026-12-07); marks up to then took their dollar price as pounds and are left as written."]
    currencies = quote_currencies(ROOT)
    usd = [isin for isin in marks[-1].get("positions", {}) if currencies.get(isin) == "USD"]
    if not usd:
        return []
    master = ROOT / "silver" / "securities" / "securities.parquet"
    tickers = (dict(pl.read_parquet(master, columns=["isin", "ticker"]).iter_rows()) if master.exists() else {})
    usd = [str(tickers.get(isin) or isin) for isin in usd]
    rates = egp_per_usd(pl.read_parquet(ROOT / "silver" / "index_daily" / "index_daily.parquet"))
    first, last = date.fromisoformat(marks[0]["session"]), date.fromisoformat(marks[-1]["session"])
    r0, r1 = rate_on(rates, first), rate_on(rates, last)
    move = f"{r1 / r0 - 1:+.2%}" if r0 and r1 else "unknown"
    return [f"  quoted in US dollars: {len(usd)} holding(s) ({', '.join(sorted(usd))}); valued at the USD "
            f"price as if pounds - the dollar moved {move} against the pound from {first} to {last}, "
            "which the figures above leave out (D8)."]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--assess", action="store_true")
    parser.add_argument("--v2", action="store_true")
    parser.add_argument("--approve-v2", metavar="WORDS")
    parser.add_argument("--10k", dest="ten_k", action="store_true")
    args = parser.parse_args()
    if args.approve_v2:
        print(approve_v2(args.approve_v2))
        return
    if args.v2:
        go, why = v2_state()
        print(f"v2 rules SHA-256 {RULES_V2_SHA256}: {why}")
        if (ROOT / LEDGER_FILE_V2).exists():
            print("\n".join(report(PaperLedger(ROOT / LEDGER_FILE_V2), RULES_V2)))
        return
    if args.ten_k:
        path = ROOT / LEDGER_FILE_10K
        print("\n".join(report(PaperLedger(path), RULES_10K)) if path.exists() else "10k test not started yet")
        return
    if args.assess:
        print(assessment()[0])
        return
    if args.verify:
        problems = [f"v1: {x}" for x in PaperLedger(ROOT / LEDGER_FILE).verify()]
        if (ROOT / LEDGER_FILE_10K).exists():
            problems += [f"10k: {x}" for x in PaperLedger(ROOT / LEDGER_FILE_10K).verify()]
        print("\n".join(problems) or "paper ledgers intact")
        sys.exit(1 if problems else 0)
    lines = update() if args.update else report(PaperLedger(ROOT / LEDGER_FILE))
    print("\n".join(lines + currency_note(ROOT / LEDGER_FILE)))


if __name__ == "__main__":
    main()
