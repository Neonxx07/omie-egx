"""The monthly scoreboard (``trader.scoreboard``, ROADMAP_2027 §5): is OMIE beating T-bills after costs?

    .venv/bin/python tools/omie_scoreboard.py              # print this month's board (reads only)
    .venv/bin/python tools/omie_scoreboard.py --month 2026-11

The nightly brief calls ``save_scoreboard``: ``egx_data/scoreboard/latest.md``
refreshed every run, and each month's final page ``YYYY-MM.md`` written once,
on the first run of the next month, never overwritten.

Reads data already on this laptop; makes no request; writes nothing to any
ledger. Spend is what the owner records in ``egx_data/reference/spend.json``
(a list of {"month": "2026-11", "item": "EODHD trial", "amount": 19.99,
"currency": "USD"}); nothing is guessed.
"""

from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from trader.paper import LEDGER_FILE, RULES, PaperLedger  # noqa: E402
from trader.scoreboard import Scoreboard, portfolio_score, render  # noqa: E402
from trader.value_v2 import LEDGER_FILE_V2, RULES_V2  # noqa: E402

ROOT = Path("egx_data")
FOLDER = Path("scoreboard")


def _usd_rate(root: Path):  # type: ignore[no-untyped-def]
    store = root.parent / "omie_egx.duckdb"

    def rate(day: str) -> float | None:
        if not store.exists():
            return None
        import duckdb

        with duckdb.connect(str(store), read_only=True) as con:
            row = con.execute("select value from macro_observations where series_id = 'EGP_PER_USD' and "
                              "effective_date <= ? order by effective_date desc limit 1", [day]).fetchone()
        return float(row[0]) if row else None
    return rate


def _month_end(month: str) -> date:
    y, m = (int(x) for x in month.split("-"))
    return date(y, m, calendar.monthrange(y, m)[1])


def build(root: Path = ROOT, *, month: str | None = None, today: date | None = None) -> Scoreboard:
    from omie_paper import v2_state

    today = today or date.today()
    month = month or today.strftime("%Y-%m")
    until = min(_month_end(month), today)
    rate = _usd_rate(root)
    board = Scoreboard(month, today, [])
    for name, path, rules in (("v1 value (EGX P/E)", LEDGER_FILE, RULES), ("v2 value (filed earnings)",
                                                                          LEDGER_FILE_V2, RULES_V2)):
        lg = PaperLedger(root / path)
        if not lg.path.exists():
            board.portfolios.append(portfolio_score(name, [], until=until, usd_rate=rate,
                                                    status=v2_state(root, today=today)[1] if rules is RULES_V2
                                                    else "not started"))
            continue
        problems = lg.verify()
        board.portfolios.append(portfolio_score(name, lg.lines(), until=until, usd_rate=rate, problems=problems))
        board.risks += [f"{name} ledger: {p}" for p in problems]

    _v1_under_v2(root, board)
    _journal(root, board)
    _coverage(root, board, month)
    _data(root, board)
    _intel(root, board)
    _spend(root, board, month)
    return board


def _v1_under_v2(root: Path, board: Scoreboard) -> None:
    """v1's current selection read with v2's filed earnings: what v1 holds that v2 would not."""
    lg = PaperLedger(root / LEDGER_FILE)
    forms = [e for e in lg.lines() if e["event"] == "formation"]
    if not forms:
        return
    try:
        from omie_value import quarantine_dates

        from trader.value_v2 import filed_value_screen

        v2 = {r.isin: r for r in filed_value_screen(root, quarantined_since=quarantine_dates(root))}
    except Exception as exc:
        board.risks.append(f"v1 not checked against filed earnings: {type(exc).__name__}")
        return
    for x in forms[-1]["selected"]:
        r = v2.get(x["isin"])
        if r is None:
            board.risks.append(f"v1 holds {x['ticker']}: no fresh, profitable, liquid filed record (not ranked by v2)")
        elif r.flags:
            board.risks.append(f"v1 holds {x['ticker']}: filed P/E {r.pe:.1f}; {r.flags[0]}")


def _journal(root: Path, board: Scoreboard) -> None:
    from trader.journal import JOURNAL_FILE, Journal

    j = Journal(root / JOURNAL_FILE)
    if not j.path.exists():
        return
    board.risks += [f"prediction journal: {p}" for p in j.verify()]
    board.families = [(f, r.scored, r.open, r.verdict, r.skill) for f, r in sorted(j.families().items())]


def _coverage(root: Path, board: Scoreboard, month: str) -> None:
    try:
        from omie_intel import MIN_VALUE, Data

        from trader.intel import movers

        d = Data(root)
        news_from = min((x["published"][:10] for x in d.news), default="9999")
        for day in d.sessions():
            if day.strftime("%Y-%m") != month or str(day) < news_from:
                continue
            value = {i: s[day][0] * s[day][1] for i, s in d.panel.items() if day in s}
            for isin, _ in [(i, r) for i, r in movers(d.panel, day, n=40) if value.get(i, 0) >= MIN_VALUE][:10]:
                tier = d.explain(isin, day).strongest
                board.coverage[tier] = board.coverage.get(tier, 0) + 1
    except Exception as exc:  # the board must never fail on one section
        board.risks.append(f"coverage not measured: {type(exc).__name__}: {str(exc)[:80]}")


def _data(root: Path, board: Scoreboard) -> None:
    import polars as pl

    from trader.filed_earnings import STALE_DAYS, filed_earnings

    try:
        from trader.data import load_market

        market = load_market(root)
        held = sum(len(s.dates) >= 250 for s in market)
        board.data.append(("stocks with ≥ 250 sessions of adjusted prices", f"{held} (≥ 200 needed for Batch 2)"))
        if held < 200:
            board.risks.append(f"Batch 2 cannot run: price history for {held} stocks, 200 needed. EODHD's free plan "
                               "serves one year and its trial failed on 2026-11-08 (egx_data/research/"
                               "eodhd_trial_2026-11-08.md); full history needs the owner's decision on a paid month "
                               "(ROADMAP_2027 §9)")
    except Exception as exc:
        board.data.append(("adjusted prices", f"not read: {type(exc).__name__}"))
    fe = filed_earnings(root)
    fresh = sum(1 for e in fe.values() if e.ttm_egp is not None and e.ytd_end is not None
                and (date.today() - e.ytd_end).days <= STALE_DAYS)
    board.data.append(("companies with fresh filed twelve-month profit", f"{fresh} of {len(fe)} filers"))
    info = root / "silver" / "stock_info_history" / "stock_info_history.parquet"
    if info.exists():
        n = pl.read_parquet(info).group_by("trade_date").len().filter(pl.col("len") >= 50).height
        board.data.append(("full market sessions of EGX stock-info held", str(n)))
    from trader.eye import tbill_auctions

    auctions = tbill_auctions(root)
    if auctions:
        last = max(auctions)
        board.data.append(("T-bill benchmark", f"3-month auction yield {auctions[last]:.2%} on {last} "
                                               "(egx_data/reference/tbill_91d.csv)"))
        if (date.today() - last).days > 14:
            board.risks.append(f"the T-bill benchmark is stale: the last 3-month auction held is {last}; add the "
                               "latest CBE results to egx_data/reference/tbill_91d.csv")
    else:
        board.risks.append("no T-bill auction series: the benchmark falls back to the deposit rate, understating it")
    if not (root.parent / "omie_egx.duckdb").exists():
        board.risks.append("no macro store: USD returns cannot be computed")


def _intel(root: Path, board: Scoreboard) -> None:
    from news.mcp_intel import IntelStore

    if (root / "intel").exists():
        board.intel = IntelStore(root).yields()


def _spend(root: Path, board: Scoreboard, month: str) -> None:
    path = root / "reference" / "spend.json"
    if not path.exists():
        return
    rows = json.loads(path.read_text(encoding="utf-8"))
    for r in rows:
        if str(r.get("month")) == month:
            board.spend.append((str(r["item"]), f"{float(r['amount']):,.2f} {r.get('currency', '')}".strip()))
    year = [r for r in rows if str(r.get("month", "")).startswith(month[:4])]
    by_ccy: dict[str, float] = {}
    for r in year:
        by_ccy[str(r.get("currency", ""))] = by_ccy.get(str(r.get("currency", "")), 0.0) + float(r["amount"])
    if by_ccy:
        board.spend.append((f"year to date {month[:4]}", ", ".join(f"{v:,.2f} {k}" for k, v in by_ccy.items())))


def save_scoreboard(root: Path = ROOT, *, today: date | None = None) -> list[str]:
    today = today or date.today()
    folder = root / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "latest.md").write_text(render(build(root, today=today)), encoding="utf-8")
    notes = []
    prev = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1).strftime("%Y-%m")
    final = folder / f"{prev}.md"
    if not final.exists() and any((root / p).exists() for p in (LEDGER_FILE, LEDGER_FILE_V2)):
        final.write_text(render(build(root, month=prev, today=today)), encoding="utf-8")
        notes.append(f"  MONTHLY SCOREBOARD saved: {final}")
    return notes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month")
    args = parser.parse_args()
    print(render(build(month=args.month)))


if __name__ == "__main__":
    main()
