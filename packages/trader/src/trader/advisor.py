"""The AI advisor's calls, written into the prediction journal before the outcome exists (ADR 0052).

The advisor is the owner's right hand: it reads what OMIE holds on a stock and
tells the owner what it would do. It never trades. Each "buy" or "avoid" it
gives is recorded here first, so its own live record says how far to trust it:

* ``advisor:buy``: over the next ``ADVISOR_HORIZON`` sessions the stock beats
  cash (the T-bill yield, the owner's yardstick);
* ``advisor:avoid``: over the same sessions cash beats the stock.

The probability claimed is the advisor's stated confidence; the base is how
often the same outcome happened for this stock over its own history, the bar
its calls must beat. "Hold" is advice without a claim and is not recorded.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from trader.data import Series
from trader.journal import Prediction

__all__ = ["ACTIONS", "ADVISOR_HORIZON", "advice_prediction"]

ADVISOR_HORIZON = 20
ACTIONS = {"buy": 1, "avoid": -1}
MIN_CONFIDENCE, MAX_CONFIDENCE = 0.5, 0.95
ADVISOR_INPUTS = ("OMIE stock dossier: EGX stock-info, EGX results announcements, OMIE price history",
                  "AI advisor judgement (ADR 0052)")


def _base(s: Series, sign: int, horizon: int, risk_free: Callable[[date], float]) -> float | None:
    """How often this stock's outcome went the advised way over any ``horizon`` sessions it holds."""
    hits = []
    for j in range(len(s.close) - horizon):
        if any(j <= q <= j + horizon for q in s.quarantined) or not s.close[j]:
            continue
        days = (s.dates[j + horizon] - s.dates[j]).days
        edge = s.close[j + horizon] / s.close[j] - 1 - ((1 + risk_free(s.dates[j])) ** (days / 365) - 1)
        hits.append(sign * edge > 0)
    return sum(hits) / len(hits) if hits else None


def advice_prediction(s: Series, action: str, confidence: float, reason: str,
                      risk_free: Callable[[date], float], horizon: int = ADVISOR_HORIZON) -> Prediction:
    """One advisor call on one stock, from the latest session held."""
    if action not in ACTIONS:
        raise ValueError(f"advice is one of {sorted(ACTIONS)}; 'hold' makes no claim and is not recorded")
    if not MIN_CONFIDENCE <= confidence <= MAX_CONFIDENCE:
        raise ValueError(f"confidence must be between {MIN_CONFIDENCE} and {MAX_CONFIDENCE}")
    if not reason.strip():
        raise ValueError("every call carries its reason")
    sign = ACTIONS[action]
    base = _base(s, sign, horizon, risk_free)
    if base is None:
        raise ValueError(f"{s.ticker}: too little price history to set the bar this call must beat")
    day = s.dates[-1]
    side = f"{s.ticker} beats cash" if sign > 0 else f"cash beats {s.ticker}"
    return Prediction(
        f"advisor:{action}", s.ticker, s.isin, day, horizon, sign, float(s.close[-1]), risk_free(day),
        confidence, base, "advice",
        f"advisor {action} {s.ticker}: over the {horizon} sessions after {day}, {side}. Why: {reason.strip()}",
        (*ADVISOR_INPUTS, *s.inputs))
