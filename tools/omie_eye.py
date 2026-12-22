"""The OMIE Eye — the owner's daily brief, on this laptop only.

    .venv/bin/python tools/omie_eye.py              # brief from data already held
    .venv/bin/python tools/omie_eye.py --news       # also fetch today's EGX disclosures (1 request)
    .venv/bin/python tools/omie_eye.py --news --notify   # what the daily schedule runs (ADR 0049)

Imports the scheduled job's captures first (a local file copy), fills EGX price
history for stocks that have none (ADR 0046, within the daily budget), then writes
``egx_data/eye/brief_<date>.md`` (private) and prints it. ``--news`` makes one
request to EGX's disclosure feed under ADR 0046, inside the shared collection
lock and daily request budget, and stops on any refusal.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from trader.eye import build_brief, render

ROOT = Path("egx_data")


def _news() -> tuple[list[dict[str, str]], str]:

    from news.catcher import Catcher
    from news.http import http_fetch
    from news.reader import Gazetteer, Issuer, read_item
    from news.sources import SOURCES
    from news.store import NewsStore
    from warehouse.egx_http import DAILY_REQUEST_BUDGET, CollectionLock, RequestLedger

    lock, ledger = CollectionLock(), RequestLedger()
    if ledger.today() + 1 > min(DAILY_REQUEST_BUDGET, EGX_TOLERATED):  # 22: EGX's firewall, not our 40
        return [], "daily EGX request budget reached; disclosures not fetched"
    if not lock.acquire(wait_seconds=0):
        return [], "another EGX job holds the collection lock; disclosures not fetched"
    try:
        source = next(s for s in SOURCES if s.name == "egx_disclosures")
        store = NewsStore(ROOT / "news")
        today = datetime.now(timezone.utc).date()

        def fetch(request):  # type: ignore[no-untyped-def]
            ledger.add(1)
            return http_fetch(request)
        catcher = Catcher([source], fetch, store, lambda: datetime.now(timezone.utc), lambda s: None,
                          ROOT / "news" / "health.json", retries=0, egx_pages=1,
                          egx_date_from=(today - timedelta(days=2)).isoformat(), egx_date_to=today.isoformat())
        run = catcher.run()[0]
    finally:
        lock.release()
    rows = json.loads(sorted((ROOT / "raw" / "daily").glob("*/stock-info.json"))[-1].read_text())["data"]
    gaz = Gazetteer([Issuer(r["isin"], (r.get("reuters") or r["isin"]).removesuffix(".CA"), r.get("name") or "",
                            r.get("namE_A") or "", r.get("sector")) for r in rows])
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    out = []
    for item in store.items():
        if item.published_at and item.published_at >= cutoff:
            types = [c.value for c in read_item(item, gaz) if c.field == "event_type" and c.value]
            out.append({"when": item.published_at.strftime("%Y-%m-%d %H:%M"),
                        "type": str(types[0]) if types else "other", "title": item.title[:110]})
    out.sort(key=lambda d: d["when"], reverse=True)
    return out[:25], f"disclosures: {run.status}, {run.new} new"


def _held_isins() -> set[str]:
    from trader.holdings import HOLDINGS_FILE, _resolve

    if not (ROOT / HOLDINGS_FILE).exists():
        return set()
    isins = _resolve(ROOT)
    return {isins[str(p["ticker"])] for p in json.loads((ROOT / HOLDINGS_FILE).read_text())["positions"]
            if str(p["ticker"]) in isins}


#: Capital actions in EGX's disclosures that move a share's price mechanically.
ACTION_TYPES = ("rights_issue", "stock_split", "bonus_shares")
#: How far back a disclosure is looked for, and how long before a jump it may have come.
ACTION_LOOKBACK_DAYS = 120


_BONUS = re.compile(r"Dividend:\s*([\d.]+)\s*Shares?\s+for\s+each\s+Underlying\s+Share", re.I)
_EX_DATE = re.compile(r"Ex-Dividend Date:\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.I)


def _record_bonus_bulletins(items, ledger: Path, ticker: dict[str, str]) -> list[str]:  # type: ignore[no-untyped-def]
    """EGX's "Corporate Actions" bulletins state a bonus issue as "Dividend: N Share for each
    Underlying Share" with its ex-date. Each one not yet in the ledger is appended to it, with
    the bulletin as its source: factor 1 + N. Nothing else is parsed or guessed."""
    from datetime import date as _date

    from warehouse.corporate_actions import load_documented_actions

    have = {(a.isin, a.ex_date) for a in load_documented_actions(ledger)} if ledger.exists() else set()
    lines: list[str] = []
    for item in items:
        if (item.section or "").strip().lower() != "corporate actions" or not item.isin:
            continue
        text = re.sub(r"<[^>]+>", " ", item.summary or "")
        ratio, ex = _BONUS.search(text), _EX_DATE.search(text)
        if not ratio or not ex:
            continue
        d, m, y = (int(x) for x in ex.groups())
        ex_date, per = _date(y, m, d), float(ratio.group(1))
        if per <= 0 or any(i == item.isin and abs((e - ex_date).days) <= 5 for i, e in have):
            continue
        source = (f"EGX Corporate Actions bulletin NewsID {item.source_item_id} ({item.published_at:%Y-%m-%d}): "
                  f"{per:g} share per share, ex-date {ex_date}; recorded by the Eye")
        if not ledger.exists():
            ledger.parent.mkdir(parents=True, exist_ok=True)
            ledger.write_text("isin,kind,ex_date,factor,new_per_old,subscription_price,source_ref\n")
        with ledger.open("a", encoding="utf-8") as f:
            f.write(f'{item.isin},split_or_bonus,{ex_date.isoformat()},{1 + per:g},,,"{source}"\n')
        have.add((item.isin, ex_date))
        lines.append(f"{ticker.get(item.isin, item.isin)} bonus {per:g} per share, ex-date {ex_date} "
                     f"(applied from that session)")
    return lines


def _action_watch() -> list[str]:
    """EGX's own disclosures of rights issues, splits and bonus shares not yet recorded
    (``reference/documented_corporate_actions.csv``), and every unexplained jump in a held
    stock, matched to such a disclosure where one exists. Recording an action needs its
    ratio and ex-date, read from the filing; until then the jump keeps that history out."""
    import polars as pl

    from news.reader import Gazetteer, Issuer, read_item
    from news.store import NewsStore
    from warehouse.corporate_actions import documented_actions_path, load_documented_actions
    from warehouse.layout import Warehouse

    captures = sorted((ROOT / "raw" / "daily").glob("*/stock-info.json"))
    if not captures or not (ROOT / "news" / "items.jsonl").exists():
        return []
    rows = json.loads(captures[-1].read_text())["data"]
    gaz = Gazetteer([Issuer(r["isin"], (r.get("reuters") or r["isin"]).removesuffix(".CA"), r.get("name") or "",
                            r.get("namE_A") or "", r.get("sector")) for r in rows])
    ticker = {i.isin: i.ticker for i in gaz.issuers}
    since = datetime.now(timezone.utc) - timedelta(days=ACTION_LOOKBACK_DAYS)
    disclosed: dict[str, list[tuple[datetime, str, str, str]]] = {}
    for item in NewsStore(ROOT / "news").items():
        if not item.isin or not item.published_at or item.published_at < since:
            continue
        kinds = {str(k) for c in read_item(item, gaz) if c.field == "event_type"
                 for k in ((c.value,) if c.value else (c.candidates or ()))}
        for kind in kinds & set(ACTION_TYPES):
            disclosed.setdefault(item.isin, []).append((item.published_at, kind, item.title, item.url))

    w = Warehouse(root=ROOT)
    out: list[str] = []
    added = _record_bonus_bulletins(NewsStore(ROOT / "news").items(), documented_actions_path(w), ticker)
    out += [f"recorded from EGX's corporate-action bulletin: {x}" for x in added]
    recorded = {(a.isin, a.ex_date) for a in load_documented_actions(documented_actions_path(w))} \
        if documented_actions_path(w).exists() else set()
    for isin, found in sorted(disclosed.items()):
        when, kind, title, url = max(found)
        if not any(i == isin and ex >= when.date() - timedelta(days=30) for i, ex in recorded):
            out.append(f"corporate action disclosed, not yet recorded: {ticker.get(isin, isin)} "
                       f"{kind.replace('_', ' ')} ({when.date()}): {title[:90]} {url}")

    q_path = ROOT / "gold" / "corporate_action_quarantine" / "quarantine.parquet"
    held = _held_isins()
    if q_path.exists() and held:
        jumps = pl.read_parquet(q_path).filter(
            (pl.col("kind") == "unexplained_discontinuity") & pl.col("isin").is_in(list(held)))
        for r in jumps.sort("session").iter_rows(named=True):
            near = [f for f in disclosed.get(r["isin"], [])
                    if timedelta(0) <= r["session"] - f[0].date() <= timedelta(days=ACTION_LOOKBACK_DAYS)]
            move = f"{math.exp(r['log_return']) - 1:+.0%}" if r["log_return"] is not None else ""
            out.append(f"unexplained jump in {ticker.get(r['isin'], r['isin'])} on {r['session']} {move}"
                       + (f", likely: {near[-1][2][:80]} {near[-1][3]}" if near else
                          "; no EGX disclosure on file for it (older than the feed)"))
    return out


#: The day's combined EGX requests (all OMIE jobs) the Eye's backfill stops at. EGX's
#: appliance returned "Request Rejected" at about 25 a day (2026-10-09) and at the 27th
#: (2026-10-29), below ``DAILY_REQUEST_BUDGET``; the daily capture uses about 11.
EGX_TOLERATED = 22


#: Requests a night for EGX's results archive (2010 onward, ~100 in all); it runs before the price
#: backfill, which takes what is left of EGX_TOLERATED.
RESULTS_PER_NIGHT = 8


def _results_history() -> str:
    """EGX's archive of results announcements, newest quarters first (warehouse.results_history)."""
    from warehouse.egx_http import CollectionLock, HttpFetcher, RequestLedger
    from warehouse.layout import Warehouse
    from warehouse.results_history import backfill_disclosures, backfill_results, quarters

    w = Warehouse(root=ROOT)
    lock, ledger = CollectionLock(), RequestLedger()
    if ledger.today() + 1 > EGX_TOLERATED:
        return "EGX results archive: today's EGX budget is spent"
    if not lock.acquire(wait_seconds=0):
        return "EGX results archive: another EGX job holds the collection lock; tried again tomorrow"
    try:
        with HttpFetcher(min_interval=5.0, ledger=ledger) as fetcher:
            from warehouse.results_history import archive_dir
            total = len(quarters(date.today()))
            # Owner, 2026-11-14 (whale agent): the disclosure sections no longer wait for the results archive.
            # Until it is complete the nightly share is split in half; never more EGX requests in total.
            results_share = RESULTS_PER_NIGHT if len(list(archive_dir(w).glob("*.done"))) >= total \
                else RESULTS_PER_NIGHT // 2
            run = backfill_results(w, fetcher.fetch, max_requests=results_share,
                                   room=lambda: ledger.today() + 1 <= EGX_TOLERATED)
            done = len(list(archive_dir(w).glob("*.done")))
            # 2026-12-16: the insider-trade PDFs (whale agent) take the disclosure share first, newest first;
            # the disclosure archive gets whatever they leave, and all of it once none are left.
            from omie_insiders import fetch_pdfs, pdf_fetcher

            pdf_read, pdf_left, pdf_stop = fetch_pdfs(ROOT, pdf_fetcher(ledger),
                                                      max_requests=RESULTS_PER_NIGHT - run.requests,
                                                      room=lambda: ledger.today() + 1 <= EGX_TOLERATED)
            disclosures = None
            if run.requests + pdf_read < RESULTS_PER_NIGHT:
                disclosures = backfill_disclosures(w, fetcher.fetch,
                                                   max_requests=RESULTS_PER_NIGHT - run.requests - pdf_read,
                                                   room=lambda: ledger.today() + 1 <= EGX_TOLERATED)
    finally:
        lock.release()
    if pdf_read or pdf_stop:
        return (f"EGX insider-trade bulletins: {pdf_read} read tonight, {pdf_left} left"
                + (f"; {pdf_stop}" if pdf_stop else ""))
    if disclosures is not None:
        from warehouse.results_history import DISCLOSURE_SECTION_IDS, disclosure_dir
        held = sum(len(list(disclosure_dir(w, s).glob("*.done"))) for s in DISCLOSURE_SECTION_IDS)
        line = (f"EGX disclosure archive: {held} of {total * len(DISCLOSURE_SECTION_IDS)} section-quarters held "
                f"({disclosures.pages_saved} pages tonight)")
        return line + (f"; {disclosures.stopped_reason}" if disclosures.stopped_reason else "")
    if done >= total and not run.requests:
        return ""
    line = f"EGX results archive: {done} of {total} quarters held ({run.pages_saved} pages tonight)"
    return line + (f"; {run.stopped_reason}" if run.stopped_reason and done < total else "")


def _egx_history() -> str:
    """EGX's own price history for every equity that has none yet (ADR 0046), held stocks
    first, within what the day's EGX budget has left. The collector steps the window down
    for young stocks; a stop at any refusal is the collector's, not the brief's."""
    import polars as pl

    from warehouse.corporate_actions import build_adjusted_prices
    from warehouse.egx_http import DAILY_REQUEST_BUDGET, CollectionLock, HttpFetcher, RequestLedger
    from warehouse.layout import Warehouse
    from warehouse.price_history import backfill

    w = Warehouse(root=ROOT)
    if not w.silver_securities().exists():
        return ""
    equities = pl.read_parquet(w.silver_securities()).filter(pl.col("security_type") == "equity")
    todo = [(r["isin"], r["currency"]) for r in equities.sort("isin").iter_rows(named=True)
            if not w.bronze_egx_prices(r["isin"]).exists()]
    if not todo:
        return ""
    held = _held_isins()
    todo.sort(key=lambda t: t[0] not in held)
    lock, ledger = CollectionLock(), RequestLedger()
    budget = min(DAILY_REQUEST_BUDGET, EGX_TOLERATED)
    if ledger.today() + 2 > budget:
        return f"EGX history: {len(todo)} stocks still without it; today's EGX budget is spent"
    if not lock.acquire(wait_seconds=0):
        return "EGX history: another EGX job holds the collection lock; tried again tomorrow"
    try:
        with HttpFetcher(min_interval=5.0, ledger=ledger) as fetcher:
            run = backfill(w, fetcher.fetch, todo, skip_held=True, ledger=ledger, budget=budget)
    finally:
        lock.release()
    got = [o for o in run.outcomes if o.status == "ok"]
    if got:
        build_adjusted_prices(w)
    left = len(todo) - len(got)
    line = f"EGX history added for {len(got)} stocks; {left} still without it"
    return line + (f" ({run.stopped_reason})" if run.stopped_reason else "")


#: EODHD split calendars fetched a night (free tier: 20 calls a day, shared with ``_history``).
EODHD_CALENDARS_PER_NIGHT = 10


def _eodhd_actions() -> str:
    """A split calendar from the owner's EODHD subscription for each security with EGX history
    that Yahoo's calendar does not cover; each event is applied only where EGX's prices show it."""
    import polars as pl

    from core.credentials import CredentialNotFound
    from egxdata.adapters.eodhd import EodhdAdapter
    from warehouse.corporate_actions import build_adjusted_prices, collect_eodhd_actions, eodhd_actions_path
    from warehouse.layout import Warehouse

    w = Warehouse(root=ROOT)
    adjusted = ROOT / "gold" / "adjusted_prices" / "adjusted_prices.parquet"
    if not adjusted.exists():
        return ""
    unchecked = set(pl.read_parquet(adjusted).filter(~pl.col("actions_checked"))["isin"].unique().to_list())
    if eodhd_actions_path(w).exists():
        unchecked -= set(pl.read_parquet(eodhd_actions_path(w))["isin"].unique().to_list())
    tickers = dict(pl.read_parquet(w.silver_securities()).select(["isin", "ticker"]).iter_rows())
    todo = [(i, tickers[i]) for i in sorted(unchecked) if tickers.get(i)][:EODHD_CALENDARS_PER_NIGHT]
    if not todo:
        return ""
    try:
        adapter = EodhdAdapter(allow_prompt=False)
    except CredentialNotFound:
        return f"split calendars still missing for {len(unchecked)} stocks: no EODHD key available to this run"
    out = collect_eodhd_actions(w, todo, load=adapter.fetch_splits)
    if out["fetched"]:
        build_adjusted_prices(w)
    line = (f"EODHD split calendars added for {len(out['fetched'])} stocks "
            f"({out['consistent']} events confirmed by EGX prices, {out['inconsistent']} not, so not applied)")
    line += f"; not held by EODHD (recorded, still unchecked): {len(out['not_covered'])}" if out["not_covered"] else ""
    return line + (f"; failed: {len(out['failed'])}" if out["failed"] else "")


def _history() -> str:
    """Held stocks without history get it from the owner's EODHD subscription first (tools/omie_history.py)."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from omie_history import fill
        return fill(ROOT, allow_prompt=False)
    except Exception as exc:  # noqa: BLE001 -- the brief must still be written; the failure is reported in it
        return f"history fetch failed: {type(exc).__name__}"


def _cross_check() -> list[str]:
    """Days the two price sources disagree on, so neither is trusted blindly."""
    from trader.data import source_disagreements

    try:
        return [f"price sources disagree: {x}" for x in source_disagreements(ROOT)]
    except Exception as exc:  # noqa: BLE001
        return [f"price cross-check failed: {type(exc).__name__}"]


def _fundamentals_feed() -> str:
    """Rebuild EGX's own dated fundamentals and name the results filed since the last capture.

    Net profit is shown as EGX's announcement states it (sign from its label,
    unit unstated): a pointer to the filing, never a figure to compute with.
    """
    import polars as pl

    from warehouse.fundamentals_feed import build_statement_announcements, build_stock_info_history
    from warehouse.layout import Warehouse

    w = Warehouse(root=ROOT)
    info = build_stock_info_history(w)
    ann = build_statement_announcements(w)
    note = (f"EGX fundamentals: {info['trade_dates']} trade dates of stock-info history "
            f"({info['securities']} securities); {ann['announcements']} statement announcements held")
    if not ann["announcements"]:
        return note
    frame = pl.read_parquet(ann["path"])
    daily = frame.filter(pl.col("source") == "daily") if "source" in frame.columns else frame
    if daily.is_empty():
        return note
    latest = daily["first_captured"].max()
    fresh = daily.filter(pl.col("first_captured") == latest)
    shown = []
    for r in fresh.head(8).iter_rows(named=True):
        who = r["reuters"] or r["isin"] or "?"
        figure = "" if r["net_profit"] is None else f" net {'profit' if r['net_profit'] >= 0 else 'loss'} {abs(r['net_profit']):,.0f}"
        period = f" to {r['period_end']}" if r["period_end"] else ""
        shown.append(f"{who}{period}{figure}")
    return note + f"; new on {str(latest)}: " + "; ".join(shown) + ("" if fresh.height <= 8 else f" (+{fresh.height - 8} more)")


def _undervalued(held: set[str]) -> list[str]:
    """The undervaluation screen for the brief: the ten cheapest, and where each holding ranks."""
    from omie_value import quarantine_dates

    from trader.value import value_screen

    rows = value_screen(ROOT, quarantined_since=quarantine_dates(ROOT))
    if not rows:
        return ["Undervaluation screen: no EGX stock-info history yet"]
    out = [f"UNDERVALUED by earnings yield (1 / P/E, EGX stock-info): {len(rows)} liquid, profitable stocks screened"]
    for k, r in enumerate(rows[:10], 1):
        sector = "" if r.sector_median_pe is None else f" vs sector {r.sector_median_pe:.1f}"
        flag = f" ⚑ {r.flags[0]}" if r.flags else ""
        out.append(f"  {k}. {r.ticker} P/E {r.pe:.1f}{sector}{flag}")
    for k, r in enumerate(rows, 1):
        if r.ticker in held:
            out.append(f"  your {r.ticker}: rank {k} of {len(rows)} (P/E {r.pe:.1f}"
                       + ("" if r.sector_median_pe is None else f", sector median {r.sector_median_pe:.1f}") + ")")
    return out


#: seconds per nightly step, written beside the brief (egx_data/eye/timings_<run date>.json): measured, not guessed
_LAPS: list[tuple[str, float]] = []
_LAST = [0.0]


RECORDS = ("paper", "journal", "reference", "scoreboard")  # written once, cannot be rebuilt from sources


def snapshot(root: Path, day: object) -> str:
    """Compress the irreplaceable records to ``root/backups/records_<day>.tar.gz`` and read it back to
    prove it opens. Nothing is ever removed. Same disk: guards against a bad write, not disk loss."""
    import tarfile

    dest = root / "backups"
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"records_{day}.tar.gz"
    tmp = out.with_suffix(".part")
    with tarfile.open(tmp, "w:gz") as tar:
        for name in RECORDS:
            if (root / name).exists():
                tar.add(root / name, arcname=name)
    with tarfile.open(tmp, "r:gz") as tar:
        files = sum(1 for m in tar.getmembers() if m.isfile())
    tmp.replace(out)
    return f"records snapshot: {files} files, {out.stat().st_size // 1024} KB ({out.name})"


def _lap(name: str) -> None:
    import time

    now = time.monotonic()
    _LAPS.append((name, round(now - _LAST[0], 1)))
    _LAST[0] = now


def _guarded(step, name: str) -> str:  # type: ignore[no-untyped-def]
    """The brief is written whatever a collection step does; its failure is a note in it."""
    try:
        return str(step())
    except Exception as exc:  # noqa: BLE001
        return f"{name} failed: {type(exc).__name__}: {str(exc)[:80]}"


def _notify(brief, path: Path) -> None:  # type: ignore[no-untyped-def]
    """A macOS notification with the lines that need the owner; the brief itself is the record."""
    import subprocess

    keep = ("PREDICTION JOURNAL BROKEN", "Your switch", "Pre-checked", "Stock signals")
    text = " ".join(x.split(" — ")[0] if x.startswith("Your switch") else x
                    for x in brief.bottom_line if x.startswith(keep))[:230]
    script = (f"display notification {json.dumps(text)} with title {json.dumps(f'OMIE Eye {brief.as_of}')} "
              f"subtitle {json.dumps(str(path))}")
    subprocess.run(["osascript", "-e", script], check=False, timeout=20)


def _universe() -> str:
    """Rebuild the securities tables (sectors, index memberships incl. EGX's Shariah index) from the
    market-watch snapshots already held: no request, about a second; it had last been run by hand."""
    from warehouse.layout import Warehouse
    from warehouse.universe import build_universe

    r = build_universe(Warehouse(root=ROOT))
    return "" if r.observations else "securities tables: no market-watch snapshot held"


def _macro_agent() -> str:
    """The Macro agent: monthly macro facts as findings, dated by publication (no request)."""
    from omie_agent_macro import run

    return run(ROOT)


def _fundamentals_agent() -> str:
    """The Fundamentals agent: fixed checks over the annual statements held, kept as findings (no request)."""
    from omie_agent_fundamentals import run

    return run(ROOT)


def _movement() -> str:
    """The Movement agent: the last sessions' biggest moves explained and kept as findings (no request)."""
    from omie_agent_movement import run

    return run(ROOT)


def _eod() -> str:
    """D1 (ADR 0057): load the day's market-watch into the whole-market price table."""
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from omie_eod import EXIT, journal_hold
    from omie_eod import load as eod_load

    global _EOD_HOLD
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        record = eod_load(["--trigger", "scheduled"])
    _EOD_HOLD = journal_hold(record)
    result = next((x for x in out.getvalue().splitlines() if x.startswith("RESULT:")), "RESULT: ?")
    return (f"End-of-day prices: {result[len('RESULT: '):]}"
            + ("" if EXIT[record["state"]] == 0 else " (see manifests/eod_runs.jsonl)"))


#: Set by ``_eod``: why tonight's forward journal must wait (a failed or cut-short load).
_EOD_HOLD: str | None = None


def _index() -> str:
    """D6: EGX30 (EGP, USD, total return) from EGX's own index history, one page each."""
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from omie_index_refresh import main as index_main

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = index_main()
    lines = out.getvalue().splitlines()
    held = next((x for x in lines if x.startswith("EGX30 history held:")), "")
    return f"EGX30 index history: {'OK' if code == 0 else 'CHECK (see tools/omie_index_refresh.py)'}; {held[len('EGX30 history held: '):]}"


def _listing_archive() -> str:
    """EGX notice archive (sections 3, 4, 7, 11-13): up to 6 requests, 20 on Friday and Saturday; before the price backfill."""
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from omie_d4_listing_archive import main as listing_main

    from datetime import date

    out = io.StringIO()
    with contextlib.redirect_stdout(out):  # Friday and Saturday have no session: the archive gets the spare budget
        listing_main(["--max-requests", "20" if date.today().weekday() in (4, 5) else "6"])
    lines = out.getvalue().splitlines()
    return f"EGX listing archive (D4): {lines[-1] if lines else 'no output'}"


def _d4_d5_tables() -> str:
    """D4 universe and D5 dividends/total return, rebuilt from what is on disk (no network)."""
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from omie_d4_universe import main as universe_main
    from omie_d5_dividends import main as dividends_main

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        universe_main()
        dividends_main()
    lines = out.getvalue().splitlines()
    pick = [x for x in lines if x.endswith(" ISINs") or "share ISINs:" in x or "dividend notices parsed" in x]
    return "D4/D5 tables: " + " | ".join(pick)


def _forward() -> str:
    """C5 (cards_forward_v1_prereg.md): record tonight's forward-journal events, watch-only."""
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from omie_cards_forward import main as forward_main

    if _EOD_HOLD:
        return f"Forward journal: held tonight ({_EOD_HOLD})"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = forward_main([])
    lines = out.getvalue().splitlines()
    status = next((x for x in lines if x.startswith("Forward journal:")), "")
    if code != 0:
        return "Forward journal: " + (lines[-1] if lines else "failed")
    return status


def _cards() -> str:
    """C6: tonight's cards (holdings first, at most 5), journalled before any outcome."""
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from omie_cards import main as cards_main

    if _EOD_HOLD:
        return f"Cards: held tonight ({_EOD_HOLD})"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cards_main([])
    lines = out.getvalue().splitlines()
    return (lines[-1] if lines else "Cards: failed") if code == 0 else "Cards: " + (lines[-1] if lines else "failed")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--news", action="store_true", help="fetch today's EGX disclosures (one request)")
    parser.add_argument("--notify", action="store_true", help="show a macOS notification when done")
    args = parser.parse_args()

    from warehouse.layout import Warehouse
    from warehouse.staging import import_staged

    _lap("start")
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))  # launchd runs this via runpy: tools/ is not on the path
    import_staged(Warehouse(root=ROOT))
    _lap("import staged")
    from omie_macro_refresh import refresh as macro_refresh

    macro = _guarded(macro_refresh, "macro refresh")  # weekly; first, before anything reads omie_egx.duckdb
    _lap("macro refresh")
    from omie_tbill_refresh import refresh as tbill_refresh

    tbills = _guarded(tbill_refresh, "T-bill refresh")  # before the forward journal and cards read the T-bill file
    _lap("T-bill refresh")
    macro_facts = _guarded(_macro_agent, "macro agent")  # after both refreshes, so it reads the newest figures
    _lap("macro agent")
    index = _guarded(_index, "EGX30 index history")
    _lap("EGX30 index history")
    eod = _guarded(_eod, "end-of-day prices")
    _lap("end-of-day prices")
    universe = _guarded(_universe, "securities tables")
    _lap("securities tables")
    forward = _guarded(_forward, "forward journal")
    _lap("forward journal")
    disclosures, note = _news() if args.news else ([], "")
    _lap("news")
    movement = _guarded(_movement, "movement agent")  # after the news step, so today's disclosures count
    _lap("movement agent")
    fundamentals_facts = _guarded(_fundamentals_agent, "fundamentals agent")  # before cards, which read its findings
    _lap("fundamentals agent")
    cards = _guarded(_cards, "cards")  # after the movement agent: tonight's moves reach tonight's cards
    _lap("cards")
    results = _guarded(_results_history, "EGX results archive")
    _lap("EGX results archive")
    listing = _guarded(_listing_archive, "EGX listing archive")
    _lap("EGX listing archive")
    tables = _guarded(_d4_d5_tables, "D4/D5 tables")
    _lap("D4/D5 tables")
    egx_history = _guarded(_egx_history, "EGX history")
    _lap("EGX history")
    calendars = _guarded(_eodhd_actions, "EODHD split calendars")
    _lap("EODHD split calendars")
    fundamentals = _guarded(_fundamentals_feed, "EGX fundamentals feed")
    _lap("EGX fundamentals feed")
    history = _history()
    _lap("EODHD history")
    brief = build_brief(ROOT, disclosures=disclosures)
    _lap("build brief")
    brief.notes += [x for x in (macro, tbills, macro_facts, index, eod, universe, forward, cards, note, movement, fundamentals_facts, results, listing, tables, egx_history, calendars, fundamentals, history) if x]
    try:
        held = {h.ticker for h in brief.portfolio.holdings} if brief.portfolio else set()
        brief.notes += _undervalued(held)
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"undervaluation screen failed: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("undervaluation screen")
    try:
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from omie_paper import update as paper_update

        brief.notes += paper_update(ROOT)
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"paper portfolio failed: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("paper portfolios")
    try:
        from omie_s23_forward import update as s23_update

        brief.notes += s23_update()
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"S23 forward journal failed: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("S23 forward journal")
    try:
        from omie_scoreboard import save_scoreboard

        brief.notes += save_scoreboard(ROOT)
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"scoreboard failed: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("scoreboard")
    brief.notes += _cross_check()
    _lap("cross check")
    try:
        brief.notes += _action_watch()
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"corporate-action watch failed: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("corporate-action watch")
    try:
        from omie_insiders import save as save_insiders

        brief.notes.append(save_insiders(ROOT))
        from omie_insiders import pending_pdfs
        from omie_s25_insiders import due, run as s25_run

        if due(pending_pdfs(ROOT), date.today()):  # S25 prereg: runs once, by itself, at its trigger
            brief.notes += [f"S25 insider-buying study (pre-registered): {x}" for x in s25_run()]
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"insider trades table or S25 failed: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("insider trades")
    try:
        brief.notes.append(snapshot(ROOT, date.today()))  # run date: a weekend run must not replace Thursday's copy
    except Exception as exc:  # noqa: BLE001
        brief.notes.append(f"RECORDS SNAPSHOT FAILED: {type(exc).__name__}: {str(exc)[:80]}")
    _lap("records snapshot")
    text = render(brief)
    out = ROOT / "eye" / f"brief_{brief.as_of}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    _lap("render and save")
    import json

    (out.parent / f"timings_{date.today()}.json").write_text(
        json.dumps({"total_seconds": round(sum(x for _, x in _LAPS[1:]), 1), "steps": _LAPS[1:]}, indent=1),
        encoding="utf-8")
    print(text)
    print(f"(saved privately: {out})")
    if args.notify:
        _notify(brief, out)


if __name__ == "__main__":
    main()
