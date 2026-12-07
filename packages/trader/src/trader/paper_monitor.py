"""The paper portfolio's daily assessment: is the record intact, and what is it showing?

Read-only over the ledger (``trader.paper``); it never writes to it. Each run
produces one dated assessment:

* **integrity**: the hash chain; the rules hash; every trade's price against
  EGX's stock-info close for that session and against the market-watch close;
  every fee recomputed from the cost schedule; cash rebuilt from trades and
  dividends; every mark's value rebuilt from its positions; every market
  session since entry marked once;
* **data quality**: stale prices of held stocks, sessions without a benchmark
  close, share changes not applied;
* **performance**: value, cash, return after costs, maximum drawdown, the
  same window for the EGX 30, the EGX 70 EWI and T-bills;
* **each stock**: entry, latest close, return, contribution in EGP, its move
  against the EGX 70 EWI, dividends, and the **EGX disclosures OMIE captured**
  for it since entry. A disclosure is evidence that something happened, not
  proof of why the price moved;
* **edge evidence**: what the record can and cannot say yet.

Nothing missing is filled in: an absent figure is written as absent.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from trader.costs import BROKER_2026, order_cost
from trader.paper import RULES_SHA256, SCHEDULES, Market, PaperLedger

__all__ = ["Assessment", "MIN_PERIODS_FOR_EVIDENCE", "assess", "render"]

MIN_PERIODS_FOR_EVIDENCE = 12      # monthly periods before the record says anything about an edge
PRICE_TOLERANCE = 1e-9
CROSS_SOURCE_TOLERANCE = 0.005     # stock-info vs market-watch close


@dataclass
class Assessment:
    as_of: date | None
    integrity: list[str] = field(default_factory=list)        # problems; empty = intact
    checks: list[str] = field(default_factory=list)           # what was checked and passed
    quality: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    stocks: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)


def _ret(a: float | None, b: float | None) -> float | None:
    return b / a - 1 if a and b else None


def assess(ledger: PaperLedger, market: Market, *, egx70: dict[date, float],
           market_watch: dict[str, dict[date, tuple[float, float]]] | None = None,
           disclosures: Sequence[dict[str, Any]] = ()) -> Assessment:
    lines = ledger.lines()
    marks = [e for e in lines if e["event"] == "mark"]
    a = Assessment(date.fromisoformat(marks[-1]["session"]) if marks else None)

    # ---- integrity -------------------------------------------------------
    a.integrity += ledger.verify()
    if lines and lines[0].get("rules_sha256") != RULES_SHA256:
        a.integrity.append("the ledger's rules hash is not the frozen rules' hash")
    a.checks.append(f"hash chain over {len(lines)} lines; rules hash {RULES_SHA256[:12]}…")
    trades = [e for e in lines if e["event"] == "trade"]
    schedule, fx_fixed = BROKER_2026, False
    for t in lines:
        # the ledger's own recorded changes decide which schedule and which currency a trade used
        if t["event"] == "costs_changed":
            schedule = SCHEDULES[t["source"]]
        elif t["event"] == "currency_fix":
            fx_fixed = True
        if t["event"] != "trade":
            continue
        day = date.fromisoformat(t["session"])
        snap = market.get(day, {}).get(t["isin"])
        quoted = snap.native_close if snap is not None and snap.native_close and not fx_fixed else None
        ref = quoted if quoted is not None else snap.close if snap is not None else None
        if ref is None:
            a.integrity.append(f"{t['ticker']} {t['side']} on {day}: no stock-info close held for that session")
        elif abs(ref - float(t["price"])) > PRICE_TOLERANCE:
            a.integrity.append(f"{t['ticker']} {t['side']} on {day}: price {t['price']} but stock-info says "
                               f"{ref}")
        fee = order_cost(float(t["value"]), schedule)
        if abs(fee - float(t["cost"])) > 1e-6:
            a.integrity.append(f"{t['ticker']} {t['side']} on {day}: fee {t['cost']:.2f} is not the schedule's "
                               f"{fee:.2f}")
        if abs(float(t["shares"]) * float(t["price"]) - float(t["value"])) > 1e-6:
            a.integrity.append(f"{t['ticker']} {t['side']} on {day}: shares x price is not the value")
        mw = (market_watch or {}).get(t["isin"], {}).get(day)
        if mw and abs(mw[0] / float(t["price"]) - 1) > CROSS_SOURCE_TOLERANCE:
            a.quality.append(f"{t['ticker']} on {day}: stock-info close {t['price']} vs market-watch {mw[0]}")
    a.checks.append(f"{len(trades)} trades: prices against stock-info, fees against the broker schedule, "
                    "values against shares x price, closes against market-watch where captured")

    cash = float(lines[0]["capital"]) if lines else 0.0
    shares: dict[str, float] = {}
    for e in lines:
        if e["event"] == "trade":
            sign = 1 if e["side"] == "buy" else -1
            cash -= sign * float(e["value"]) + float(e["cost"])
            shares[e["isin"]] = shares.get(e["isin"], 0.0) + sign * float(e["shares"])
            if shares[e["isin"]] <= 1e-9:
                shares.pop(e["isin"])
        elif e["event"] == "dividend":
            cash += float(e["net"])
        elif e["event"] == "share_change" and e["applied"]:
            shares[e["isin"]] *= float(e["ratio"])
        elif e["event"] == "currency_correction":
            shares[e["isin"]] = float(e["shares_after"])
        elif e["event"] == "mark":
            if abs(cash - float(e["cash"])) > 0.01:
                a.integrity.append(f"mark {e['session']}: cash {e['cash']:.2f}, rebuilt {cash:.2f}")
            held = {i: float(p[0]) for i, p in e["positions"].items()}
            if set(held) != set(shares) or any(abs(held[i] - shares[i]) > 1e-6 for i in held):
                a.integrity.append(f"mark {e['session']}: positions differ from those rebuilt from trades")
            value = float(e["cash"]) + sum(float(p[0]) * float(p[1]) for p in e["positions"].values())
            if abs(value - float(e["value"])) > 0.01:
                a.integrity.append(f"mark {e['session']}: value {e['value']:.2f}, rebuilt {value:.2f}")
    a.checks.append(f"cash, positions and value rebuilt for {len(marks)} daily marks")
    if marks:
        first = date.fromisoformat(marks[0]["session"])
        expected = [d for d in sorted(market) if d >= first]
        marked = [date.fromisoformat(m["session"]) for m in marks]
        if marked != expected:
            a.integrity.append(f"marked sessions {len(marked)} vs market sessions held {len(expected)} since "
                               f"{first}: missing {sorted(set(expected) - set(marked))[:5]}, "
                               f"duplicated {len(marked) - len(set(marked))}")
        a.checks.append(f"every market session since {first} marked exactly once")

    # ---- data quality ---------------------------------------------------
    for m in marks[-1:]:
        for isin, (_, _, age) in m["positions"].items():
            if age:
                a.quality.append(f"{_ticker(lines, isin)}: valued at a close {age} days old (did not trade)")
    no30 = [m["session"] for m in marks if not m.get("egx30")]
    no70 = [m["session"] for m in marks if not m.get("egx70")]
    if no30:
        a.quality.append(f"EGX 30 close missing on {len(no30)} marked sessions (latest {no30[-1]})")
    if no70:
        a.quality.append(f"EGX 70 EWI close missing on {len(no70)} marked sessions (latest {no70[-1]})")
    for e in lines:
        if e["event"] == "share_change" and not e["applied"]:
            a.quality.append(f"{_ticker(lines, e['isin'])}: listed shares x{e['ratio']:.3f} on {e['session']} "
                             "without a matching price move; not applied, needs a look")
        if e["event"] in ("slot_in_cash", "pending_sale"):
            a.quality.append(f"{e.get('ticker') or _ticker(lines, e['isin'])}: {e['event'].replace('_', ' ')} "
                             f"on {e['session']}")

    if not marks:
        return a

    # ---- performance ----------------------------------------------------
    start = next(m for m in marks if m["rebalance"])
    last = marks[-1]
    values = [float(m["value"]) for m in marks]
    peak, drawdown, trough_day = values[0], 0.0, None
    for m, v in zip(marks, values):
        peak = max(peak, v)
        if v / peak - 1 < drawdown:
            drawdown, trough_day = v / peak - 1, m["session"]
    daily = [b / a_ - 1 for a_, b in zip(values, values[1:])]
    a.summary = {
        "start": start["session"], "as_of": last["session"], "sessions": len(marks),
        "value": float(last["value"]), "cash": float(last["cash"]),
        "return": float(last["value"]) / float(start["value"]) - 1,
        "return_on_capital": float(last["value"]) / float(lines[0]["capital"]) - 1,
        "max_drawdown": drawdown, "trough": trough_day,
        "daily_volatility": (sum((x - sum(daily) / len(daily)) ** 2 for x in daily) / (len(daily) - 1)) ** 0.5
        if len(daily) > 1 else None,
        "egx30": _ret(start.get("egx30"), last.get("egx30")),
        "egx70": _ret(next((m.get("egx70") for m in marks if m.get("egx70")), None), last.get("egx70")),
        "egx70_from": next((m["session"] for m in marks if m.get("egx70")), None),
        "tbill": float(last["tbill"]) / float(start["tbill"]) - 1,
        "costs": sum(float(t["cost"]) for t in trades),
        "dividends": sum(float(e["net"]) for e in lines if e["event"] == "dividend"),
    }

    # ---- each stock -----------------------------------------------------
    sessions = sorted(market)
    capital = float(start["value"])
    for isin in sorted({t["isin"] for t in trades}):
        buys = [t for t in trades if t["isin"] == isin and t["side"] == "buy"]
        sells = [t for t in trades if t["isin"] == isin and t["side"] == "sell"]
        divs = sum(float(e["net"]) for e in lines if e["event"] == "dividend" and e["isin"] == isin)
        pos = last["positions"].get(isin)
        latest = float(pos[1]) if pos else None
        held_value = float(pos[0]) * float(pos[1]) if pos else 0.0
        pnl = (held_value + sum(float(t["value"]) - float(t["cost"]) for t in sells) + divs
               - sum(float(t["value"]) + float(t["cost"]) for t in buys))
        entry = float(buys[0]["price"])
        entry_day = date.fromisoformat(buys[0]["session"])
        stock_ret = _ret(entry, latest) if latest else None
        e70 = _ret(egx70.get(entry_day), egx70.get(date.fromisoformat(last["session"])))
        news = [d for d in disclosures if d.get("isin") == isin and str(d.get("published", ""))[:10] >= str(entry_day)]
        a.stocks.append({
            "ticker": buys[0]["ticker"], "isin": isin, "entry_day": entry_day, "entry": entry, "latest": latest,
            "stale_days": pos[2] if pos else None, "return": stock_ret, "pnl": pnl, "contribution": pnl / capital,
            "vs_egx70": None if stock_ret is None or e70 is None else stock_ret - e70,
            "dividends": divs, "sessions_traded": sum(1 for d in sessions if d >= entry_day and isin in market[d]),
            "disclosures": news})
    a.stocks.sort(key=lambda s: -s["pnl"])

    # ---- edge evidence --------------------------------------------------
    periods = [e for e in lines if e["event"] == "period_close"]
    beat = [s for s in a.stocks if s["vs_egx70"] is not None and s["vs_egx70"] > 0]
    a.evidence = [
        f"closed monthly periods: {len(periods)} of the {MIN_PERIODS_FOR_EVIDENCE} needed before the record "
        "can say anything about an edge; until then every result is consistent with luck",
        f"stocks beating the EGX 70 EWI since entry: {len(beat)} of "
        f"{sum(1 for s in a.stocks if s['vs_egx70'] is not None)} (a coin would give about half)",
    ]
    if periods:
        wins30 = sum(1 for p in periods if p["egx30"] is not None and p["portfolio"] > p["egx30"])
        wins70 = sum(1 for p in periods if p["egx70"] is not None and p["portfolio"] > p["egx70"])
        winsb = sum(1 for p in periods if p["portfolio"] > p["tbill"])
        a.evidence.append(f"months beating EGX 30 {wins30}, EGX 70 {wins70}, T-bills {winsb}, of {len(periods)}")
    return a


def _ticker(lines: list[dict[str, Any]], isin: str) -> str:
    return next((str(e["ticker"]) for e in lines if e.get("isin") == isin and e.get("ticker")), isin)


def _pct(x: float | None) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:+.2%}"


def render(a: Assessment, *, written: date, title: str = "Paper portfolio assessment") -> str:
    out = [f"# {title}: {written}", "",
           f"Data through session {a.as_of or 'none yet'}. Generated by `trader.paper_monitor` from the ledger; "
           "facts only. Interpretation, where added, is marked as such.", "", "## Record integrity", ""]
    out += ([f"* **PROBLEM:** {x}" for x in a.integrity] or ["* intact: no problem found"])
    out += [f"* checked: {x}" for x in a.checks]
    out += ["", "## Data quality", ""] + ([f"* {x}" for x in a.quality] or ["* nothing to flag"])
    if not a.summary:
        out += ["", "No position held yet: the portfolio enters at the first close after its decision day."]
        return "\n".join(out) + "\n"
    s = a.summary
    out += ["", "## Performance (after all costs)", "",
            "| | return |", "|---|---|",
            f"| portfolio, from {s['start']} | {_pct(s['return'])} |",
            f"| EGX 30 (price), same window | {_pct(s['egx30'])} |",
            f"| EGX 70 EWI (price), from {s['egx70_from'] or 'n/a'} | {_pct(s['egx70'])} |",
            f"| T-bills (gross), same window | {_pct(s['tbill'])} |", "",
            f"* value EGP {s['value']:,.2f}, cash EGP {s['cash']:,.2f} ({s['cash'] / s['value']:.1%}); "
            f"{_pct(s['return_on_capital'])} on the EGP 100,000 started with (entry costs included)",
            f"* maximum drawdown {_pct(s['max_drawdown'])}" + (f", trough {s['trough']}" if s["trough"] else "")
            + (f"; daily volatility {s['daily_volatility']:.2%}" if s["daily_volatility"] else ""),
            f"* costs paid EGP {s['costs']:,.2f}; dividends EGP {s['dividends']:,.2f} net of tax",
            f"* {s['sessions']} sessions marked", "",
            "## Stocks (best to worst by profit in EGP)", "",
            "| stock | entry | latest | return | vs EGX 70 | P&L EGP | contribution | dividends |",
            "|---|---|---|---|---|---|---|---|"]
    for x in a.stocks:
        stale = f" ({x['stale_days']}d old)" if x["stale_days"] else ""
        out.append(f"| {x['ticker']} | {x['entry']:g} ({x['entry_day']}) | {x['latest'] or 'n/a'}{stale} | "
                   f"{_pct(x['return'])} | {_pct(x['vs_egx70'])} | {x['pnl']:+,.0f} | {_pct(x['contribution'])} | "
                   f"{x['dividends']:,.0f} |")
    out += ["", "### EGX disclosures captured since entry (evidence of events, not proof of cause)", ""]
    any_news = False
    for x in a.stocks:
        for d in x["disclosures"]:
            any_news = True
            out.append(f"* {x['ticker']} {str(d['published'])[:16]}: {d['title'][:140]}")
    if not any_news:
        out.append("* none captured for the held stocks")
    out += ["", "## Edge evidence", ""] + [f"* {x}" for x in a.evidence]
    out += ["", "Benchmarks carry no dividends and T-bills no tax; the portfolio pays costs and dividend tax. "
            "A paper record, not a recommendation."]
    return "\n".join(out) + "\n"
