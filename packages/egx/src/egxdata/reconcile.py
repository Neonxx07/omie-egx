"""Cross-source reconciliation for EGX prices.

``docs/BRIEF.md`` §4 requires ingesting "from two independent sources and
reconcil[ing]. Log every discrepancy. This is the only automated error
detector available for a market with no authoritative free API."

Until now there was only one licensed source, and every ingestion run said
so. With Yahoo alongside EODHD the check is finally possible.

**This module never picks a winner silently.** It classifies each
disagreement and reports it. Where a primary source is used, that is a
declared argument the caller states, not a preference hidden in here — and
the classification is what makes the choice reviewable.

The classification matters more than the count. Two sources disagreeing
because one is missing a session is a completely different finding from two
sources disagreeing by a factor that happens to equal a split ratio, and
collapsing them into "142 discrepancies" throws away the diagnosis.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import TYPE_CHECKING

from core.domain import Bar, CorporateActionType
from core.types import EntityRef

if TYPE_CHECKING:
    from core.store import BitemporalStore

#: Prices are stored to a few decimal places and the two vendors round
#: differently. Below this relative gap the sources are treated as agreeing.
DEFAULT_TOLERANCE = 0.005

#: A gap that lands within this much of a known split ratio is attributed to
#: adjustment convention rather than to a data error.
_RATIO_TOLERANCE = 0.02


class DiscrepancyKind(Enum):
    """Why two sources disagree. The diagnosis, not just the fact."""

    MISSING_IN_A = "missing_in_a"
    """Source B has the session, source A does not."""

    MISSING_IN_B = "missing_in_b"
    """Source A has the session, source B does not."""

    ADJUSTMENT_CONVENTION = "adjustment_convention"
    """The ratio between the two prices matches a known corporate action
    ratio. This is not a data error — it means one series is adjusted for an
    action and the other is not, which is a *reconciliation of conventions*
    and the single most likely disagreement between any two price vendors."""

    PRICE_MISMATCH = "price_mismatch"
    """The prices differ by more than tolerance and the gap is not explained
    by any known corporate action. This is the finding worth investigating —
    the others are mostly explicable."""

    STALE_PADDING = "stale_padding"
    """One source reports a session that did not trade — zero volume and a
    close repeating the previous session — while the other reports a real
    session with real volume.

    This is not a price disagreement and must not be counted as one. It is a
    *missing* observation wearing the costume of a present one, which is the
    more dangerous of the two: a gap is visible, a padded row is not. ADR
    0029 recorded Yahoo padding EGX holidays this way; the 2026-06-17 and
    2026-06-22 cases showed it also happens on sessions that genuinely
    traded, where EODHD reports multi-million-share volume on both days.

    Classified separately because the remedy differs. A price mismatch needs
    investigation; a padded row needs *exclusion*, and the bar already
    carries ``halt_flag`` so no return is computed across it."""

    VOLUME_MISMATCH = "volume_mismatch"
    """Prices agree but volumes do not. Common and usually benign (vendors
    count differently), recorded separately so it cannot mask a price
    problem."""


@dataclass(frozen=True)
class Discrepancy:
    effective_date: date
    kind: DiscrepancyKind
    value_a: float | None
    value_b: float | None
    relative_gap: float | None
    note: str = ""

    def summary(self) -> dict[str, object]:
        return {
            "date": self.effective_date.isoformat(),
            "kind": self.kind.value,
            "a": self.value_a,
            "b": self.value_b,
            "relative_gap": self.relative_gap,
            "note": self.note,
        }


@dataclass(frozen=True)
class ReconciliationReport:
    """The outcome of comparing two sources over their overlap.

    ``overlapping_days`` is reported alongside the discrepancy count because
    "3 disagreements" means something very different over 10 shared sessions
    than over 3,000.
    """

    source_a: str
    source_b: str
    overlapping_days: int
    only_in_a: int
    only_in_b: int
    discrepancies: list[Discrepancy] = field(default_factory=list)

    @property
    def agreement_rate(self) -> float:
        """Share of overlapping sessions with no price disagreement."""
        if self.overlapping_days == 0:
            return 0.0
        price_issues = sum(
            1
            for d in self.discrepancies
            if d.kind in (DiscrepancyKind.PRICE_MISMATCH, DiscrepancyKind.ADJUSTMENT_CONVENTION)
        )
        return 1.0 - price_issues / self.overlapping_days

    def counts_by_kind(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for discrepancy in self.discrepancies:
            counts[discrepancy.kind.value] = counts.get(discrepancy.kind.value, 0) + 1
        return counts

    @property
    def unexplained_price_mismatches(self) -> list[Discrepancy]:
        """The subset that a human should actually look at."""
        return [d for d in self.discrepancies if d.kind is DiscrepancyKind.PRICE_MISMATCH]

    @property
    def quarantined_dates(self) -> list[date]:
        """Sessions no research should use, because the sources disagree and
        nothing explains why.

        The alternative — picking a source, averaging, or widening the
        tolerance until the disagreement disappears — would *force*
        reconciliation, producing a series that looks clean and is not. A
        session where two independent vendors report materially different
        prices for a reason nobody has identified is not a price. It is an
        open question, and the honest representation of an open question is
        an exclusion plus a flag, not a number.

        These are not dropped from the store. The store is append-only and
        the evidence of the disagreement is the most valuable thing here;
        this list is what a caller must exclude, not what has been deleted.
        """
        return sorted(d.effective_date for d in self.unexplained_price_mismatches)

    def summary(self) -> dict[str, object]:
        return {
            "source_a": self.source_a,
            "source_b": self.source_b,
            "overlapping_days": self.overlapping_days,
            "only_in_a": self.only_in_a,
            "only_in_b": self.only_in_b,
            "agreement_rate": round(self.agreement_rate, 6),
            "counts_by_kind": self.counts_by_kind(),
            "unexplained_price_mismatches": len(self.unexplained_price_mismatches),
            "quarantined_dates": [d.isoformat() for d in self.quarantined_dates],
            "examples": [d.summary() for d in self.discrepancies[:20]],
            "policy": (
                "no source is preferred by this module; a caller that stores one must name it "
                "explicitly and this report is the record of what it chose over"
            ),
        }


def _explained_by_action(gap_ratio: float, known_ratios: list[float]) -> float | None:
    """The corporate-action ratio that explains ``gap_ratio``, if any.

    Checks the ratio and its reciprocal, since which source is adjusted
    determines the direction of the gap.
    """
    for ratio in known_ratios:
        if ratio <= 0:
            continue
        for candidate in (ratio, 1.0 / ratio):
            if abs(gap_ratio - candidate) <= _RATIO_TOLERANCE * candidate:
                return ratio
    return None


def _previous_bars(bars: list[Bar]) -> dict[date, Bar]:
    """Each session mapped to the one before it *within the same source*.

    Taken per source rather than from a shared calendar: whether a row is
    padded is a question about that vendor's own series.
    """
    ordered = sorted(bars, key=lambda bar: bar.effective_date)
    return {
        bar.effective_date: ordered[i - 1] for i, bar in enumerate(ordered) if i > 0
    }


def _stale_padded_side(
    a: Bar, b: Bar, previous_a: Bar | None, previous_b: Bar | None
) -> tuple[str, int] | None:
    """Which side, if either, is padding a non-observation.

    Requires all three signatures together — zero volume, a close identical
    to the previous session's, and real volume on the other side. Any one
    alone is ordinary: a genuinely untraded session has zero volume, and an
    unchanged close happens on its own.
    """
    if a.volume == 0 and b.volume > 0 and previous_a is not None:
        if a.close == previous_a.close:
            return ("a", b.volume)
    if b.volume == 0 and a.volume > 0 and previous_b is not None:
        if b.close == previous_b.close:
            return ("b", a.volume)
    return None


def reconcile_bars(
    bars_a: list[Bar],
    bars_b: list[Bar],
    source_a: str,
    source_b: str,
    known_split_ratios: list[float] | None = None,
    tolerance: float = DEFAULT_TOLERANCE,
) -> ReconciliationReport:
    """Compare two sources' bars over the dates they share.

    Sessions present in only one source are reported as coverage gaps rather
    than as price errors — a vendor missing a day is a different problem
    from a vendor pricing it differently.
    """
    ratios = known_split_ratios or []
    by_date_a = {bar.effective_date: bar for bar in bars_a}
    by_date_b = {bar.effective_date: bar for bar in bars_b}

    shared = sorted(set(by_date_a) & set(by_date_b))
    discrepancies: list[Discrepancy] = []
    prev_a = _previous_bars(bars_a)
    prev_b = _previous_bars(bars_b)

    for missing in sorted(set(by_date_b) - set(by_date_a)):
        discrepancies.append(
            Discrepancy(
                effective_date=missing,
                kind=DiscrepancyKind.MISSING_IN_A,
                value_a=None,
                value_b=by_date_b[missing].close,
                relative_gap=None,
                note=f"{source_a} has no session on this date",
            )
        )
    for missing in sorted(set(by_date_a) - set(by_date_b)):
        discrepancies.append(
            Discrepancy(
                effective_date=missing,
                kind=DiscrepancyKind.MISSING_IN_B,
                value_a=by_date_a[missing].close,
                value_b=None,
                relative_gap=None,
                note=f"{source_b} has no session on this date",
            )
        )

    for day in shared:
        a, b = by_date_a[day], by_date_b[day]
        if a.close <= 0 or b.close <= 0:
            continue
        gap = abs(a.close - b.close) / max(a.close, b.close)

        if gap > tolerance:
            padded = _stale_padded_side(a, b, prev_a.get(day), prev_b.get(day))
            if padded is not None:
                side, real = padded
                source = source_a if side == "a" else source_b
                counterpart = source_b if side == "a" else source_a
                discrepancies.append(
                    Discrepancy(
                        effective_date=day,
                        kind=DiscrepancyKind.STALE_PADDING,
                        value_a=a.close,
                        value_b=b.close,
                        relative_gap=gap,
                        note=(
                            f"{source} reports zero volume and the previous close; "
                            f"{counterpart} reports a real session of {real:,} shares. "
                            "Not a price disagreement — an absent observation presented "
                            "as a present one"
                        ),
                    )
                )
                continue

            explained = _explained_by_action(a.close / b.close, ratios)
            if explained is not None:
                discrepancies.append(
                    Discrepancy(
                        effective_date=day,
                        kind=DiscrepancyKind.ADJUSTMENT_CONVENTION,
                        value_a=a.close,
                        value_b=b.close,
                        relative_gap=gap,
                        note=(
                            f"ratio {a.close / b.close:.4f} matches the known corporate-action "
                            f"ratio {explained:g}; one series is adjusted for it and the other is not"
                        ),
                    )
                )
            else:
                discrepancies.append(
                    Discrepancy(
                        effective_date=day,
                        kind=DiscrepancyKind.PRICE_MISMATCH,
                        value_a=a.close,
                        value_b=b.close,
                        relative_gap=gap,
                        note="not explained by any known corporate action",
                    )
                )
        elif a.volume != b.volume and max(a.volume, b.volume) > 0:
            relative = abs(a.volume - b.volume) / max(a.volume, b.volume)
            if relative > tolerance:
                discrepancies.append(
                    Discrepancy(
                        effective_date=day,
                        kind=DiscrepancyKind.VOLUME_MISMATCH,
                        value_a=float(a.volume),
                        value_b=float(b.volume),
                        relative_gap=relative,
                        note="prices agree; volumes do not",
                    )
                )

    return ReconciliationReport(
        source_a=source_a,
        source_b=source_b,
        overlapping_days=len(shared),
        only_in_a=len(set(by_date_a) - set(by_date_b)),
        only_in_b=len(set(by_date_b) - set(by_date_a)),
        discrepancies=discrepancies,
    )


def reconcile_stored(
    store: "BitemporalStore",
    entity: EntityRef,
    asof: date,
    source_a: str,
    source_b: str,
    tolerance: float = DEFAULT_TOLERANCE,
) -> ReconciliationReport:
    """Reconcile two sources *as the store holds them*, positioned at ``asof``.

    Until ``Bar.source`` existed (ADR 0032) reconciliation could only run on
    two in-memory fetches, at the moment of ingestion, by whoever happened to
    be running both adapters. That is the wrong place for the only automated
    error detector this project has: it cannot be re-run, it cannot be run by
    a reviewer, and it says nothing about what the store actually contains
    afterwards. This runs it over stored data instead.

    The split ratios are read from the store at the same ``asof`` rather than
    supplied by the caller, so a discrepancy cannot be explained away by an
    action that was not yet public — the same knowledge-date gate the rest of
    the system uses.
    """
    bars_a = store.bars_asof(entity, asof=asof, source=source_a)
    bars_b = store.bars_asof(entity, asof=asof, source=source_b)

    actions = store.corporate_actions_asof(
        entity, asof=datetime.combine(asof, datetime.max.time())
    )
    ratios = [
        action.ratio_or_amount
        for action in actions
        if action.action_type
        in (CorporateActionType.STOCK_SPLIT, CorporateActionType.REVERSE_SPLIT)
        and action.ratio_or_amount is not None
    ]

    return reconcile_bars(
        bars_a,
        bars_b,
        source_a=source_a,
        source_b=source_b,
        known_split_ratios=ratios,
        tolerance=tolerance,
    )
