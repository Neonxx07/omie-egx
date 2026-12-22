"""The AI advisor's tools (ADR 0052): a stock's dossier, the advisor's record, and recording a call.

    .venv/bin/python tools/omie_advise.py dossier OLFI        # everything OMIE holds on one stock
    .venv/bin/python tools/omie_advise.py holdings            # the dossier of every holding
    .venv/bin/python tools/omie_advise.py record              # the advisor's live record
    .venv/bin/python tools/omie_advise.py call OLFI buy 0.6 "reason in one line"

Reads data already on this laptop; makes no request. ``call`` writes the
advice into the prediction journal before its outcome exists; the journal
scores it after 20 sessions against cash. No ESTHMR input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_value import quarantine_dates  # noqa: E402

from trader.advisor import ADVISOR_HORIZON, advice_prediction  # noqa: E402
from trader.data import load_market  # noqa: E402
from trader.eye import _risk_free, load_owner_settings  # noqa: E402
from trader.filed_earnings import filed_earnings, pe_check  # noqa: E402
from trader.holdings import HOLDINGS_FILE  # noqa: E402
from trader.journal import JOURNAL_FILE, Journal  # noqa: E402
from trader.value import value_screen  # noqa: E402
from trader.sharia import sharia_line  # noqa: E402
from trader.findings import read_findings  # noqa: E402

ROOT = Path("egx_data")
RESULTS_SHOWN = 6          # annual results
ANNOUNCEMENTS_SHOWN = 4    # latest results announcements of any period


def _change(close: list[float], sessions: int) -> str:
    return f"{close[-1] / close[-1 - sessions] - 1:+.0%}" if len(close) > sessions and close[-1 - sessions] else "n/a"


SLOT_EGP = 10_000.0        # a paper-portfolio slot (a tenth of EGP 100,000): the size costs and liquidity are shown for


def _scenarios(s: object, row: object) -> list[str]:
    """Return scenarios and their uncertainty from code, never from the model: OMIE's calibrated range forecast
    (frozen calibration, scored in the journal as range80/tail10), and the cost and liquidity of a slot."""
    from trader.costs import order_cost
    from trader.forecast import forecast, load_or_freeze

    out: list[str] = []
    cal_path = ROOT / "research" / "forecast_calibration.json"
    if s is not None and cal_path.exists():
        cals = load_or_freeze(cal_path, [])
        cal = cals.get(ADVISOR_HORIZON) or (cals[max(cals)] if cals else None)
        f = forecast(s.dates, s.close, s.quarantined, cal) if cal is not None else None  # type: ignore[attr-defined]
        if f is not None:
            out.append(f"Scenarios ({f.horizon} sessions, OMIE's calibrated 80% range from {f.data_date}): "
                       f"{f.lower:.2f} to {f.upper:.2f} ({f.lower / f.close - 1:+.0%} to {f.upper / f.close - 1:+.0%}); "
                       f"chance of a fall of 10% or more {f.fall_probability:.0%} (all stocks: {f.fall_base:.0%}). "
                       "A statement of spread, not of direction.")
    if row is not None:
        cost = 2 * order_cost(SLOT_EGP)
        mvt = float(row.median_value_traded)  # type: ignore[attr-defined]
        out.append(f"Costs and liquidity: an EGP {SLOT_EGP:,.0f} position costs about EGP {cost:,.0f} "
                   f"({cost / SLOT_EGP:.1%}) to buy and sell at the broker's schedule, before the spread; it is "
                   + (f"{SLOT_EGP / mvt:.2%}" if SLOT_EGP / mvt >= 0.0001 else "under 0.01%")
                   + " of a day's median value traded")
    return out


def _v2_view(isin: str | None) -> list[str]:
    """How the approved v2 rules (filed earnings) read the stock."""
    if isin is None:
        return []
    from trader.value_v2 import filed_value_screen

    rows = filed_value_screen(ROOT, quarantined_since=quarantine_dates(ROOT))
    hit = next(((k, r) for k, r in enumerate(rows, 1) if r.isin == isin), None)
    if hit is None:
        return ["Value v2 (filed earnings): not ranked (no fresh, profitable filed twelve months, or illiquid)"]
    k, r = hit
    unflagged = [x.isin for x in rows if not x.flags]
    pick = f"; would be pick {unflagged.index(isin) + 1}" if isin in unflagged[:10] else ""
    return [f"Value v2 (filed earnings): rank {k} of {len(rows)}, P/E {r.pe:.1f}{pick}; {r.notes[1]}"] + \
        [f"  ⚑ v2: {x}" for x in r.flags]


INSIDER_DAYS = 90


def _facts(isin: str) -> list[str]:
    """Facts that are not signals (ADR 0054): EGX's Shariah index flag and recent insider trades."""
    from datetime import date, timedelta

    out: list[str] = []
    obs = ROOT / "silver" / "securities" / "observations.parquet"
    if obs.exists():
        out.append(sharia_line(pl.read_parquet(obs), isin, date.today()))
    macro = (read_findings(ROOT, as_of=date.today()).filter(agent="macro").sort("known_at")
             .unique("check", keep="last"))
    claims = dict(macro.select("check", "claim").iter_rows())
    out += [f"Macro (latest public): {claims[k]}" for k in ("inflation", "real_tbill_yield") if k in claims]
    trades = ROOT / "silver" / "insider_trades" / "insider_trades.parquet"
    if trades.exists():
        since = date.today() - timedelta(days=INSIDER_DAYS)
        t = pl.read_parquet(trades).filter((pl.col("isin") == isin) & (pl.col("session") >= since))
        if t.height:
            parts = (t.group_by(["role", "side"]).agg(pl.col("shares").sum(), pl.len())
                     .sort(["role", "side"]).iter_rows(named=True))
            out.append(f"Insider trades, last {INSIDER_DAYS} days (EGX section-7 bulletins; no names or prices): "
                       + "; ".join(f"{r['role']} {r['side']} {r['shares']:,.0f} shares in {r['len']} trades"
                                   for r in parts))
        else:
            out.append(f"Insider trades: none in EGX's bulletins held for the last {INSIDER_DAYS} days")
    return out


def dossier(ticker: str) -> list[str]:
    ticker = ticker.upper().removesuffix(".CA")
    market = {s.ticker: s for s in load_market(ROOT)}
    screen = value_screen(ROOT, quarantined_since=quarantine_dates(ROOT))
    rank = next(((k, r) for k, r in enumerate(screen, 1) if r.ticker == ticker), None)
    s = market.get(ticker)
    isin = rank[1].isin if rank else s.isin if s else None
    out = [f"# {ticker} ({isin or 'ISIN unknown'})"]

    if rank:
        k, r = rank
        sector = f", sector median {r.sector_median_pe:.1f}" if r.sector_median_pe else ""
        out += [f"Value: rank {k} of {len(screen)} by earnings yield; P/E {r.pe:.1f}{sector}; sector "
                f"{r.sector}; dividend yield {r.dividend_yield or 0:.1f}%; trades ~EGP "
                f"{r.median_value_traded / 1e6:,.1f}m/day (EGX stock-info {r.trade_date})"]
        out += [f"  ⚑ {f}" for f in r.flags] or ["  no value-trap flag"]
        ttm_pe, pe_warn = pe_check(r.market_cap, r.pe, filed_earnings(ROOT).get(r.isin))
        if ttm_pe is not None:
            out.append(f"  P/E on filed twelve-month earnings: {ttm_pe:.1f}")
        if pe_warn:
            out.append(f"  ⚠ {pe_warn}")
    else:
        out.append("Value: not in the screen (a loss, no P/E, illiquid, or not traded for 30 days)")

    if s is not None:
        c = [float(x) for x in s.close]
        out.append(f"Price: {c[-1]:.2f} on {s.dates[-1]}; 1 month {_change(c, 21)}, 3 months {_change(c, 63)}, "
                   f"1 year {_change(c, 250)}; {len(c)} sessions held")
    else:
        out.append("Price: no price history held")
    out += _scenarios(s, rank[1] if rank else None)
    out += _v2_view(isin)

    ann_path = ROOT / "silver" / "statement_announcements" / "statement_announcements.parquet"
    if isin and ann_path.exists():
        ann = pl.read_parquet(ann_path).filter((pl.col("isin") == isin) & pl.col("net_profit").is_not_null())
        if ann.height:
            yearly = (ann.filter(pl.col("period_start").is_not_null() & pl.col("period_end").is_not_null())
                      .with_columns(pl.col("period_start").str.to_date(), pl.col("period_end").str.to_date())
                      .filter((pl.col("period_end") - pl.col("period_start")).dt.total_days().is_between(360, 370))
                      .with_columns((pl.col("scope") == "consolidated").alias("_cons"))
                      .sort(["period_end", "_cons", "announced_at"]).group_by("period_end").last()
                      .sort("period_end").tail(RESULTS_SHOWN))
            out.append("Annual net profit (EGX results announcements; unit not stated by EGX): " + "; ".join(
                f"{a['period_end'].year} {a['net_profit']:,.0f}{' (consol.)' if a['_cons'] else ''}"
                for a in yearly.iter_rows(named=True)) if yearly.height else "Annual net profit: none held yet")
            out.append("Latest results announcements:")
            for a in ann.sort("announced_at").tail(ANNOUNCEMENTS_SHOWN).iter_rows(named=True):
                before = (f" vs {a['comparative_net_profit']:,.0f} a year earlier"
                          if a["comparative_net_profit"] is not None else "")
                out.append(f"  {str(a['announced_at'])[:10]}: {a['period_start']}..{a['period_end']} "
                           f"{a['scope'] or ''} net profit {a['net_profit']:,.0f}{before}; {a['audit_status'] or ''}")
        else:
            out.append("Results announcements: none held yet (the archive backfill is still running)")

    if isin:
        out += _facts(isin)

    holdings = ROOT / HOLDINGS_FILE
    if holdings.exists():
        held = [p for p in json.loads(holdings.read_text(encoding="utf-8"))["positions"] if p["ticker"] == ticker]
        for p in held:
            gain = f", {float(s.close[-1]) / float(p['cost']) - 1:+.0%} vs cost" if s is not None else ""
            out.append(f"Owner holds {float(p['units']):,.0f} at cost {float(p['cost']):.2f}{gain}")

    if isin:
        journal = Journal(ROOT / JOURNAL_FILE)
        scored = journal.outcomes()
        open_calls = [p for pid, p in journal.predictions().items()
                      if str(p["family"]).startswith("advisor:") and p["isin"] == isin and pid not in scored]
        out += [f"Open advisor call: {p['claim']}" for p in open_calls]
    return out


def record_lines() -> list[str]:
    fams = {f: r for f, r in Journal(ROOT / JOURNAL_FILE).families().items() if f.startswith("advisor:")}
    if not fams:
        return ["Advisor record: no calls yet. Until it has a scored record, treat its advice as unproven."]
    lines = ["Advisor record (prediction journal, scored against cash after 20 sessions):"]
    for f, r in sorted(fams.items()):
        if not r.scored:
            lines.append(f"  {f}: none scored yet; {r.open} open; verdict: {r.verdict}")
            continue
        lines.append(f"  {f}: {r.scored} scored, right {r.hit_rate:.0%} vs a bar of {r.base:.0%}; {r.open} open; "
                     f"verdict: {r.verdict}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dossier").add_argument("ticker")
    sub.add_parser("holdings")
    sub.add_parser("record")
    call = sub.add_parser("call")
    call.add_argument("ticker")
    call.add_argument("action", choices=["buy", "avoid"])
    call.add_argument("confidence", type=float)
    call.add_argument("reason")
    args = parser.parse_args()

    if args.cmd == "dossier":
        print("\n".join(dossier(args.ticker)))
    elif args.cmd == "holdings":
        path = ROOT / HOLDINGS_FILE
        tickers = [p["ticker"] for p in json.loads(path.read_text(encoding="utf-8"))["positions"]
                   if p["kind"] == "stock"] if path.exists() else []
        print("\n\n".join("\n".join(dossier(t)) for t in tickers) or "no holdings file")
    elif args.cmd == "record":
        print("\n".join(record_lines()))
    else:
        market = {s.ticker: s for s in load_market(ROOT)}
        s = market.get(args.ticker.upper().removesuffix(".CA"))
        if s is None:
            sys.exit(f"{args.ticker}: no price history held, so the call cannot be scored; not recorded")
        rf = _risk_free(ROOT, load_owner_settings(ROOT))
        try:
            p = advice_prediction(s, args.action, args.confidence, args.reason, rf, ADVISOR_HORIZON)
        except ValueError as e:
            sys.exit(f"not recorded: {e}")
        written = Journal(ROOT / JOURNAL_FILE).record([p])
        print(f"recorded: {p.claim} (confidence {p.p:.0%}, bar {p.base:.0%})" if written else
              f"not recorded: an advisor:{args.action} call on {s.ticker} is still open")


if __name__ == "__main__":
    main()
