"""Locating where a vendor's split adjustment actually takes effect.

ADR 0029 recorded a defect found by hand on one ticker: Yahoo reported
COMI's split with an action date of 2025-12-17, but its price series behaved
as though the adjustment began on 2025-12-08 — nine sessions earlier. This
module generalises that check so it can be run over the universe instead of
discovered by inspection.

**How a misplaced boundary is visible in a single source.** Write the raw
price ``P``, the reported action date ``A``, the vendor's actual adjustment
boundary ``B`` and the ratio ``R``. Adjustment divides every price before
``B`` by ``R``, and the market itself moves ``P`` by ``1/R`` at ``A``::

    Close_t = P_t / R   for t < B
              P_t       for t >= B

If ``B == A`` the division exactly cancels the market's move and the series
is smooth. If ``B != A`` — in *either* direction — the algebra leaves two
specific, oppositely-signed traces:

* a move of ``1/R`` at ``A``: the raw drop, no longer cancelled;
* a move of ``R`` at ``B``: the division switching off.

That the two are distinguishable by *direction* is what makes the boundary
locatable rather than merely detectable. The session carrying the ``R`` move
is ``B``; nothing else in the window has to be guessed at.

That means the audit needs no second source. It is a consistency check
between two things the same vendor publishes: its price series and its
corporate-action calendar.

**This module detects. It does not correct.** A misplaced boundary cannot be
repaired without knowing which of the two dates is right, and this file has
no basis for that judgement — the vendor's calendar and the vendor's prices
disagree, and picking one silently would destroy the evidence that they do.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from core.domain import Bar, CorporateAction, CorporateActionType

#: A one-day move within this much of the ratio-implied move is attributed
#: to the adjustment boundary rather than to trading. Matches the tolerance
#: :mod:`egxdata.adjustment` uses for the same kind of judgement.
_MATCH_TOLERANCE = 0.02

#: Sessions either side of the reported action date to search for the
#: boundary. ADR 0029's observed gap was nine sessions; this leaves room for
#: a substantially worse one without sweeping in unrelated jumps.
DEFAULT_WINDOW = 30

#: Below this, the ratio-implied move is small enough that ordinary EGX
#: volatility produces moves of the same size, and a "detection" would be
#: indistinguishable from noise. Such actions are reported as unauditable
#: rather than as passing.
MIN_AUDITABLE_RATIO = 1.05

_SPLIT_TYPES = (CorporateActionType.STOCK_SPLIT, CorporateActionType.REVERSE_SPLIT)


class BoundaryStatus(Enum):
    ALIGNED = "aligned"
    """No ratio-sized move anywhere in the window. The series is consistent
    with the action date the vendor reports."""

    MISALIGNED = "misaligned"
    """Both traces are present and the boundary is located: an uncancelled
    ``1/R`` move at the action date, and the ``R`` move where the vendor's
    adjustment actually switches on. The vendor's prices and its own calendar
    disagree about when the split took effect."""

    UNCANCELLED = "uncancelled"
    """An action-sized move is present, but no ``R`` move appears anywhere in
    the window, so no boundary can be named.

    Three different things produce this, and the audit cannot separate them:
    the series is simply not adjusted for this action; the boundary lies
    beyond the window searched; or the vendor applied the adjustment to a
    *bounded block* rather than to everything before the action.

    That third case is not hypothetical — it is what COMI's 2025-12-17 split
    turned out to be (ADR 0032). Yahoo divided exactly the seven sessions
    2025-12-08 to 2025-12-16 by 1.1 and left every earlier session
    unadjusted. A block has two edges, but the later edge is invisible:
    undoing the division (``×R``) coincides with the market's own drop
    (``÷R``), and the two cancel to approximately no move at all. The only
    observable trace is the drop at the block's *start*, which is exactly
    what this status reports.

    Separated from MISALIGNED because the boundary was not located, and
    naming one would be a guess about which of the three happened."""

    AMBIGUOUS = "ambiguous"
    """Ratio-sized moves are present but not in the expected pattern — for
    instance several candidate boundaries, or an ``R`` move with no
    corresponding action-date move.

    A real possibility on a volatile name where an ordinary move happens to
    land within tolerance of the ratio. Reported for a human to look at
    rather than resolved by a tie-break, because a tie-break here would be
    inventing a boundary."""

    NOT_AUDITABLE = "not_auditable"
    """The ratio is too close to 1 to separate from ordinary trading, or
    there are too few sessions around the action to look at. Deliberately
    not folded into ALIGNED: "we could not check" is not "we checked"."""


@dataclass(frozen=True)
class BoundaryFinding:
    """One split, and where the vendor's adjustment actually turned on."""

    ticker: str
    action_date: date
    ratio: float
    status: BoundaryStatus
    yahoo_boundary: date | None
    """The session at which the adjustment appears to take effect, when one
    can be located. ``None`` when the status is ALIGNED (it is where it
    should be) or NOT_AUDITABLE (it could not be found)."""

    gap_sessions: int | None
    """Signed distance from ``action_date`` to ``yahoo_boundary``, counted in
    trading sessions. Negative means the vendor adjusted early."""

    observed_move: float | None

    action_move_offset: int | None = None
    """Sessions from the reported action date to the ratio-sized move that
    marks the *uncancelled* action, when one was found.

    Recorded separately from ``gap_sessions`` because it answers a different
    question. ``gap_sessions`` locates where the vendor's adjustment switches
    on; this locates where the market's own move sits relative to the date the
    vendor reports. For a block adjustment the switch-on is unobservable, so
    this is the only offset available -- and it is the measurement that
    settles whether the offset is uniform across symbols or per-symbol
    (ADR 0034)."""

    note: str = ""

    def row(self) -> str:
        """One line of the audit table."""
        boundary = self.yahoo_boundary.isoformat() if self.yahoo_boundary else "-"
        detail = self.status.value
        if self.gap_sessions is not None:
            detail = f"{detail} ({self.gap_sessions:+d} sessions)"
        return (
            f"{self.ticker:<10} | {self.action_date.isoformat()} | {boundary:<10} | "
            f"{self.ratio:>8.4f} | {detail}"
        )


TABLE_HEADER = (
    f"{'ticker':<10} | {'action_date':<10} | {'yahoo_bound':<10} | {'ratio':>8} | status"
)


def _sessions_between(days: list[date], start: date, end: date) -> int:
    """Signed session count from ``start`` to ``end`` along ``days``."""
    return days.index(end) - days.index(start)


def audit_split_boundaries(
    ticker: str,
    bars: list[Bar],
    actions: list[CorporateAction],
    window: int = DEFAULT_WINDOW,
    tolerance: float = _MATCH_TOLERANCE,
) -> list[BoundaryFinding]:
    """Locate the effective adjustment boundary for each split in ``actions``.

    ``bars`` must be the vendor's *adjusted* series — the one whose boundary
    is in question. Sessions are taken from the bars themselves, so holidays
    and non-trading days never enter the arithmetic.
    """
    ordered = sorted(bars, key=lambda b: b.effective_date)
    days = [bar.effective_date for bar in ordered]
    closes = {bar.effective_date: bar.close for bar in ordered}
    index = {day: i for i, day in enumerate(days)}

    findings: list[BoundaryFinding] = []
    splits = [
        action
        for action in actions
        if action.action_type in _SPLIT_TYPES and action.ratio_or_amount
    ]

    for action in sorted(splits, key=lambda a: a.effective_date):
        ratio = float(action.ratio_or_amount or 0.0)
        effective = action.effective_date

        if ratio < MIN_AUDITABLE_RATIO and ratio > 1.0 / MIN_AUDITABLE_RATIO:
            findings.append(
                BoundaryFinding(
                    ticker=ticker,
                    action_date=effective,
                    ratio=ratio,
                    status=BoundaryStatus.NOT_AUDITABLE,
                    yahoo_boundary=None,
                    gap_sessions=None,
                    observed_move=None,
                    note=(
                        f"ratio {ratio:g} implies a move smaller than ordinary daily "
                        "volatility; a boundary cannot be distinguished from trading"
                    ),
                )
            )
            continue

        # Locate the action within the observed sessions. A split effective on
        # a non-trading day takes effect at the next session that traded.
        later = [day for day in days if day >= effective]
        if not later:
            findings.append(
                BoundaryFinding(
                    ticker=ticker,
                    action_date=effective,
                    ratio=ratio,
                    status=BoundaryStatus.NOT_AUDITABLE,
                    yahoo_boundary=None,
                    gap_sessions=None,
                    observed_move=None,
                    note="no sessions on or after the action date",
                )
            )
            continue

        anchor = index[later[0]]
        lo, hi = max(1, anchor - window), min(len(days) - 1, anchor + window)
        if hi <= lo:
            findings.append(
                BoundaryFinding(
                    ticker=ticker,
                    action_date=effective,
                    ratio=ratio,
                    status=BoundaryStatus.NOT_AUDITABLE,
                    yahoo_boundary=None,
                    gap_sessions=None,
                    observed_move=None,
                    note=f"only {hi - lo + 1} sessions around the action; too few to audit",
                )
            )
            continue

        # Separate the two traces by direction. The 1/R move marks the
        # uncancelled action; the R move marks where adjustment switches on.
        action_moves: list[tuple[date, float]] = []
        boundary_moves: list[tuple[date, float]] = []
        for i in range(lo, hi + 1):
            previous, current = closes[days[i - 1]], closes[days[i]]
            if previous <= 0 or current <= 0:
                continue
            relative = current / previous
            if abs(relative - 1.0 / ratio) <= tolerance / ratio:
                action_moves.append((days[i], relative))
            elif abs(relative - ratio) <= tolerance * ratio:
                boundary_moves.append((days[i], relative))

        if not action_moves and not boundary_moves:
            findings.append(
                BoundaryFinding(
                    ticker=ticker,
                    action_date=effective,
                    ratio=ratio,
                    status=BoundaryStatus.ALIGNED,
                    yahoo_boundary=None,
                    gap_sessions=None,
                    observed_move=None,
                    note=(
                        f"smooth across the action: no move within {tolerance:.0%} of "
                        f"the ratio in {hi - lo + 1} surrounding sessions"
                    ),
                )
            )
            continue

        if not action_moves or len(boundary_moves) > 1:
            findings.append(
                BoundaryFinding(
                    ticker=ticker,
                    action_date=effective,
                    ratio=ratio,
                    status=BoundaryStatus.AMBIGUOUS,
                    yahoo_boundary=None,
                    gap_sessions=None,
                    observed_move=None,
                    note=(
                        f"{len(action_moves)} action-sized and {len(boundary_moves)} "
                        "boundary-sized move(s); does not match the one-of-each pattern a "
                        "misplaced boundary produces, so no boundary is claimed"
                    ),
                )
            )
            continue

        if not boundary_moves:
            findings.append(
                BoundaryFinding(
                    ticker=ticker,
                    action_date=effective,
                    ratio=ratio,
                    status=BoundaryStatus.UNCANCELLED,
                    yahoo_boundary=None,
                    gap_sessions=None,
                    observed_move=action_moves[0][1] - 1.0,
                    action_move_offset=_sessions_between(days, later[0], action_moves[0][0]),
                    note=(
                        f"a {action_moves[0][1]:.4f} action-sized move is present but no "
                        f"adjustment switch-on appears within {window} sessions; the series "
                        "is unadjusted here, the boundary is further away, or the vendor "
                        "adjusted a bounded block whose later edge is self-cancelling"
                    ),
                )
            )
            continue

        boundary, move = boundary_moves[0]
        findings.append(
            BoundaryFinding(
                ticker=ticker,
                action_date=effective,
                ratio=ratio,
                status=BoundaryStatus.MISALIGNED,
                yahoo_boundary=boundary,
                gap_sessions=_sessions_between(days, later[0], boundary),
                observed_move=move - 1.0,
                action_move_offset=_sessions_between(days, later[0], action_moves[0][0]),
                note=(
                    f"uncancelled {action_moves[0][1]:.4f} move at the action date and a "
                    f"{move:.4f} adjustment switch-on at {boundary.isoformat()}"
                ),
            )
        )

    return findings
