"""Verifying that a price series is adjusted the way its actions say.

``docs/BRIEF.md`` §3 is blunt about the stakes: without correct corporate
actions "the adjusted price series is wrong and every event study built on
it is invalid". The failure is not subtle — an unadjusted 10% bonus issue
puts a −9% one-day "return" into the series, and an event study reads that
as a violent reaction to nothing.

So the adjustment is not trusted, it is **checked**: for every known action,
compare the price move across its effective date against the move the action
alone would produce. A series that is correctly adjusted shows no jump; one
that is unadjusted shows a jump matching the ratio.

This module verifies rather than adjusts. Building the adjusted series is a
separate step, and checking it must not share code with it — a verifier that
reuses the adjuster's arithmetic proves only that the arithmetic is
self-consistent.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from core.domain import Bar, CorporateAction, CorporateActionType

#: A price move within this much of the ratio-implied move is attributed to
#: the corporate action rather than to trading.
_MATCH_TOLERANCE = 0.02

_SPLIT_TYPES = (CorporateActionType.STOCK_SPLIT, CorporateActionType.REVERSE_SPLIT)


class AdjustmentStatus(Enum):
    UNADJUSTED = "unadjusted"
    """The series jumps by the action's ratio across its effective date.
    Correct for a *raw* series, and catastrophic if used to compute returns
    without adjusting first."""

    ADJUSTED = "adjusted"
    """No jump: the action has already been removed from the series."""

    INDETERMINATE = "indeterminate"
    """Not enough surrounding data, or the move is too far from both the
    adjusted and unadjusted expectations to attribute. Deliberately not
    folded into either answer."""


@dataclass(frozen=True)
class ActionCheck:
    """One corporate action, and what the price series did across it."""

    effective_date: date
    action_type: str
    ratio: float
    price_before: float | None
    price_after: float | None
    observed_return: float | None
    ratio_implied_return: float
    status: AdjustmentStatus
    note: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "date": self.effective_date.isoformat(),
            "action": self.action_type,
            "ratio": self.ratio,
            "observed_return": self.observed_return,
            "ratio_implied_return": self.ratio_implied_return,
            "status": self.status.value,
            "note": self.note,
        }


@dataclass(frozen=True)
class AdjustmentReport:
    entity: str
    checks: list[ActionCheck]

    @property
    def unadjusted(self) -> list[ActionCheck]:
        return [c for c in self.checks if c.status is AdjustmentStatus.UNADJUSTED]

    @property
    def indeterminate(self) -> list[ActionCheck]:
        return [c for c in self.checks if c.status is AdjustmentStatus.INDETERMINATE]

    @property
    def worst_false_return(self) -> float:
        """The largest spurious one-day return a naive return calculation
        would pick up from an unadjusted action. This is the number that
        makes the problem concrete."""
        moves = [abs(c.observed_return) for c in self.unadjusted if c.observed_return is not None]
        return max(moves) if moves else 0.0

    def summary(self) -> dict[str, object]:
        return {
            "entity": self.entity,
            "actions_checked": len(self.checks),
            "unadjusted": len(self.unadjusted),
            "adjusted": len(self.checks) - len(self.unadjusted) - len(self.indeterminate),
            "indeterminate": len(self.indeterminate),
            "worst_false_return": self.worst_false_return,
            "checks": [c.summary() for c in self.checks[:25]],
        }


def ratio_implied_return(action: CorporateAction, price_before: float) -> float:
    """The one-day return an unadjusted series shows from the action alone.

    A split of ratio *r* divides the price by *r*, so the apparent return is
    ``1/r − 1``. A dividend of *d* drops the price by *d*, so the apparent
    return is ``−d / price``. Neither is a real loss to a holder — which is
    exactly why they must be removed before returns mean anything.
    """
    if action.action_type in _SPLIT_TYPES:
        ratio = float(action.ratio_or_amount or 1.0)
        return (1.0 / ratio) - 1.0 if ratio > 0 else 0.0
    amount = float(action.ratio_or_amount or 0.0)
    return -amount / price_before if price_before > 0 else 0.0


def verify_adjustment(
    bars: list[Bar],
    actions: list[CorporateAction],
    tolerance: float = _MATCH_TOLERANCE,
) -> AdjustmentReport:
    """Classify each action by what the series actually did across it.

    Uses the *adjacent observed sessions*, so a market closure or a
    non-trading day does not silently widen the window being measured.
    """
    ordered = sorted(bars, key=lambda b: b.effective_date)
    dates = [b.effective_date for b in ordered]
    closes = {b.effective_date: b.close for b in ordered}
    entity = ordered[0].entity.ticker if ordered else "unknown"

    checks: list[ActionCheck] = []
    for action in sorted(actions, key=lambda a: a.effective_date):
        before = _previous_session(dates, action.effective_date)
        after = action.effective_date if action.effective_date in closes else _next_session(
            dates, action.effective_date
        )

        if before is None or after is None or before == after:
            checks.append(
                ActionCheck(
                    effective_date=action.effective_date,
                    action_type=action.action_type.value,
                    ratio=float(action.ratio_or_amount or 0.0),
                    price_before=None,
                    price_after=None,
                    observed_return=None,
                    ratio_implied_return=0.0,
                    status=AdjustmentStatus.INDETERMINATE,
                    note="no adjacent sessions around the effective date",
                )
            )
            continue

        price_before, price_after = closes[before], closes[after]
        observed = price_after / price_before - 1.0
        implied = ratio_implied_return(action, price_before)

        if abs(observed - implied) <= tolerance and abs(implied) > tolerance:
            status = AdjustmentStatus.UNADJUSTED
            note = "the move matches the action's ratio: this action is NOT removed from the series"
        elif abs(observed) <= tolerance + abs(implied) * 0.0:
            status = AdjustmentStatus.ADJUSTED
            note = "no jump across the action: already adjusted"
        elif abs(implied) <= tolerance:
            status = AdjustmentStatus.INDETERMINATE
            note = "the action is too small to distinguish from ordinary trading"
        else:
            status = AdjustmentStatus.INDETERMINATE
            note = (
                f"observed {observed:+.4f} matches neither an adjusted series (~0) nor the "
                f"action-implied {implied:+.4f}; real trading is mixed in"
            )

        checks.append(
            ActionCheck(
                effective_date=action.effective_date,
                action_type=action.action_type.value,
                ratio=float(action.ratio_or_amount or 0.0),
                price_before=price_before,
                price_after=price_after,
                observed_return=observed,
                ratio_implied_return=implied,
                status=status,
                note=note,
            )
        )

    return AdjustmentReport(entity=entity, checks=checks)


def _previous_session(dates: list[date], target: date) -> date | None:
    earlier = [d for d in dates if d < target]
    return earlier[-1] if earlier else None


def _next_session(dates: list[date], target: date) -> date | None:
    later = [d for d in dates if d > target]
    return later[0] if later else None
