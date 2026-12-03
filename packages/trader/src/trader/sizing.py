"""Position sizing and paper-trade arithmetic — engine logic, used by any front end.

Whole shares only. A plan is sized inside the owner's limits:

* **max loss per trade** — shares × risk per share ≤ capital × ``max_loss_fraction``;
* **position cap** — shares × entry ≤ capital × ``position_cap_fraction``;
* **capital** itself.

The binding limit is reported, so a reader sees *why* the size is what it is.
A plan whose stop is on the wrong side of its entry is refused.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from trader.signals import Direction

__all__ = ["Limits", "Sizing", "TradeResult", "close_trade", "size_position"]


@dataclass(frozen=True)
class Limits:
    capital: float
    max_loss_fraction: float = 0.01      # 1% of capital at risk per trade
    position_cap_fraction: float = 0.20  # no position above 20% of capital

    def __post_init__(self) -> None:
        if self.capital <= 0:
            raise ValueError("capital must be positive")
        if not 0 < self.max_loss_fraction < 1 or not 0 < self.position_cap_fraction <= 1:
            raise ValueError("limits must be fractions of capital")


@dataclass(frozen=True)
class Sizing:
    shares: int
    risk_per_share: float
    max_loss: float              # shares × risk per share, in EGP
    position_value: float
    binding_limit: str           # "max loss", "position cap" or "capital"


def size_position(direction: Direction, entry: float, stop: float, limits: Limits) -> Sizing:
    risk = (entry - stop) * direction.sign
    if entry <= 0 or stop <= 0:
        raise ValueError("entry and stop must be positive prices")
    if risk <= 0:
        raise ValueError(f"a {direction.value} stop must be on the losing side of the entry")
    by_loss = math.floor(limits.capital * limits.max_loss_fraction / risk)
    by_cap = math.floor(limits.capital * limits.position_cap_fraction / entry)
    by_capital = math.floor(limits.capital / entry)
    shares, binding = min((by_loss, "max loss"), (by_cap, "position cap"), (by_capital, "capital"))
    return Sizing(shares=max(0, shares), risk_per_share=risk, max_loss=max(0, shares) * risk,
                  position_value=max(0, shares) * entry, binding_limit=binding)


@dataclass(frozen=True)
class TradeResult:
    pnl: float                   # EGP, before costs
    r_multiple: float            # pnl per share ÷ planned risk per share


def close_trade(direction: Direction, open_price: float, close_price: float, shares: int,
                risk_per_share: float) -> TradeResult:
    if risk_per_share <= 0:
        raise ValueError("planned risk per share must be positive")
    per_share = (close_price - open_price) * direction.sign
    return TradeResult(pnl=per_share * shares, r_multiple=per_share / risk_per_share)
