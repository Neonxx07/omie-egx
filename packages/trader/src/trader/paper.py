"""The live paper portfolio: the value screen's top ten, held for real time, after real costs.

OMIE's main purpose is finding undervalued stocks; this measures whether
buying them makes money, with no backtest assumptions (opportunity #4, rules
#5). Every event is written to an append-only, hash-chained ledger as it
happens, and nothing in it is ever rewritten.

**The rules (``RULES``) are frozen.** Their SHA-256 is the ledger's first
line; a run whose rules differ from the ledger's refuses to continue. A new
rule set means a new ledger file, never an edited one.

How a month works:

1. **Formation.** On the first run in a calendar month, the value screen
   (``trader.value``) is taken as of the latest session held, T. The ten
   stocks with the highest earnings yield and **no** value-trap flag are
   selected. The full ranking down to the tenth selection, flagged stocks and
   their flags included, is written with it.
2. **Entry, the next tradable session.** Orders fill at the close of the
   first session after the day the formation was decided (``decided_on``, the
   run's date). The brief comes out after the close, and EGX's stock-info lags
   a session, so T's close and the next one were known before the decision and
   never tradable on it. The portfolio is rebalanced to equal weight (a tenth of its value
   per slot, whole shares), sells first. A selected stock that does not trade
   that session leaves its slot in cash for the month. A stock to be sold that
   does not trade is sold at the first session it does.
3. **Every session**, in order:
   * a **cash dividend** EGX's stock-info shows for a held stock, with a pay
     date after the last one seen, is credited once, net of withholding tax;
   * a **change in listed shares** with a matching price change (a bonus
     issue or split) multiplies the shares held; one without a matching price
     move (a cash capital increase) is recorded and not applied;
   * a **mark**: the portfolio's value at the session's closes (a stock that
     did not trade is valued at its last close, and its age is recorded),
     beside the EGX 30, the EGX 70 EWI and a T-bill account.
4. A **period close** at each rebalance: the month's return against the
   three benchmarks over the same sessions.

**Currency (D8, fixed 2026-12-07).** About ten EGX listings are quoted in US dollars. Their
closes and dividends are converted to pounds at that session's EGX rate (``rates``: CASE30 /
CASE30USD, ``warehouse.currency.egp_per_usd``), at most ``FX_MAX_AGE_DAYS`` old; a dollar
row with no such rate is left out (the stock counts as not traded that session), never
valued as pounds. Ledgers written before the fix get one ``currency_correction`` per dollar
position held: the shares the recorded EGP actually bought at each trade's rate. Cash was
always right; earlier marks stay as written (they left out the dollar's move).

Costs are the owner's broker schedule (``trader.costs.BROKER_2026``) on every
order. Benchmarks are price indices (no dividends) and a gross T-bill yield
(no tax), both said in the report. No ESTHMR input; no order is ever placed.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from trader.costs import BROKER_2026, BROKER_2026_LAW153, CostSchedule, order_cost

#: Cost schedules a ledger may switch to, by their source text (a ``costs_changed`` event names one).
SCHEDULES: dict[str, CostSchedule] = {c.source: c for c in (BROKER_2026, BROKER_2026_LAW153)}
from trader.value import ValueRow

__all__ = ["LEDGER_FILE", "RULES", "RULES_SHA256", "Market", "PaperLedger", "Snapshot", "advance", "fx_on", "market_from_history",
           "report"]

RULES: dict[str, Any] = {
    "name": "value top 10, monthly, equal weight",
    "version": 1,
    "universe": "trader.value.value_screen: P/E > 0, median value traded >= EGP 1m, traded within 30 days",
    "rank": "earnings yield (1 / EGX P/E), highest first",
    "exclude": "any stock carrying a value-trap flag in the screen",
    "slots": 10,
    "weighting": "equal: a tenth of portfolio value per slot, shares and their costs within it, whole shares, rebalanced at every formation",
    "formation": "the first run in each calendar month, from the latest session held (T)",
    "entry": "close of the first session after the day the formation was decided (never a close already known "
             "when it was decided); sells before buys",
    "untraded_selection": "its slot stays in cash until the next formation",
    "untraded_sale": "sold at the close of the first session it trades",
    "min_adjustment": "a continuing position is resized only if the change exceeds 5% of its target",
    "costs": BROKER_2026.source,
    "dividend_tax": 0.10,
    "share_change_applied_if": "listed-shares ratio x price ratio within [0.8, 1.25]",
    "initial_capital_egp": 100_000.0,
    "benchmarks": "EGX 30 (price), EGX 70 EWI (price), T-bills at the CBE/IMF yield (gross)",
}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES, sort_keys=True).encode()).hexdigest()
LEDGER_FILE = Path("paper") / "value_top10_v1.jsonl"
GENESIS = "0" * 64
MIN_SESSION_ROWS = 50          # a trade date with fewer stock-info rows is a straggler, not a market session
MIN_ADJUSTMENT = 0.05
FX_MAX_AGE_DAYS = 5          # a dollar rate older than this (a long holiday at most) is not used
SHARE_CHANGE_TOLERANCE = 0.005


@dataclass(frozen=True)
class Snapshot:
    """One security on one session it traded, from EGX's stock-info."""
    close: float
    listed_shares: float | None = None
    dividend: float | None = None          # last cash dividend per share
    pay_date: date | None = None
    currency: str = "EGP"                  # the quote currency; close and dividend are always in EGP
    native_close: float | None = None      # the close as quoted, for a dollar listing


#: session -> ISIN -> snapshot, only for securities that traded that session.
Market = dict[date, dict[str, Snapshot]]


def fx_on(rates: Mapping[date, float], day: date) -> float | None:
    """EGP per USD for ``day``: that session's, or the latest within ``FX_MAX_AGE_DAYS`` before it."""
    earlier = [d for d in rates if d <= day and (day - d).days <= FX_MAX_AGE_DAYS]
    return rates[max(earlier)] if earlier else None


def market_from_history(path: Path, rates: Mapping[date, float]) -> Market:
    """``silver/stock_info_history`` as a :data:`Market` in EGP; trade dates with few rows are dropped.

    ``rates``: session -> EGP per USD. A dollar-quoted row without a rate is left out.
    """
    import polars as pl

    if not path.exists():
        return {}
    hist = pl.read_parquet(path)
    out: Market = {}
    for r in hist.iter_rows(named=True):
        if r["close"] is None or r["close"] <= 0:
            continue
        usd = "US" in str(r.get("currency") or "").upper()
        fx = fx_on(rates, r["trade_date"]) if usd else 1.0
        if fx is None:
            continue
        div = r["last_cash_dividend"]
        out.setdefault(r["trade_date"], {})[str(r["isin"])] = Snapshot(
            float(r["close"]) * fx, r["listed_shares"], None if div is None else float(div) * fx,
            r["last_dividend_pay_date"], "USD" if usd else "EGP", float(r["close"]) if usd else None)
    return {d: rows for d, rows in out.items() if len(rows) >= MIN_SESSION_ROWS}


def _digest(body: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _encode(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


class PaperLedger:
    """Append-only JSON lines, each holding the SHA-256 of the line before it."""

    def __init__(self, path: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.path, self.clock = path, clock

    def lines(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def verify(self) -> list[str]:
        problems, prev = [], GENESIS
        for n, line in enumerate(self.lines(), 1):
            body = {k: v for k, v in line.items() if k != "hash"}
            if line.get("prev") != prev:
                problems.append(f"line {n}: does not follow line {n - 1} (a line was removed, added or reordered)")
            if _digest(body) != line.get("hash"):
                problems.append(f"line {n}: contents changed after it was written")
            prev = str(line.get("hash"))
        return problems

    def append(self, events: list[dict[str, Any]]) -> None:
        if not events:
            return
        existing = self.lines()
        prev = str(existing[-1]["hash"]) if existing else GENESIS
        now = self.clock().isoformat(timespec="seconds")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            for e in events:
                body = {**_encode(e), "written_at": now, "prev": prev, "seq": len(existing) + 1}
                body["hash"] = prev = _digest(body)
                existing.append(body)
                f.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
        self.path.chmod(0o600)


@dataclass
class _State:
    cash: float = 0.0
    shares: dict[str, float] = field(default_factory=dict)
    tickers: dict[str, str] = field(default_factory=dict)
    coupon_seen: dict[str, str | None] = field(default_factory=dict)
    listed_seen: dict[str, float | None] = field(default_factory=dict)
    to_sell: set[str] = field(default_factory=set)
    last_session: date | None = None
    formations: list[dict[str, Any]] = field(default_factory=list)
    entered: set[str] = field(default_factory=set)        # formation ids already traded
    last_rebalance: dict[str, Any] | None = None          # the mark at the last rebalance
    tbill: float = 1.0
    last_mark: dict[str, Any] | None = None
    costs: CostSchedule = BROKER_2026                       # changed only by a recorded costs_changed event
    fx_fixed: bool = False                                 # a currency_fix event is in the ledger


def _replay(lines: list[dict[str, Any]]) -> _State:
    s = _State()
    for e in lines:
        kind = e["event"]
        if kind == "genesis":
            s.cash = float(e["capital"])
        elif kind == "formation":
            s.formations.append(e)
        elif kind == "trade":
            isin, sign = e["isin"], 1 if e["side"] == "buy" else -1
            if sign > 0 and isin not in s.shares:            # a new position: today's dividend and share count
                s.coupon_seen[isin], s.listed_seen[isin] = e.get("coupon_seen"), e.get("listed_seen")
            s.cash -= sign * float(e["value"]) + float(e["cost"])
            s.shares[isin] = s.shares.get(isin, 0.0) + sign * float(e["shares"])
            s.tickers[isin] = e["ticker"]
            if s.shares[isin] <= 1e-9:
                s.shares.pop(isin)
                s.to_sell.discard(isin)
        elif kind == "pending_sale":
            s.to_sell.add(e["isin"])
        elif kind == "dividend":
            s.cash += float(e["net"])
            s.coupon_seen[e["isin"]] = e["pay_date"]
        elif kind == "share_change":
            s.listed_seen[e["isin"]] = e["listed_shares"]
            if e["applied"]:
                s.shares[e["isin"]] *= float(e["ratio"])
        elif kind == "rebalanced":
            s.entered.add(e["formation"])
        elif kind == "currency_correction":
            s.shares[e["isin"]] = float(e["shares_after"])
        elif kind == "currency_fix":
            s.fx_fixed = True
        elif kind == "costs_changed":
            s.costs = SCHEDULES[e["source"]]
        elif kind == "mark":
            s.last_session = date.fromisoformat(e["session"])
            s.tbill = float(e["tbill"])
            s.last_mark = e
            if e.get("rebalance"):
                s.last_rebalance = e
    return s


def _last_close(market: Market, sessions: list[date], isin: str, day: date) -> tuple[float | None, date | None]:
    k = bisect.bisect_right(sessions, day)
    for d in reversed(sessions[:k]):
        snap = market[d].get(isin)
        if snap is not None:
            return snap.close, d
    return None, None


def _value(state: _State, market: Market, sessions: list[date], day: date) -> tuple[float, dict[str, list[Any]]]:
    held: dict[str, list[Any]] = {}
    total = state.cash
    for isin, n in sorted(state.shares.items()):
        close, seen = _last_close(market, sessions, isin, day)
        if close is None:                   # never value a holding at zero for want of a price
            raise RuntimeError(f"no close held for {isin} on or before {day}")
        price = close
        total += n * price
        held[isin] = [n, price, (day - seen).days if seen else None]
    return total, held


def _rebalance(state: _State, formation: dict[str, Any], market: Market, sessions: list[date], day: date,
               slots: int) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    today = market[day]
    chosen = [x for x in formation["selected"]]
    keep = {x["isin"] for x in chosen}
    value, _ = _value(state, market, sessions, day)
    target = value / slots

    def trade(isin: str, ticker: str, side: str, n: float, price: float) -> None:
        amount = n * price
        cost = order_cost(amount, state.costs)
        snap = today.get(isin)
        events.append({"event": "trade", "formation": formation["id"], "session": day, "isin": isin,
                       "ticker": ticker, "side": side, "shares": n, "price": price, "value": amount, "cost": cost,
                       "coupon_seen": snap.pay_date if snap else None,
                       "listed_seen": snap.listed_shares if snap else None})
        sign = 1 if side == "buy" else -1
        if sign > 0 and isin not in state.shares:
            state.coupon_seen[isin] = _encode(snap.pay_date) if snap and snap.pay_date else None
            state.listed_seen[isin] = snap.listed_shares if snap else None
        state.cash -= sign * amount + cost
        state.shares[isin] = state.shares.get(isin, 0.0) + sign * n
        state.tickers[isin] = ticker
        if state.shares[isin] <= 1e-9:
            state.shares.pop(isin)

    for isin in sorted(set(state.shares) - keep):                        # sells first
        if isin in today:
            trade(isin, state.tickers.get(isin, isin), "sell", state.shares[isin], today[isin].close)
        else:
            state.to_sell.add(isin)
            events.append({"event": "pending_sale", "formation": formation["id"], "session": day, "isin": isin,
                           "reason": "did not trade at the rebalance; sold at the first session it trades"})
    for x in chosen:                                                     # resize, sells before buys
        isin = x["isin"]
        if isin not in today:
            continue
        want = math.floor(target / today[isin].close)
        have = state.shares.get(isin, 0.0)
        if have > want and (have - want) * today[isin].close > MIN_ADJUSTMENT * target:
            trade(isin, x["ticker"], "sell", have - want, today[isin].close)
    for x in chosen:
        isin = x["isin"]
        if isin not in today:
            events.append({"event": "slot_in_cash", "formation": formation["id"], "session": day, "isin": isin,
                           "ticker": x["ticker"], "reason": "did not trade at the entry session"})
            continue
        price = today[isin].close
        have = state.shares.get(isin, 0.0)
        n = math.floor(target / price) - have
        if n <= 0 or (have and n * price <= MIN_ADJUSTMENT * target):
            continue
        # The slot's shares and their costs fit in its tenth, and the portfolio never borrows.
        while n > 0 and ((have + n) * price + order_cost(n * price, state.costs) > target
                         or n * price + order_cost(n * price, state.costs) > state.cash):
            n -= 1
        if n > 0:
            trade(isin, x["ticker"], "buy", n, price)
    events.append({"event": "rebalanced", "formation": formation["id"], "session": day})
    return events


def advance(ledger: PaperLedger, market: Market, *, egx30: dict[date, float], egx70: dict[date, float],
            risk_free: Callable[[date], float], screen: Callable[[], Sequence[ValueRow]],
            inputs: dict[str, str] | None = None, rules: dict[str, Any] = RULES,
            costs: CostSchedule | None = None, costs_words: str = "") -> list[dict[str, Any]]:
    """Bring the ledger up to the latest session held; returns the events written.

    ``screen()`` is called only when a new month's portfolio is formed. ``rules`` is the frozen rule set the
    ledger was started with (v1 by default; ``trader.value_v2.RULES_V2`` for v2): same mechanics, own ledger.

    ``costs``: the schedule trades should use from now on. When it differs from the ledger's, a
    ``costs_changed`` event (with the owner's words) is written before any trade; the frozen rules
    and their hash are untouched and past trades keep their recorded costs.
    """
    rules_sha256 = _rules_sha256(rules)
    problems = ledger.verify()
    if problems:
        raise RuntimeError(f"paper ledger broken: {problems[0]}")
    lines = ledger.lines()
    if lines and lines[0].get("rules_sha256") != rules_sha256:
        raise RuntimeError("the paper portfolio's rules differ from the ledger's: a new rule set needs a new ledger")
    events: list[dict[str, Any]] = []
    if not lines:
        events.append({"event": "genesis", "rules": rules, "rules_sha256": rules_sha256,
                       "capital": rules["initial_capital_egp"]})
    state = _replay(lines + events)
    if costs is not None and costs.source != state.costs.source:
        if costs.source not in SCHEDULES:
            raise ValueError(f"unknown cost schedule: {costs.source}")
        if not costs_words:
            raise ValueError("a cost change needs the owner's words")
        change = {"event": "costs_changed", "source": costs.source, "previous": state.costs.source,
                  "stamp_rate": costs.stamp_rate, "owner_words": costs_words,
                  "applies_from": "the next trade written after this event"}
        events.append(change)
        state.costs = costs
    sessions = sorted(market)
    if not sessions:
        ledger.append(events)
        return events
    if not state.fx_fixed:
        events += _currency_fix(lines, state, market)

    pending = next((f for f in state.formations if f["id"] not in state.entered), None)
    for day in sessions:
        if state.last_session is not None and day <= state.last_session:
            continue
        if pending is None and not state.formations:
            break                                   # nothing is held before the first formation
        if not state.entered and pending is not None and day <= _entry_after(pending):
            continue                                # nor before its first entry
        today = market[day]
        for isin in sorted(state.shares):
            snap = today.get(isin)
            if snap is None:
                continue
            seen = state.listed_seen.get(isin)
            if snap.listed_shares and seen and abs(snap.listed_shares / seen - 1) > SHARE_CHANGE_TOLERANCE:
                ratio = snap.listed_shares / seen
                prev, _ = _last_close(market, sessions, isin, sessions[sessions.index(day) - 1]) \
                    if sessions.index(day) else (None, None)
                price_ratio = snap.close / prev if prev else None
                applied = price_ratio is not None and 0.8 <= ratio * price_ratio <= 1.25
                events.append({"event": "share_change", "session": day, "isin": isin, "listed_shares":
                               snap.listed_shares, "ratio": ratio, "price_ratio": price_ratio, "applied": applied})
                state.listed_seen[isin] = snap.listed_shares
                if applied:
                    state.shares[isin] *= ratio
            pay = _encode(snap.pay_date) if snap.pay_date else None
            if pay and snap.dividend and (state.coupon_seen.get(isin) is None or pay > str(state.coupon_seen[isin])):
                gross = snap.dividend * state.shares[isin]
                tax = gross * float(rules["dividend_tax"])
                events.append({"event": "dividend", "session": day, "isin": isin, "ticker": state.tickers.get(isin),
                               "per_share": snap.dividend, "pay_date": pay, "shares": state.shares[isin],
                               "gross": gross, "tax": tax, "net": gross - tax})
                state.cash += gross - tax
                state.coupon_seen[isin] = pay
        for isin in sorted(state.to_sell & set(today)):
            if isin in state.shares:
                n, price = state.shares[isin], today[isin].close
                cost = order_cost(n * price, state.costs)
                events.append({"event": "trade", "formation": "pending sale", "session": day, "isin": isin,
                               "ticker": state.tickers.get(isin, isin), "side": "sell", "shares": n, "price": price,
                               "value": n * price, "cost": cost})
                state.cash += n * price - cost
                state.shares.pop(isin)
            state.to_sell.discard(isin)

        rebalance = pending is not None and day > _entry_after(pending)
        if state.last_mark is not None:
            prev_day = date.fromisoformat(state.last_mark["session"])
            state.tbill *= (1 + risk_free(prev_day)) ** ((day - prev_day).days / 365)
        if rebalance and pending is not None:
            before, _ = _value(state, market, sessions, day)
            if state.last_rebalance is not None:
                events.append(_period_close(state.last_rebalance, day, before, egx30, egx70, state.tbill))
            events += _rebalance(state, pending, market, sessions, day, int(rules["slots"]))
            state.entered.add(pending["id"])
            pending = None
        value, held = _value(state, market, sessions, day)
        mark = {"event": "mark", "session": day, "value": value, "cash": state.cash, "positions": held,
                "egx30": egx30.get(day), "egx70": egx70.get(day), "tbill": state.tbill, "rebalance": rebalance}
        events.append(mark)
        state.last_mark = _encode(mark)
        state.last_session = day
        if rebalance:
            state.last_rebalance = state.last_mark

    latest = sessions[-1]
    month = latest.strftime("%Y-%m")
    if pending is None and all(f["id"] != month for f in state.formations) \
            and (not state.formations or month > str(state.formations[-1]["id"])):
        events.append(_formation(month, latest, ledger.clock().date(), screen(), inputs or {}, int(rules["slots"])))
    ledger.append(events)
    return events


def _currency_fix(lines: list[dict[str, Any]], state: _State, market: Market) -> list[dict[str, Any]]:
    """D8 correction, once per ledger: a dollar position's shares as the recorded EGP bought them.

    Before the fix a dollar close was taken as pounds, so a buy of EGP x recorded x / (USD price)
    shares. The real count is that divided by the trade session's rate; share changes apply as
    recorded. Nothing is written (and the fix is retried next run) if any trade's rate is missing.
    """
    out: list[dict[str, Any]] = []
    for isin in sorted(state.shares):
        snaps = [market[d][isin] for d in sorted(market) if isin in market[d]]
        if not snaps or snaps[-1].currency != "USD":
            continue
        real = 0.0
        for e in lines:
            if e.get("isin") != isin:
                continue
            if e["event"] == "trade":
                snap = market.get(date.fromisoformat(str(e["session"])), {}).get(isin)
                if snap is None or not snap.native_close:
                    return []
                fx = snap.close / snap.native_close
                real += (1 if e["side"] == "buy" else -1) * float(e["shares"]) / fx
                real = 0.0 if real <= 1e-9 else real
            elif e["event"] == "share_change" and e["applied"]:
                real *= float(e["ratio"])
        out.append({"event": "currency_correction", "session": state.last_session, "isin": isin,
                    "ticker": state.tickers.get(isin), "shares_before": state.shares[isin], "shares_after": real,
                    "reason": "D8: dollar closes were taken as pounds; shares re-counted at each trade's EGP/USD rate"})
        state.shares[isin] = real
    out.append({"event": "currency_fix", "applies_from": "the next session marked",
                "rule": f"dollar closes and dividends in EGP at the session's EGX rate, at most {FX_MAX_AGE_DAYS} days old"})
    state.fx_fixed = True
    return out


def _entry_after(formation: dict[str, Any]) -> date:
    """The last session whose close was known when the formation was decided."""
    return max(date.fromisoformat(str(formation["data_date"])), date.fromisoformat(str(formation["decided_on"])))


def _rules_sha256(rules: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()


def _formation(month: str, data_date: date, decided_on: date, rows: Sequence[ValueRow],
               inputs: dict[str, str], slots: int = 10) -> dict[str, Any]:
    ranking: list[dict[str, Any]] = []
    selected: list[dict[str, Any]] = []
    for k, r in enumerate(rows, 1):
        if len(selected) == slots:
            break
        entry = {"rank": k, "isin": r.isin, "ticker": r.ticker, "sector": r.sector, "pe": r.pe,
                 "earnings_yield": r.earnings_yield, "close": r.close, "trade_date": r.trade_date,
                 "flags": list(r.flags)}
        if r.notes:                                  # v2 only: v1's formations are written exactly as before
            entry["notes"] = list(r.notes)
        ranking.append(entry)
        if not r.flags:
            selected.append(entry)
    return {"event": "formation", "id": month, "data_date": data_date, "decided_on": decided_on,
            "screened": len(rows),
            "selected": selected, "ranking": ranking, "inputs": inputs}


def _ret(a: float | None, b: float | None) -> float | None:
    return b / a - 1 if a and b else None


def _period_close(start: dict[str, Any], day: date, value: float, egx30: dict[date, float],
                  egx70: dict[date, float], tbill: float) -> dict[str, Any]:
    return {"event": "period_close", "from": start["session"], "to": day,
            "portfolio": value / float(start["value"]) - 1,
            "egx30": _ret(start.get("egx30"), egx30.get(day)), "egx70": _ret(start.get("egx70"), egx70.get(day)),
            "tbill": tbill / float(start["tbill"]) - 1}


def report(ledger: PaperLedger, rules: dict[str, Any] = RULES) -> list[str]:
    """The portfolio's record, in plain lines: since inception, each closed month, and what it holds."""
    lines = ledger.lines()
    problems = ledger.verify()
    out = [f"PAPER LEDGER BROKEN: {problems[0]}"] if problems else []
    marks = [e for e in lines if e["event"] == "mark"]
    forms = [e for e in lines if e["event"] == "formation"]
    if not marks:
        if forms:
            f = forms[-1]
            out.append(f"Paper portfolio ({rules['name']}): formed {f['id']} from {f['data_date']}; buys at the next "
                       f"session's close: " + ", ".join(x["ticker"] for x in f["selected"]))
        else:
            out.append("Paper portfolio: not started")
        return out
    first: dict[str, Any] = next(m for m in marks if m["rebalance"])
    last = marks[-1]

    def since(key: str) -> str:
        base = next((m for m in marks if m.get(key)), None)
        r = _ret(base.get(key), last.get(key)) if base else None
        if base is None or r is None:
            return "n/a"
        return f"{r:+.1%}" + ("" if base is first else f" (since {base['session']})")

    trades = [e for e in lines if e["event"] == "trade"]
    divs = [e for e in lines if e["event"] == "dividend"]
    out.append(f"Paper portfolio ({rules['name']}), started {first['session']} with EGP "
               f"{rules['initial_capital_egp']:,.0f}; now EGP {last['value']:,.0f} on {last['session']}:")
    out.append(f"  portfolio {last['value'] / first['value'] - 1:+.1%} after costs | EGX 30 {since('egx30')} | "
               f"EGX 70 EWI {since('egx70')} | T-bills {last['tbill'] / first['tbill'] - 1:+.1%}")
    out.append(f"  costs paid EGP {sum(float(t['cost']) for t in trades):,.0f} on {len(trades)} orders; dividends "
               f"EGP {sum(float(d['net']) for d in divs):,.0f} net of tax")
    def fmt(r: float | None) -> str:
        return "n/a" if r is None else f"{r:+.1%}"

    for p in (e for e in lines if e["event"] == "period_close"):
        out.append(f"  {p['from']} → {p['to']}: portfolio {fmt(p['portfolio'])}, EGX 30 {fmt(p['egx30'])}, "
                   f"EGX 70 {fmt(p['egx70'])}, T-bills {fmt(p['tbill'])}")
    tickers = {t["isin"]: t["ticker"] for t in trades}
    held = sorted(last["positions"].items(), key=lambda kv: -kv[1][0] * kv[1][1])
    out.append("  holds: " + ", ".join(
        f"{tickers.get(i, i)} {n * p / last['value']:.0%}" + (f" (last traded {age}d ago)" if age else "")
        for i, (n, p, age) in held) + f"; cash {last['cash'] / last['value']:.0%}")
    out.append("  Benchmarks are price indices (no dividends) and gross T-bill yields; the portfolio is after "
               "broker costs and 10% dividend tax. A paper record, not a recommendation.")
    return out
