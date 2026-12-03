"""The pre-trade check: every proposed order measured against the owner's rules
before the owner places it at their broker. OMIE never places an order.

Each check is ``ok``, ``warn`` or ``block``; one block makes the verdict BLOCK.
The checks, in order:

* a **stop** exists (given, or OMIE's two-sigma-week volatility stop);
* **size**: the loss at the stop ≤ the owner's risk per trade, and the
  position after the buy ≤ the one-position cap (shares are sized to both
  when not given);
* **cash** covers a buy and its costs; a sell is of shares held (no shorts);
* **costs**: the round trip, from ``trader.costs``, ≤ 1% of the order;
* **beats cash**: the move to the target exceeds costs plus a month of the
  cash yardstick — else cash was the better bet even if the trade works;
* **regime**: buying while every trend rule says cash is blocked;
* **evidence**: whether any setup for this stock has a proven edge today
  (a warning when none does — the trade then rests on the owner's own reasons);
* **same-day** round trips only in a T+0 tier.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from trader.costs import BROKER_2026, CostSchedule, order_cost, round_trip_fraction
from trader.data import Series
from trader.engine import plan_for
from trader.holdings import Portfolio
from trader.regime import RegimeState
from trader.scan import T0_TIERS, ScanResult
from trader.signals import Direction, SignalStatus
from trader.sizing import size_position

__all__ = ["Check", "TradeCheck", "check_trade"]

MAX_COST = 0.01


@dataclass(frozen=True)
class Check:
    name: str
    level: str            # "ok" | "warn" | "block"
    detail: str


@dataclass(frozen=True)
class TradeCheck:
    ticker: str
    side: Direction
    shares: int
    price: float
    stop: float | None
    target: float | None
    checks: tuple[Check, ...]

    @property
    def verdict(self) -> str:
        return "BLOCK" if any(c.level == "block" for c in self.checks) else "PASS"


def check_trade(ticker: str, side: Direction, price: float, portfolio: Portfolio, *,
                shares: int | None = None, stop: float | None = None, target: float | None = None,
                series: Series | None = None, regime: RegimeState | None = None,
                signals: Sequence[ScanResult] = (), tier: str | None = None,
                yardstick_annual: float = 0.19, same_day: bool = False,
                schedule: CostSchedule = BROKER_2026) -> TradeCheck:
    checks: list[Check] = []
    held = next((h for h in portfolio.holdings if h.ticker == ticker), None)
    limits = portfolio.limits

    if side is Direction.SELL:
        units = int(held.units) if held else 0
        n = units if shares is None else shares
        checks.append(Check("held", "ok" if 0 < n <= units else "block",
                            f"you hold {units:,} shares; selling {n:,}" if units else
                            "you hold none — OMIE plans exits, not short sales"))
        value = max(n, 1) * price
        cost = order_cost(value, schedule, same_day=same_day)
        checks.append(Check("costs", "ok", f"selling costs about EGP {cost:,.2f} ({cost / value:.2%})"))
        if held:
            gain = n * (price - held.cost) - cost
            checks.append(Check("result", "ok", f"locks in {gain:+,.0f} EGP against what you paid"))
        _evidence(checks, ticker, signals)
        return TradeCheck(ticker, side, n, price, stop, target, tuple(checks))

    if stop is None and series is not None and len(series.close):
        plan, why = plan_for(side, series.close)
        if plan is not None:
            stop, target = plan.stop, target if target is not None else plan.target
            checks.append(Check("stop", "ok", f"OMIE's volatility stop {stop:,.3f} "
                                f"({stop / price - 1:+.1%}), target {plan.target:,.3f}"))
        else:
            checks.append(Check("stop", "block", why))
    elif stop is None:
        checks.append(Check("stop", "block", "no stop: OMIE lacks this stock's history — give one with --stop"))
    else:
        checks.append(Check("stop", "ok" if stop < price else "block", f"your stop {stop:,.3f} ({stop / price - 1:+.1%})"))

    if stop is None or stop >= price:
        return TradeCheck(ticker, side, shares or 0, price, stop, target, tuple(checks))

    sized = size_position(side, price, stop, limits)
    n = sized.shares if shares is None else shares
    loss = n * (price - stop)
    budget = limits.max_loss_fraction * portfolio.total
    checks.append(Check("risk", "ok" if loss <= budget else "block",
                        f"{n:,} shares lose EGP {loss:,.0f} at the stop; your limit is EGP {budget:,.0f}"
                        + (f" (sized by {sized.binding_limit})" if shares is None else "")))
    after = (held.value if held else 0) + n * price
    cap = limits.position_cap_fraction * portfolio.total
    checks.append(Check("cap", "ok" if after <= cap else "block",
                        f"the position would be EGP {after:,.0f}, {after / portfolio.total:.0%} of everything "
                        f"(cap {limits.position_cap_fraction:.0%})"))
    if n <= 0:
        checks.append(Check("size", "block", "the limits allow no shares at this stop"))
        return TradeCheck(ticker, side, n, price, stop, target, tuple(checks))

    value = n * price
    buy_cost = order_cost(value, schedule, same_day=same_day)
    checks.append(Check("cash", "ok" if value + buy_cost <= portfolio.cash else "block",
                        f"needs EGP {value + buy_cost:,.0f}; cash on record EGP {portfolio.cash:,.0f}"))
    trip = round_trip_fraction(value, schedule, same_day=same_day)
    checks.append(Check("costs", "ok" if trip <= MAX_COST else "block",
                        f"buying and selling costs about {trip:.2%} of EGP {value:,.0f} (limit {MAX_COST:.0%})"))
    hurdle = trip + ((1 + yardstick_annual) ** (1 / 12) - 1)
    if target is not None:
        move = target / price - 1
        checks.append(Check("beats cash", "ok" if move > hurdle else "block",
                            f"target is {move:+.1%}; costs plus a month of cash need {hurdle:+.1%}"))
    else:
        checks.append(Check("beats cash", "warn", f"no target: the trade must make {hurdle:+.1%} a month to beat cash"))

    if regime is not None:
        level = "block" if regime.consensus == "IN CASH" else "warn" if regime.consensus != "IN THE MARKET" else "ok"
        checks.append(Check("regime", level, f"EGX 30 trend rules: {regime.consensus}"))
    if same_day:
        checks.append(Check("same day", "ok" if tier in T0_TIERS else "block",
                            f"tier {tier or 'unknown'}: same-day round trips need a T+0 tier"))
    _evidence(checks, ticker, signals)
    return TradeCheck(ticker, side, n, price, stop, target, tuple(checks))


def _evidence(checks: list[Check], ticker: str, signals: Sequence[ScanResult]) -> None:
    mine = [r.signal for r in signals if r.signal.ticker == ticker]
    proven = [s for s in mine if s.status is SignalStatus.ACTIONABLE]
    if proven:
        checks.append(Check("evidence", "ok", "; ".join(s.headline for s in proven)))
    else:
        checks.append(Check("evidence", "warn", "no setup with a proven edge for this stock today"
                            + (f" ({len(mine)} fired without one)" if mine else "")
                            + " — the trade rests on your own reasons"))
