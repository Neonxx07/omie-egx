"""What one EGX order really costs the owner, in EGP.

The default schedule is a retail broker plus the pass-through fees
and the 2026 stamp duty, each from a public page read on 2026-10-27 — check
them against the broker's own order ticket, which is the record:

* broker: EGP 2 an order + 0.1% of the value (broker support, "order fees");
* EGX and MCDR: 0.01% each, capped at EGP 5,000 (the same page);
* FRA: 0.005%, at least EGP 1 and at most EGP 250 (the same page);
* stamp duty: 0.05% of the value, split between buyer and seller, so 0.025%
  for each side; 0.025% split (0.0125% each) for a same-day round trip
  (Ahram Online, 2026, on the law replacing the capital gains tax on listed
  shares). Gains on listed shares carry no income tax under that law.

The fixed parts are why a small order is dear: on EGP 500 they are most of it.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["BROKER_2026", "BROKER_2026_LAW153", "CostSchedule", "order_cost", "round_trip_fraction"]


@dataclass(frozen=True)
class CostSchedule:
    source: str
    broker_fixed: float = 2.0
    broker_rate: float = 0.001
    exchange_rate: float = 0.0001          # EGX
    depository_rate: float = 0.0001        # MCDR
    exchange_cap: float = 5000.0
    regulator_rate: float = 0.00005        # FRA
    regulator_min: float = 1.0
    regulator_max: float = 250.0
    stamp_rate: float = 0.00025            # each side's half of 0.05%
    stamp_rate_same_day: float = 0.000125  # each side's half of 0.025%


BROKER_2026 = CostSchedule("broker order fees + EGX/MCDR/FRA pass-through + 2026 stamp duty, read 2026-10-27")

#: Law No. 153 of 2026 (in force 29 July 2026): 0.05% on the buyer AND 0.05% on the seller,
#: 0.025% each for a same-day round trip (PwC, EY 2026-1750, KPMG 2026-09; the broker's own
#: EGP 5,000 example agrees). BROKER_2026 halves this; it is kept unchanged because the frozen
#: paper portfolio v1 was started with it -- switching v1 is the owner's decision.
BROKER_2026_LAW153 = CostSchedule("broker fees + Law 153/2026 stamp duty 0.05% per side, read 2026-11-14",
                                 stamp_rate=0.0005, stamp_rate_same_day=0.00025)


def order_cost(value: float, schedule: CostSchedule = BROKER_2026, *, same_day: bool = False) -> float:
    """EGP paid on one order (buy or sell) of ``value`` EGP, filled in one piece."""
    if value <= 0:
        raise ValueError("order value must be positive")
    s = schedule
    return (s.broker_fixed + s.broker_rate * value
            + min(s.exchange_rate * value, s.exchange_cap) + min(s.depository_rate * value, s.exchange_cap)
            + min(max(s.regulator_rate * value, s.regulator_min), s.regulator_max)
            + (s.stamp_rate_same_day if same_day else s.stamp_rate) * value)


def round_trip_fraction(value: float, schedule: CostSchedule = BROKER_2026, *, same_day: bool = False) -> float:
    """Buying and later selling ``value`` EGP: the cost as a share of the value."""
    return 2 * order_cost(value, schedule, same_day=same_day) / value
