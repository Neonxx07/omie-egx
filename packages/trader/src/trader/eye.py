"""The Eye: one daily brief over OMIE's own data — what matters, with its evidence.

Built from the private warehouse only (daily EGX captures, price history,
quarantine, the macro store) — never ESTHMR (ADR 0048 §5). Every number names
its basis; every gap is stated. The bottom line is computed by rule from the
sections above it, never written freehand:

* the **regime** decides whether being in stocks at all has beaten cash
  historically (``trader.regime``);
* the **scanner** lists stock signals that survive false-discovery control;
* the **yardstick** is the owner's risk-free rate, so "a good month" always
  means "better than cash";
* the **prediction journal** (ADR 0049) is verified, scored and extended on
  every run, and its live record overrules the scanner's backtest;
* every actionable signal arrives **pre-checked** against the owner's rules
  (``trader.check``), so no command has to be run by hand.
"""

from __future__ import annotations

import bisect

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

from trader.check import TradeCheck, check_trade
from trader.data import INPUTS, _tiers, load_market
from trader.forecast import load_or_freeze
from trader.holdings import TREND_WINDOW, Portfolio, load_portfolio
from trader.journal import (
    JOURNAL_FILE, FamilyRecord, Journal, Outcome, forecast_predictions, govern, regime_predictions, series_lookup,
    signal_predictions,
)
from trader.regime import RegimeRecord, RegimeState, backtest, regime_state
from trader.scan import ScanResult, scan
from trader.signals import MIN_OCCURRENCES, Direction, SignalStatus

__all__ = ["Brief", "OwnerSettings", "build_brief", "load_owner_settings", "render"]

SETTINGS_FILE = Path("reference") / "owner_settings.json"


@dataclass(frozen=True)
class OwnerSettings:
    risk_free_annual: float
    risk_free_source: str


def load_owner_settings(root: Path) -> OwnerSettings:
    path = root / SETTINGS_FILE
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"risk_free_annual": 0.19, "risk_free_source":
                                    "CBE overnight deposit rate 19.00% in force since 2026-02-15 — "
                                    "update this file when it changes"}, indent=1), encoding="utf-8")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return OwnerSettings(float(raw["risk_free_annual"]), str(raw["risk_free_source"]))


@dataclass
class Brief:
    as_of: date | None
    settings: OwnerSettings
    regime: RegimeState | None
    record: RegimeRecord | None
    index_gap: str | None
    breadth: dict[str, int]
    market_value: float | None
    flows: dict[str, float]
    unusual_volume: list[tuple[str, float]]
    signals: list[ScanResult]
    disclosures: list[dict[str, str]]
    notes: list[str] = field(default_factory=list)
    portfolio: Portfolio | None = None
    journal_problems: list[str] = field(default_factory=list)
    journal_new: int = 0
    journal_scored: list[Outcome] = field(default_factory=list)
    families: dict[str, FamilyRecord] = field(default_factory=dict)
    checks: list[TradeCheck] = field(default_factory=list)

    @property
    def bottom_line(self) -> list[str]:
        monthly = (1 + self.settings.risk_free_annual) ** (1 / 12) - 1
        lines = [f"PREDICTION JOURNAL BROKEN — {len(self.journal_problems)} problem(s); its record cannot be "
                 "trusted until explained (see the journal section)."] if self.journal_problems else []
        lines += [f"Cash yardstick: {self.settings.risk_free_annual:.1%} a year ≈ {monthly:.2%} a month, no risk "
                 f"({self.settings.risk_free_source})."]
        if self.regime and self.record:
            r = self.record
            lines.append(
                f"Market regime: {self.regime.consensus}. Historically ({r.start.year}–{r.end.year}) the "
                f"{r.window}-day trend rule made {r.trend_per_year:.1%} a year vs {r.buy_hold_per_year:.1%} "
                f"buy-and-hold and {r.cash_per_year:.1%} cash (worst fall {r.trend_max_drawdown:.0%} vs "
                f"{r.buy_hold_max_drawdown:.0%}).")
            if self.regime.consensus == "IN CASH":
                lines.append("Signal: the trend rule says hold cash, not the index, until EGX 30 closes back "
                             "above its averages.")
            elif self.regime.consensus == "IN THE MARKET":
                lines.append("Signal: the trend rule says be in the market (index exposure).")
            else:
                lines.append("Signal: the trend rules disagree — no clear regime signal.")
            lines.append(_switch_line(self.regime, self.record.window, self.portfolio))
        actionable = [s for s in self.signals if s.signal.status is SignalStatus.ACTIONABLE]
        lines.append(f"Stock signals that survive the luck test today: {len(actionable)}"
                     + ("." if not actionable else ": " + ", ".join(
                         f"{s.signal.direction.value} {s.signal.ticker} ({s.signal.setup})" for s in actionable)))
        for c in self.checks:
            lines.append(f"Pre-checked: {c.side.value} {c.shares:,} {c.ticker} at {c.price:,.2f} — {c.verdict}"
                         + ("" if c.verdict == "PASS" else ": " + "; ".join(
                             x.detail for x in c.checks if x.level == "block")) + ".")
        if self.portfolio:
            lines += _portfolio_lines(self.portfolio)
        lines.append(_journal_line(self))
        lines.append("None of this is certain; every figure above is history, not a forecast.")
        return lines


def _journal_line(b: Brief) -> str:
    fams = b.families.values()
    scored, opened = sum(f.scored for f in fams), sum(f.open for f in fams)
    verdicts = [f"{f.family} {f.verdict}" for f in fams if f.verdict != "learning"]
    return (f"Prediction journal: {b.journal_new} new prediction(s) written today, {len(b.journal_scored)} scored "
            f"today; {scored} scored in all, {opened} waiting for their outcome. "
            + ("Live verdicts: " + ", ".join(verdicts) + "." if verdicts else
               f"No family has the {MIN_OCCURRENCES} scored predictions a live verdict needs yet."))


def _switch_line(g: RegimeState, window: int, p: Portfolio | None) -> str:
    """The one rule on record, as the owner follows it: an EGX 30 index fund or a money-market fund."""
    index = (p.index_fund if p and p.index_fund else "your EGX 30 index fund")
    cash = (p.cash_fund if p and p.cash_fund else "a money-market fund")
    inside, avg = g.in_market[window], g.averages[window]
    first, sessions = g.since[window]
    hold, other = (index, cash) if inside else (cash, index)
    if sessions == 1:
        return (f"Your switch ({window}-day rule): EGX 30 crossed its {window}-day average today — the rule "
                f"moves to {hold}, out of {other}, at the next session.")
    return (f"Your switch ({window}-day rule): hold {hold}, not {other} — unchanged since {first} "
            f"({sessions} sessions). It changes when EGX 30 closes {'below' if inside else 'above'} its "
            f"{window}-day average, now {avg:,.0f} ({avg / g.close - 1:+.1%} from today's close). "
            "Fund buy and sell fees are not in the record; check them on the fund page.")


def _portfolio_lines(p: Portfolio) -> list[str]:
    cost = sum(h.units * h.cost for h in p.holdings)
    gain = sum(h.gain for h in p.holdings)
    mix = ", ".join(f"{share:.0%} {what}" for what, share in sorted(p.exposure().items(), key=lambda x: -x[1]))
    market = sum(v for k, v in p.exposure().items() if k in ("shares", "equity funds"))
    lines = [f"Your portfolio: EGP {p.total:,.0f} — {mix}; {market:.0%} moves with the stock market. "
             f"{gain:+,.0f} EGP ({gain / cost:+.1%}) on what you paid"
             + (f" (not counting the dividends {', '.join(h.ticker for h in p.holdings if h.pays_out)} paid to "
                "your wallet). " if any(h.pays_out for h in p.holdings) else ". ")
             + f"At 1% risk a trade, a new trade should risk at most EGP {p.limits.max_loss_fraction * p.total:,.0f}."]
    over = p.over_cap()
    if over:
        lines.append(f"Above your {p.limits.position_cap_fraction:.0%} one-position cap: " + ", ".join(
            f"{h.ticker} ({h.value / p.total:.0%})" for h in over) + ".")
    stocks = [h for h in p.holdings if h.kind == "stock"]
    blind = [h for h in stocks if h.above_trend is None]
    below = [h.ticker for h in stocks if h.above_trend is False]
    if below:
        lines.append("Your stocks below their own 200-day average: " + ", ".join(below) + ".")
    if stocks:
        from trader.costs import round_trip_fraction
        typical = median(h.value for h in stocks)
        lines.append(f"Fees: buying and selling a stock position of EGP {typical:,.0f} (your median) costs about "
                     f"{round_trip_fraction(typical):.2%}; at EGP 5,000 it is {round_trip_fraction(5000):.2%}.")
    if blind:
        lines.append(f"OMIE cannot yet judge the trend of {len(blind)} of your {len(stocks)} stocks: " + ", ".join(
            f"{h.ticker} (no price history yet)" if h.sessions_held <= 1 else
            f"{h.ticker} ({h.sessions_held} of the {TREND_WINDOW} sessions needed)" for h in blind) + ".")
    return lines


def _index_series(root: Path) -> tuple[list[date], np.ndarray, str | None]:
    import polars as pl

    hist = (pl.read_parquet(root / "silver" / "index_daily" / "index_daily.parquet")
            .filter(pl.col("index_name") == "CASE30").sort("trade_date"))
    days: list[date] = hist["trade_date"].to_list()
    close = [float(x) for x in hist["close"].to_list()]
    live: dict[date, float] = {}
    for path in sorted((root / "raw" / "daily").glob("*/index-data.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))["data"]["liveIndex"]
            day = date.fromisoformat(str(data["indexDay"])[:10])
            live[day] = float(data["indexClose"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    after = sorted(d for d in live if d > days[-1])
    gap = None
    if after and (after[0] - days[-1]).days > 5:
        gap = f"no EGX 30 closes held between {days[-1]} and {after[0]}; averages use the closes held"
    for d in after:
        days.append(d)
        close.append(live[d])
    return days, np.asarray(close), gap


def _risk_free(root: Path, settings: OwnerSettings) -> Callable[[date], float]:
    import duckdb

    store = root.parent / "omie_egx.duckdb"
    monthly: dict[str, float] = {}
    if store.exists():
        with duckdb.connect(str(store), read_only=True) as con:
            monthly = {m: v / 100 for m, v in con.sql(
                "select strftime(effective_date, '%Y-%m'), value from macro_observations "
                "where series_id = 'EGY_TBILL_YIELD'").fetchall()}
    auctions = tbill_auctions(root)
    days = sorted(auctions)

    def rate(d: date) -> float:
        month = d.strftime("%Y-%m")
        if month in monthly:
            return monthly[month]
        k = bisect.bisect_right(days, d)
        return auctions[days[k - 1]] if k else settings.risk_free_annual
    return rate


#: Weekly 3-month (91-day) T-bill auction yields from CBE's results: recorded by hand to 2026-11-03, appended
#: since by tools/omie_tbill_refresh.py from Afronomics' free CSV (CBE's site refuses automated reads). They carry the T-bill benchmark after the IMF monthly series ends (August 2025): the
#: deposit rate understated it by about five points (25.0% at the 2026-11-03 auction vs a 20% deposit rate).
TBILL_FILE = Path("reference") / "tbill_91d.csv"


def tbill_auctions(root: Path) -> dict[date, float]:
    path = root / TBILL_FILE
    if not path.exists():
        return {}
    import csv

    with path.open(encoding="utf-8") as f:
        return {date.fromisoformat(r["auction_date"]): float(r["yield_pct"]) / 100 for r in csv.DictReader(f)}


def _latest(root: Path, name: str) -> tuple[str | None, Any]:
    captures = sorted((root / "raw" / "daily").glob(f"*/{name}.json"))
    if not captures:
        return None, None
    try:
        return captures[-1].parent.name, json.loads(captures[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None


def _market_watch_volumes(root: Path) -> dict[str, list[tuple[str, float, str]]]:
    by_isin: dict[str, dict[str, tuple[float, str]]] = {}
    for path in sorted((root / "raw" / "daily").glob("*/market-watch.json")):
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))["data"]["data"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for r in rows:
            session = str(r.get("writeTime") or "")[:8]
            if session:
                by_isin.setdefault(str(r["isin"]), {})[session] = (
                    float(r.get("volume") or 0), str(r.get("reuters") or r["isin"]).removesuffix(".CA"))
    return {isin: [(s, v, t) for s, (v, t) in sorted(sessions.items())] for isin, sessions in by_isin.items()}


def build_brief(root: Path, *, disclosures: list[dict[str, str]] | None = None) -> Brief:
    settings = load_owner_settings(root)
    notes: list[str] = []
    days, close, gap = _index_series(root)
    regime = regime_state(days, close) if len(close) > 250 else None
    record = backtest(days, close, _risk_free(root, settings), start=date(2005, 1, 1)) if regime else None

    _, mw = _latest(root, "market-watch")
    breadth = {"rose": 0, "fell": 0, "unchanged": 0}
    for r in (mw or {}).get("data", {}).get("data", []) if mw else []:
        ch = r.get("chgPer")
        if isinstance(ch, (int, float)):
            breadth["rose" if ch > 0 else "fell" if ch < 0 else "unchanged"] += 1
    _, ms = _latest(root, "market-summaries")
    value = None
    for rec in ((ms or {}).get("data") or {}).get("records", []) if ms else []:
        if rec.get("identifier") == "Main Market":
            value = float(rec.get("totalValue") or 0)
    _, inv = _latest(root, "investor-statistics")
    stats = ((inv or {}).get("data") or {}).get("invsetorsStatistics") or {}
    flows: dict[str, float] = {}
    for label, buy, sell in (("Egyptians", "buyEg", "sellEg"), ("foreigners", "buyF", "sellF")):
        if isinstance(stats.get(buy), (int, float)) and isinstance(stats.get(sell), (int, float)):
            flows[label] = float(stats[buy]) - float(stats[sell])          # net = bought − sold
    if flows:
        notes.append("Net flows are bought minus sold, from EGX's combined figure for shares, T-bills "
                     "and bonds together — not shares alone.")

    unusual: list[tuple[str, float]] = []
    for isin, seq in _market_watch_volumes(root).items():
        if len(seq) >= 11:
            *past, (_, today, ticker) = seq
            base = median(v for _, v, _ in past[-20:])
            if base > 0 and today >= 2 * base:
                unusual.append((ticker, today / base))
    unusual.sort(key=lambda x: -x[1])

    market = load_market(root)
    rf = _risk_free(root, settings)
    journal = Journal(root / JOURNAL_FILE)
    problems = journal.verify()
    scored = journal.score(series_lookup(market, (days, close)), rf)
    signals = govern(scan(market), journal.families())
    calibrations = load_or_freeze(root / "research" / "forecast_calibration.json",
                                  [(s.dates, s.close, s.quarantined) for s in market if s.inputs == INPUTS])
    new = journal.record(signal_predictions(signals) + (regime_predictions(days, close, rf) if regime else [])
                         + forecast_predictions(market, calibrations))
    portfolio = load_portfolio(root, market, signals)
    as_of = regime.as_of if regime else None
    return Brief(as_of, settings, regime, record, gap, breadth, value, flows, unusual[:15], signals,
                 disclosures or [], notes, portfolio, problems, len(new), scored, journal.families(),
                 _pre_checks(root, market, signals, portfolio, regime, settings))


def _pre_checks(root: Path, market: list[Any], signals: list[ScanResult], portfolio: Portfolio | None,
                regime: RegimeState | None, settings: OwnerSettings) -> list[TradeCheck]:
    """Every actionable BUY, and every actionable SELL of a stock the owner holds, checked by rule."""
    if portfolio is None:
        return []
    held = {h.ticker for h in portfolio.holdings}
    by_isin = {s.isin: s for s in market}
    tiers = _tiers(root)[0]
    out = []
    for r in signals:
        sig = r.signal
        if sig.status is not SignalStatus.ACTIONABLE or (sig.direction is Direction.SELL and sig.ticker not in held):
            continue
        price = float(by_isin[sig.isin].close[-1])
        out.append(check_trade(sig.ticker, sig.direction, price, portfolio, series=by_isin[sig.isin],
                               regime=regime, signals=signals, tier=tiers.get(sig.isin),
                               yardstick_annual=settings.risk_free_annual))
    return out


def render(brief: Brief) -> str:
    out = [f"# OMIE Eye — {brief.as_of}", "", "## Bottom line", *[f"- {x}" for x in brief.bottom_line], ""]
    if brief.regime:
        g = brief.regime
        out += ["## Market regime (EGX 30)",
                f"- Close {g.close:,.2f} · {g.drawdown_from_high:+.1%} from its 1-year high · "
                f"5 sessions {g.change_5:+.1%} · 20 sessions {g.change_20:+.1%}" if g.change_5 is not None
                and g.change_20 is not None else f"- Close {g.close:,.2f}"]
        out += [f"- {w}-day average {a:,.2f}: {'above → in the market' if g.in_market[w] else 'below → cash'}"
                for w, a in g.averages.items()]
        if brief.index_gap:
            out.append(f"- Data gap: {brief.index_gap}.")
        out.append("")
    out += ["## Market today",
            f"- Breadth: {brief.breadth['rose']} rose · {brief.breadth['fell']} fell · "
            f"{brief.breadth['unchanged']} unchanged"]
    if brief.market_value is not None:
        out.append(f"- Value traded, main market: EGP {brief.market_value / 1e9:,.2f}bn")
    if brief.flows:
        out.append("- Net flows (bought − sold, all instruments): " + " · ".join(
            f"{who} EGP {v / 1e9:+,.2f}bn" for who, v in brief.flows.items()))
    if brief.unusual_volume:
        out.append("- Unusual volume (≥2× own median): " + ", ".join(f"{t} {x:.1f}×" for t, x in brief.unusual_volume))
    out += ["", "## Stock signals (scanner, luck-adjusted)"]
    for status in (SignalStatus.ACTIONABLE, SignalStatus.NO_EDGE, SignalStatus.INSUFFICIENT_EVIDENCE):
        group = [s for s in brief.signals if s.signal.status is status]
        out.append(f"- {status.value}: {len(group)}")
        for s in group[:5] if status is not SignalStatus.INSUFFICIENT_EVIDENCE else []:
            out.append(f"  - {s.signal.headline}")
    if brief.portfolio:
        p = brief.portfolio
        out += ["", f"## Your holdings ({p.source})",
                "| | units | paid | price | value | gain | weight | own trend (200d) | 20 sessions | signals |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for h in sorted(p.holdings, key=lambda x: -x.value):
            trend = ("n/a (fund)" if h.kind == "fund" else f"not enough history ({h.sessions_held} sessions)"
                     if h.above_trend is None else "above" if h.above_trend else "below")
            out.append(f"| {h.ticker} | {h.units:,.0f} | {h.cost:,.2f} | {h.price:,.2f} | {h.value:,.0f} | "
                       f"{h.gain:+,.0f} ({h.gain_pct:+.0%}){' + dividends paid out' if h.pays_out else ''} | {h.value / p.total:.0%} | {trend} | "
                       f"{'' if h.change_20 is None else f'{h.change_20:+.1%}'} | {'; '.join(h.signals)} |")
        out.append(f"| cash | | | | {p.cash:,.0f} | | {p.cash / p.total:.0%} | | | |")
        out.append("- Stock prices are OMIE's EGX closes; fund prices are the ones you entered "
                   f"({p.as_of}) — update `egx_data/reference/holdings.json` when you trade or the funds move.")
    out += ["", "## Prediction journal (live record, ADR 0049)"]
    if brief.journal_problems:
        out += [f"- **{x}**" for x in brief.journal_problems]
    out += ["- Written before the outcome, scored once when it arrives, chained so no line can be changed "
            "unseen. A family needs 30 scored predictions for a live verdict; the verdict then overrules the "
            "backtest.",
            "| family | scored | hit rate | OMIE claimed | base rate | skill vs base | verdict | waiting | void |",
            "|---|---|---|---|---|---|---|---|---|"]
    for f in sorted(brief.families.values(), key=lambda x: x.family):
        out.append(f"| {f.family} | {f.scored} | {'' if f.hit_rate is None else f'{f.hit_rate:.0%}'} | "
                   f"{f'{f.claimed:.0%}' if f.scored else ''} | {f'{f.base:.0%}' if f.scored else ''} | "
                   f"{'' if f.skill is None else f'{f.skill:+.2f}'} | "
                   f"{f.verdict} | {f.open} | {f.void} |")
    for o in brief.journal_scored:
        out.append(f"- Scored today: {o.family} {o.subject} → " + (f"void ({o.void})" if o.hit is None else
                   f"{'hit' if o.hit else 'miss'} ({o.result:+.1%} beyond the hurdle, {o.outcome_date})"))
    if brief.checks:
        out += ["", "## Pre-checked trades (your rules, applied automatically)"]
        for c in brief.checks:
            out.append(f"- **{c.verdict}** {c.side.value} {c.shares:,} {c.ticker} at {c.price:,.2f}")
            out += [f"  - {x.level.upper()} {x.name}: {x.detail}" for x in c.checks]
    if brief.disclosures:
        out += ["", "## Disclosures"] + [f"- {d['when']} · {d['type']} · {d['title']}" for d in brief.disclosures]
    if brief.notes:
        out += ["", "## Notes"] + [f"- {n}" for n in brief.notes]
    return "\n".join(out) + "\n"
