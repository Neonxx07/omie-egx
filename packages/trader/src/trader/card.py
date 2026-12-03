"""Write one plain card per stock: fixed words, fixed rules, no model in the loop.

Why this exists: C4 of the card engine (roadmap §11a rules 11, 12, 13, 15, 18, 19, 24, 25).
A card is text only: the chance, the targets and the action all come from the counted rows
(``trader.case_count``), and every sentence is a fixed template so no number can drift.
It is pure: the caller passes today's stock and its matched evidence in; nothing is read.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import polars as pl

__all__ = [
    "BUY_CHANCE",
    "LIVE_CALLS_NEEDED",
    "MAX_SHARE_OF_VALUE_TRADED",
    "MIN_CASES",
    "NAMES",
    "SLOT",
    "WATCH_CHANCE",
    "Card",
    "Evidence",
    "Stock",
    "action",
    "calibration_line",
    "cost_line",
    "evidence_from",
    "make_card",
    "no_signal",
    "not_enough",
    "pick",
]

BUY_CHANCE = 0.60
WATCH_CHANCE = 0.55
LIVE_CALLS_NEEDED = 30
MAX_SHARE_OF_VALUE_TRADED = 0.01
MIN_CASES = 30
SLOT = 0.10                       # "one slot (10% of your money)"

#: The registered type ids and their card names, in registration order (cards_prereg §3).
NAMES: dict[str, str] = {
    "R1": "Cheap and improving",
    "R2": "Cheap turnaround",
    "R3": "Cheap pullback in an uptrend",
    "R4": "Volume breakout",
    "R5": "Growing in an uptrend",
    "F1": "Expensive and weakening",
    "F2": "Turned to loss, falling",
    "F3": "Expensive and overstretched",
    "F4": "Cheap but collapsing",
    "F5": "Speculative spike",
    "D1": "Bullish RSI divergence",
    "D2": "Bearish RSI divergence",
    "U1": "Momentum turning up",
}

#: The one action that spends money, so the liquidity rule and the sell target can spot it.
BUY_ACTION = f"Can buy: one slot ({SLOT:.0%} of your money)."

_SESSIONS_PER_WEEK = 5


@dataclass(frozen=True)
class Stock:
    """Today's facts about one stock: what the card says and what an order would cost."""

    ticker: str
    close: float
    day: date
    held: bool
    round_trip: float              # fraction, e.g. 0.0075
    median_value_traded: float     # EGP, last 20 sessions
    order_egp: float               # the order the owner would place


@dataclass(frozen=True)
class Evidence:
    """One type's chosen-window row (from the count table), as the card needs it."""

    type_id: str
    expects: str
    window: int
    status: str
    shown: float
    usual: float
    hits: int
    episodes: int
    months: int
    median_end: float
    q25_end: float
    q75_end: float
    median_peak_hits: float | None


@dataclass(frozen=True)
class Card:
    """One finished card: the numbers, the action, and the exact lines the owner reads."""

    ticker: str
    day: date
    type_id: str
    expects: str
    shown: float
    usual: float
    target: float
    low: float
    high: float
    sell_target: float | None
    action: str
    lines: tuple[str, ...]


# ---------------------------------------------------------------- reading the tables


def _row(table: pl.DataFrame, type_id: str, window: int, period: str) -> Mapping[str, Any] | None:
    part = table.filter(
        (pl.col("type") == type_id)
        & (pl.col("window") == window)
        & (pl.col("period") == period)
    )
    rows = part.rows(named=True)
    return rows[0] if rows else None


def _num(row: Mapping[str, Any] | None, key: str) -> float | None:
    if row is None:
        return None
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _int(row: Mapping[str, Any] | None, key: str) -> int | None:
    value = _num(row, key)
    return None if value is None else int(value)


def _text(row: Mapping[str, Any] | None, key: str) -> str | None:
    if row is None:
        return None
    value = row.get(key)
    return value if isinstance(value, str) else None


def evidence_from(table: pl.DataFrame, verdict: pl.DataFrame, type_id: str) -> Evidence | None:
    """One type's evidence, or None: only a type that passes its check earns a card.

    The count row is the chosen window's latest period, so a card never quotes an old
    build-period chance as if it were today's.
    """
    rows = verdict.filter(pl.col("type") == type_id).rows(named=True)
    if not rows or rows[0].get("status") != "passes":
        return None
    found = rows[0]
    window = _int(found, "window")
    expects = _text(found, "expects")
    shown = _num(found, "shown")
    if window is None or expects is None or shown is None:
        return None

    count = _row(table, type_id, window, "final")
    if count is None:
        count = _row(table, type_id, window, "check")
    if count is None:
        return None

    usual = _num(count, "usual")
    hits = _int(count, "hits")
    episodes = _int(count, "episodes")
    months = _int(count, "months")
    median_end = _num(count, "median_end")
    q25_end = _num(count, "q25_end")
    q75_end = _num(count, "q75_end")
    if (usual is None or hits is None or episodes is None or months is None
            or median_end is None or q25_end is None or q75_end is None):
        return None
    return Evidence(
        type_id=type_id,
        expects=expects,
        window=window,
        status="passes",
        shown=shown,
        usual=usual,
        hits=hits,
        episodes=episodes,
        months=months,
        median_end=median_end,
        q25_end=q25_end,
        q75_end=q75_end,
        median_peak_hits=_num(count, "median_peak_hits"),
    )


# ---------------------------------------------------------------- fixed words


def action(expects: str, shown: float, *, market: str) -> str | None:
    """Rules 15 and 18: the one action a shown chance earns, in words fixed now."""
    if expects == "fall":
        if shown >= BUY_CHANCE:
            return "Don't buy. If you hold it, sell half."
        if shown >= WATCH_CHANCE:
            return "Don't add."
        return None
    if expects == "rise":
        if shown >= BUY_CHANCE:
            return "Watch only." if market == "tbills" else BUY_ACTION
        if shown >= WATCH_CHANCE:
            return "Watch only." if market == "tbills" else "Watch."
        return None
    raise ValueError(f"expects must be 'rise' or 'fall', not {expects!r}")


def cost_line(stock: Stock) -> str:
    """Rule 25: what the round trip costs, and whether the order is too big for the stock."""
    line = f"Cost to buy and sell ≈ {stock.round_trip:.2%} on {stock.order_egp:,.0f} EGP. "
    if stock.order_egp <= MAX_SHARE_OF_VALUE_TRADED * stock.median_value_traded:
        return line + "Easy to trade."
    return line + "Hard to trade: the order is large for this stock."


def calibration_line(live_calls: int, live_hits: int) -> str:
    """Rule 11: below 30 scored live calls the card says so instead of claiming a record."""
    if live_calls < LIVE_CALLS_NEEDED:
        return f"New signal: history only, {live_calls} live calls scored."
    return f"Live record: {live_hits} of {live_calls} calls came true."


def no_signal(ticker: str) -> str:
    """Rule 24: the exact sentence for a day with nothing unusual."""
    return f"No clear signal. Nothing unusual in {ticker} today."


def not_enough(cases: int) -> str:
    """Rule 24: fewer than 30 past cases is never a chance."""
    return f"Not enough evidence: only {cases} similar past cases ({MIN_CASES} needed)."


# ---------------------------------------------------------------- the card


def make_card(
    stock: Stock,
    ev: Evidence,
    *,
    market: str,
    live_calls: int,
    live_hits: int,
    reasons: Sequence[str] = (),
) -> Card | None:
    """Rule 13's prices plus rule 15's action, or None when there is nothing to act on."""
    said = action(ev.expects, ev.shown, market=market)
    if said is None:
        return None
    buy = said == BUY_ACTION
    too_big = stock.order_egp > MAX_SHARE_OF_VALUE_TRADED * stock.median_value_traded
    if buy and too_big:
        return None                     # rule 25: a buy card the market cannot absorb is hidden

    target = stock.close * (1.0 + ev.median_end)
    low = stock.close * (1.0 + ev.q25_end)
    high = stock.close * (1.0 + ev.q75_end)
    sell_target: float | None = None
    if buy and ev.expects == "rise" and ev.median_peak_hits is not None:
        sell_target = stock.close * (1.0 + ev.median_peak_hits)

    weeks = ev.window // _SESSIONS_PER_WEEK
    direction = "rise" if ev.expects == "rise" else "fall"
    held_fall = stock.held and ev.expects == "fall"
    # Rule 19, holder wording: the holder's half of the fall action, without "don't buy".
    holder_words = {"Don't buy. If you hold it, sell half.": "Sell half."}
    told = f"You hold it. {holder_words.get(said, said)}" if held_fall else said

    lines = [
        f"{stock.ticker} — now {stock.close:.2f}",
        f"Likely to {direction} toward {target:.2f} within {weeks} weeks "
        f"(most past cases ended between {low:.2f} and {high:.2f}).",
        f"Chance: {ev.shown:.0%} ({ev.hits} of {ev.episodes} past cases, "
        f"in {ev.months} months). Usual for any stock: {ev.usual:.0%}.",
        f"Why: {NAMES[ev.type_id]}.",
    ]
    lines.extend(f"Also: {reason}" for reason in reasons)

    what = f"What to do: {told}"
    if sell_target is not None:
        what += f" Sell half at {sell_target:.2f}."
    lines.append(what)
    if market == "tbills":
        lines.append("Market rule: stay in T-bills. No buys.")   # rule 18
    lines.append(cost_line(stock))
    lines.append(calibration_line(live_calls, live_hits))

    return Card(
        ticker=stock.ticker,
        day=stock.day,
        type_id=ev.type_id,
        expects=ev.expects,
        shown=ev.shown,
        usual=ev.usual,
        target=target,
        low=low,
        high=high,
        sell_target=sell_target,
        action=told,
        lines=tuple(lines),
    )


def pick(stock: Stock, matched: Sequence[Evidence]) -> Evidence | None:
    """Rule 17's "one card, no conflict": the largest edge, and nothing when rise meets fall."""
    usable = [ev for ev in matched
              if action(ev.expects, ev.shown, market="stocks") is not None]
    if not usable:
        return None
    if len({ev.expects for ev in usable}) > 1:
        return None                     # a rise card and a fall card cancel: no clear signal
    order = list(NAMES)
    return max(usable, key=lambda ev: (ev.shown - ev.usual, -order.index(ev.type_id)))
