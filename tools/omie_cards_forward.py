"""C5: the nightly forward journal of R3 and F5, watch-only (cards_forward_v1_prereg.md).

    .venv/bin/python tools/omie_cards_forward.py            # record tonight's events
    .venv/bin/python tools/omie_cards_forward.py --dry-run  # compute, write nothing

Each night: join the price history (``trader.eod_join``), compute the registered
situations, then append to ``egx_data/journal/cards_forward.jsonl`` (hash-chained):
new signals (sessions from FORWARD_START on), entries at the next session's close, and
marks at 5/20/40/60 sessions once the session after the horizon is held. Nothing is
traded and no chance is printed before the first review. No network request.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from bisect import bisect_right
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_b2vq import _quarantine, _sectors  # noqa: E402
from trader.card_journal import CardJournal, entries, marks, new_signals  # noqa: E402
from trader.case_count import COST_SESSIONS, round_trip_cost  # noqa: E402
from trader.eod_join import join_daily  # noqa: E402
from trader.situations import situations  # noqa: E402
from trader.value_quality import clean_market_cap  # noqa: E402
from warehouse.currency import egp_per_usd, quote_currencies, rate_on, to_egp_return  # noqa: E402
from warehouse.eod import index_closes  # noqa: E402
from warehouse.staging import default_staging_root  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
JOURNAL = ROOT / "journal" / "cards_forward.jsonl"
#: prereg §2: the rules a signal was made under, hashed into every signal.
RULE_FILES = (
    Path(__file__).resolve().parent.parent / "packages" / "trader" / "src" / "trader" / "situations.py",
    Path(__file__).resolve().parent.parent / "packages" / "trader" / "src" / "trader" / "case_count.py",
    Path(__file__).resolve().parent.parent / "packages" / "trader" / "src" / "trader" / "card_journal.py",
    Path(__file__).resolve().parent.parent / "docs" / "research" / "atlas" / "cards_forward_v1_prereg.md",
    Path(__file__).resolve().parent.parent / "docs" / "research" / "atlas" / "cards_forward_v1_addendum1_badprint.md",
    Path(__file__).resolve().parent.parent / "docs" / "research" / "atlas" / "cards_forward_v1_addendum2_known_at.md",
    Path(__file__).resolve().parent.parent / "packages" / "trader" / "src" / "trader" / "known_at_d7.py",
)


def rules_sha256() -> str:
    digest = hashlib.sha256()
    for path in RULE_FILES:
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def data_sha256(daily: pl.DataFrame, fund: pl.DataFrame, isin: str, session: date) -> str:
    """prereg §2: the input rows the signal used - the stock's prices to the session and
    its statements known by then."""
    rows = (daily.filter((pl.col("isin") == isin) & (pl.col("trade_date") <= session))
            .select("trade_date", "high", "low", "close", "turnover", "market_cap").sort("trade_date"))
    facts = fund.filter((pl.col("isin") == isin) & (pl.col("known_at") <= session)).sort("fiscal_year_end")
    digest = hashlib.sha256(rows.write_csv().encode())
    digest.update(facts.write_csv().encode())
    return digest.hexdigest()


#: The prereg was registered on 2026-11-16 with no later session seen: signals start the
#: session after it. Earlier episodes are history, never journalled.
FORWARD_START = date(2026, 11, 17)


def tbill_lookup(path: Path):  # type: ignore[no-untyped-def]
    table = pl.read_csv(path).with_columns(pl.col("auction_date").str.to_date()).sort("auction_date")
    days, rates = table["auction_date"].to_list(), table["yield_pct"].to_list()

    def rate(day: date) -> float | None:
        i = bisect_right(days, day) - 1
        return float(rates[i]) / 100.0 if i >= 0 else None
    return rate


def load_inputs() -> dict[str, object]:
    """Everything a run reads, once (a replay reuses it with an earlier cut-off)."""
    return {
        "fund": pl.read_parquet(ROOT / "silver" / "fundamentals_annual" / "fundamentals_annual.parquet"),
        "mub": pl.read_parquet(ROOT / "silver" / "mubasher_daily" / "mubasher_daily.parquet"),
        "eod": pl.read_parquet(ROOT / "silver" / "eod_prices" / "eod_prices.parquet"),
        "quarantine": dict(_quarantine(ROOT)),
        "sectors": _sectors(ROOT),
        "index": index_closes([ROOT, default_staging_root() / "egx_data"]),
        "tbill": tbill_lookup(ROOT / "reference" / "tbill_91d.csv"),
        **_d6_d8_inputs(),
        **_d2_inputs(),
    }


def _d2_inputs() -> dict[str, object]:
    """Addendum 1 (2026-11-22): D2's latest verdicts as (ISIN, session) -> "bad" / "real"."""
    files = sorted((ROOT / "silver" / "price_checks").glob("d2_prints_*.parquet"),
                   key=lambda f: f.stat().st_mtime)
    if not files:
        return {"known_prints": {}, "d2_file": None, "d2_sha256": None}
    latest = files[-1]
    table = pl.read_parquet(latest)
    known: dict[tuple[str, date], str] = {}
    for r in table.iter_rows(named=True):
        if r["verdict"] == "confirmed":
            known[(str(r["isin"]), r["trade_date"])] = "real"
        elif r["verdict"] == "corrected" and (r["grade"] == "A" or r.get("corroboration") not in (None, "TradingView only")):
            known[(str(r["isin"]), r["trade_date"])] = "bad"
    return {"known_prints": known, "d2_file": latest.name,
            "d2_sha256": hashlib.sha256(latest.read_bytes()).hexdigest()}


def _d6_d8_inputs() -> dict[str, object]:
    """Added 2026-11-21 (D6, D8), reported beside the registered fields, never replacing them:
    EGX30 total return (EGX's EGX30_TR), EGP per USD from EGX's two EGX30 indexes, and
    each security's quote currency."""
    path = ROOT / "silver" / "index_daily" / "index_daily.parquet"
    index_daily = pl.read_parquet(path) if path.exists() else pl.DataFrame()
    tr = ({} if index_daily.is_empty() else
          dict(index_daily.filter(pl.col("index_name") == "EGX30_TR").select("trade_date", "close").iter_rows()))
    return {"egx30_tr": tr, "fx": egp_per_usd(index_daily) if not index_daily.is_empty() else {},
            "currencies": quote_currencies(ROOT)}


def annotate_marks(new_marks: list[dict[str, object]], entries_open: list[dict[str, object]],
                   inputs: dict[str, object]) -> None:
    """D6/D8 (2026-11-21), beside the registered fields: the EGX30 total return over the
    mark's sessions and, for a USD-quoted stock, its net return in EGP (EGX's own rate)."""
    tr: dict[date, float] = inputs.get("egx30_tr", {})  # type: ignore[assignment]
    fx: dict[date, float] = inputs.get("fx", {})  # type: ignore[assignment]
    currencies: dict[str, str] = inputs.get("currencies", {})  # type: ignore[assignment]
    entry_day = {int(str(e["entry_seq"])): date.fromisoformat(str(e["session"])) for e in entries_open}
    for m in new_marks:
        m["bad_print_rule"] = "v2 (addendum 1)"
        m["d2_file"], m["d2_sha256"] = inputs.get("d2_file"), inputs.get("d2_sha256")
        opened_on = entry_day.get(int(str(m["entry_seq"])))
        marked_on = date.fromisoformat(str(m["session"]))
        t0 = tr.get(opened_on) if opened_on is not None else None
        t1 = tr.get(marked_on)
        m["egx30_tr"] = t1 / t0 - 1.0 if t0 and t1 else None
        if m["egx30_tr"] is None:
            m["egx30_tr_note"] = "EGX30_TR close not held for both sessions"
        if currencies.get(str(m.get("isin"))) == "USD" and opened_on is not None:
            r0, r1 = rate_on(fx, opened_on), rate_on(fx, marked_on)
            m["quote_currency"] = "USD"
            m["egp_per_usd"] = [r0, r1]
            m["net_egp"] = to_egp_return(float(str(m["net"])), r0, r1) if r0 and r1 else None


def run(journal: CardJournal, inputs: dict[str, object], *, start: date = FORWARD_START,
        until: date | None = None, dry_run: bool = False) -> dict[str, Any]:
    """One night. ``until`` cuts every input at that session (a replay); None: all held."""
    fund: pl.DataFrame = inputs["fund"]  # type: ignore[assignment]
    mub: pl.DataFrame = inputs["mub"]  # type: ignore[assignment]
    eod: pl.DataFrame = inputs["eod"]  # type: ignore[assignment]
    index: dict[date, float] = inputs["index"]  # type: ignore[assignment]
    if until is not None:
        mub = mub.filter(pl.col("trade_date") <= until)
        eod = eod.filter(pl.col("session") <= until)
        index = {d: v for d, v in index.items() if d <= until}
    quarantine: dict[str, frozenset[date]] = inputs["quarantine"]  # type: ignore[assignment]
    joined = join_daily(mub, eod, quarantine)
    daily = clean_market_cap(joined.daily)
    frame = situations(fund, daily, inputs["sectors"], joined.quarantined)  # type: ignore[arg-type]

    market_days = sorted(set(daily["trade_date"].to_list()))
    prices: dict[str, tuple[list[date], list[float]]] = {}
    highs_lows: dict[str, tuple[list[float], list[float]]] = {}
    tickers: dict[str, str] = {}
    for key, group in daily.sort(["isin", "trade_date"]).partition_by("isin", as_dict=True).items():
        isin = str(key[0])
        prices[isin] = (group["trade_date"].to_list(), [float(x) for x in group["close"].to_list()])
        highs_lows[isin] = (group["high"].fill_null(group["close"]).to_list(),
                            group["low"].fill_null(group["close"]).to_list())
        tickers[isin] = str(group["ticker"].drop_nulls().tail(1).to_list()[0]) if group["ticker"].drop_nulls().len() else ""
    stock_days = {isin: series[0] for isin, series in prices.items()}
    pool_at: dict[date, list[str]] = {}
    for isin, day in frame.select("isin", "trade_date").iter_rows():
        pool_at.setdefault(day, []).append(isin)

    def cost_at(isin: str, session: date) -> float:
        days = prices[isin][0]
        end = bisect_right(days, session)
        start = max(0, end - COST_SESSIONS)
        return round_trip_cost(highs_lows[isin][0][start:end], highs_lows[isin][1][start:end])

    lines = journal.lines()
    found = [s for s in new_signals(frame, stock_days, tickers, market_days, lines)
             if s["session"] >= start]  # type: ignore[operator]
    rules = rules_sha256()
    currencies: dict[str, str] = inputs.get("currencies", {})  # type: ignore[assignment]
    for signal in found:
        signal["quote_currency"] = currencies.get(str(signal["isin"]), "EGP")
        signal["rules_sha256"] = rules
        signal["data_sha256"] = data_sha256(daily, fund, str(signal["isin"]), signal["session"])  # type: ignore[arg-type]
    written = 0 if dry_run else journal.append(found)

    waiting = journal.open_signals() if not dry_run else []
    costs = {str(s["isin"]): cost_at(str(s["isin"]), date.fromisoformat(str(s["session"])))
             for s in waiting}
    opened = entries([{**s, "session": date.fromisoformat(str(s["session"]))} for s in waiting],
                     prices, costs, market_days)
    entered = 0 if dry_run else journal.append(opened)

    index_series = (sorted(index), [index[d] for d in sorted(index)]) if index else None
    pending = [{**e, "session": date.fromisoformat(str(e["session"]))} for e in journal.open_entries()]
    for e in pending:
        if e.get("signal_session"):
            e["signal_session"] = date.fromisoformat(str(e["signal_session"]))
    new_marks = marks(pending, prices, market_days, pool_at,
                      inputs["tbill"], index_series,  # type: ignore[arg-type]
                      known_prints=inputs.get("known_prints", {}))  # type: ignore[arg-type]
    annotate_marks(new_marks, pending, inputs)
    for m in new_marks:                 # prereg §3: a missing benchmark says why
        if m.get("egx30") is None:
            m["egx30_note"] = "EGX30 close not held for both sessions (held from 2026-10-07)"
        if m.get("tbill") is None:
            m["tbill_note"] = "no T-bill auction on or before the entry in reference/tbill_91d.csv"
    marked = 0 if dry_run else journal.append(new_marks)
    return {"found": found, "opened": opened, "marks": new_marks, "written": written,
            "entered": entered, "marked": marked, "market_days": market_days, "joined": joined,
            "prices": prices, "pool_at": pool_at, "index_series": index_series}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C5 forward journal (watch-only). No network.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    journal = CardJournal(JOURNAL)
    problems = journal.verify()
    if problems:
        print(f"Forward journal is broken, nothing written: {problems[0]}")
        return 2
    result = run(journal, load_inputs(), dry_run=args.dry_run)
    found, opened, new_marks = result["found"], result["opened"], result["marks"]
    market_days, joined = result["market_days"], result["joined"]
    written, entered, marked = result["written"], result["entered"], result["marked"]

    status = journal.status_line()
    today = datetime.now(timezone.utc).date().isoformat()
    report = ROOT / "cards" / f"forward_{today}.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    text = [f"# Forward journal {today}", "",
            f"Latest session in the data: {market_days[-1]} (prices joined at {joined.junction}; "
            f"{len(joined.adjustments)} split/bonus adjustments, "
            f"{sum(1 for v in joined.quarantined.values() if market_days[-1] in v)} stocks quarantined today).",
            "", f"New signals {len(found)}, entries {len(opened)}, marks {len(new_marks)}"
            + (" (dry run: nothing written)" if args.dry_run else "."), "", status, ""]
    for s in found:
        text.append(f"* signal {s['type']} ({s['expects']}) {s['ticker']} on {s['session']} at "
                    f"{float(s['close']):.2f}" + ("" if s["on_time"] else " - LATE, not evaluated"))
    for m in new_marks:
        text.append(f"* mark {m['isin']} h={m['horizon']} net {float(m['net']):+.2%}")
    if not args.dry_run:
        report.write_text("\n".join(text) + "\n", encoding="utf-8")
    print("\n".join(text))
    print(f"written: signals {written}, entries {entered}, marks {marked}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
