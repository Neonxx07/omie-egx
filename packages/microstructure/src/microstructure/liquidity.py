"""Daily liquidity measures — what the verified daily data can honestly support.

None of these claims to observe trades. Each is a published estimator built
for exactly the case where only daily prices and volumes exist:

* **Amihud (2002) illiquidity** — mean of |return| / traded value: how far the
  price moves per unit of money traded. Uses the session's traded value where
  the source publishes it; otherwise the caller may pass close × volume, and
  the result says it is an approximation.
* **Roll (1984) effective spread** — ``2·sqrt(−cov(Δp_t, Δp_{t−1}))`` from
  successive price changes. Bid–ask bounce makes consecutive changes
  negatively correlated; the spread is inferred from that. When the
  covariance is **not negative** the estimator is undefined and this returns
  ``None`` — never zero, which would read as a perfectly liquid stock.
* **Zero-trading share** (after Lesmond et al., 1999) — the share of exchange
  sessions on which the security did not trade at all. On EGX this is often
  the most informative of the three.

Pure functions over plain sequences; no I/O.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date

__all__ = ["AmihudResult", "amihud", "roll_spread", "zero_trading_share"]


@dataclass(frozen=True)
class AmihudResult:
    value: float | None        # |return| per million of currency traded
    n: int                     # sessions used
    value_basis: str           # "published value" or "close × volume (approximation)"


def amihud(returns: Sequence[float], traded_values: Sequence[float], *,
           value_basis: str) -> AmihudResult:
    """Mean |r| / traded value, scaled per one million of currency.

    Sessions with zero or missing traded value are skipped, not treated as
    infinitely illiquid. ``value_basis`` must be stated by the caller.
    """
    if len(returns) != len(traded_values):
        raise ValueError("returns and traded values must align")
    if not value_basis:
        raise ValueError("say what the traded value is: published, or close × volume")
    ratios = [abs(r) / v * 1e6 for r, v in zip(returns, traded_values)
              if v is not None and v > 0 and r is not None and not math.isnan(r)]
    return AmihudResult(sum(ratios) / len(ratios) if ratios else None, len(ratios), value_basis)


def roll_spread(prices: Sequence[float], *, relative: bool = True) -> float | None:
    """Roll's implied effective spread from consecutive price changes.

    ``relative=True`` uses log changes, so the spread is a fraction of price.
    Returns ``None`` when there are too few changes or the first-order
    autocovariance is not negative (the estimator is then undefined).
    """
    if len(prices) < 4:
        return None
    if any(p <= 0 for p in prices):
        raise ValueError("prices must be positive")
    changes = ([math.log(b / a) for a, b in zip(prices, prices[1:])] if relative
               else [b - a for a, b in zip(prices, prices[1:])])
    x, y = changes[:-1], changes[1:]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y)) / (len(x) - 1)
    return 2.0 * math.sqrt(-cov) if cov < 0 else None


def zero_trading_share(traded_days: Collection[date], sessions: Sequence[date]) -> float | None:
    """Share of exchange ``sessions`` on which the security did not trade.

    ``sessions`` must be the exchange's calendar (e.g. the index's sessions),
    not the security's own trading days — otherwise every security looks
    fully liquid by construction.
    """
    if not sessions:
        return None
    traded = set(traded_days)
    return sum(1 for s in sessions if s not in traded) / len(sessions)
