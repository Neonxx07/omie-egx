"""Ingestion completeness: every received row is accounted for, or the run fails.

ADR 0033 recorded a bug worth generalising rather than merely fixing. The
EODHD adapter silently discarded one row from every pull, and the reason it
survived for months is structural, not a matter of care:

**A silently dropped row is indistinguishable from a row that never
existed.** Nothing downstream can catch it. Cross-source reconciliation
cannot, because reconciliation compares what two sources were *asked for*;
a row neither source is asked about is invisible to it. The calendar check
cannot, because a missing session looks like a holiday. And the wrong figure
then propagated into the README, ``eodhd.md`` in two places, ADR 0027 and a
named constant before anybody noticed.

So the invariant is enforced at the only point where the information still
exists — inside the adapter, at parse time::

    rows_received == rows_accepted + rows_rejected

and a violation **raises**. It is deliberately not a warning. A warning is
what the previous behaviour effectively was: the drop was counted, in a field
nobody read, and the run reported success.

Every rejection carries the rule that rejected it and a redacted rendering of
what the row contained. "3 rows dropped" is not a diagnosis; it is the shape
of the thing that hid this bug in the first place.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from core.credentials import Secret, redact

#: Cap on retained rejection samples, so a wholly unexpected payload cannot
#: put an unbounded blob into the immutable experiment log. The *counts* are
#: never capped -- only the retained content.
MAX_RETAINED_SAMPLES = 50

MAX_SAMPLE_CHARS = 300


class IngestionIncomplete(Exception):
    """Rows went missing between receipt and accounting.

    Raised rather than logged. The whole point of the invariant is that this
    condition previously *did* get logged, into a field nobody read, while the
    run reported success.
    """


@dataclass(frozen=True)
class RowRejection:
    """One row that did not become a record, the rule, and its content."""

    rule: str
    """Which check rejected it. A stable identifier, not prose, so rejections
    can be grouped and counted across runs."""

    detail: str
    """Human-readable specifics for this row."""

    content: str
    """Redacted, truncated rendering of the row as received."""

    def summary(self) -> dict[str, object]:
        return {"rule": self.rule, "detail": self.detail, "content": self.content}


@dataclass
class CompletenessLedger:
    """Accounts for every row a fetch received.

    Not frozen: it is a tally kept during a parse. ``verify`` is the only way
    the numbers are allowed to leave it.
    """

    source: str
    secret: Secret | None = None
    received: int = 0
    accepted: int = 0
    rejections: list[RowRejection] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    _retained: int = 0

    def receive(self, count: int) -> None:
        """Record how many rows the vendor actually sent.

        Called once with the payload length, before parsing. Taking the count
        from the raw payload rather than accumulating it per iteration is
        deliberate: a loop that skips an element would also skip incrementing
        a counter, and the invariant would agree with itself while being
        wrong.
        """
        self.received += count

    def accept(self) -> None:
        self.accepted += 1

    def note(self, message: str) -> None:
        """Something worth recording that is not a rejection — a vendor
        message on a row whose data was still used, for instance."""
        self.notes.append(message)

    def reject(self, rule: str, detail: str, row: Any) -> None:
        self.rejections.append(
            RowRejection(rule=rule, detail=detail, content=self._render(row))
        )

    def _render(self, row: Any) -> str:
        if self._retained >= MAX_RETAINED_SAMPLES:
            return "<content not retained: sample cap reached>"
        self._retained += 1
        try:
            rendered = json.dumps(row, default=str, sort_keys=True)
        except (TypeError, ValueError):
            rendered = repr(row)
        if len(rendered) > MAX_SAMPLE_CHARS:
            rendered = rendered[:MAX_SAMPLE_CHARS] + "…"
        return redact(rendered, self.secret) if self.secret else rendered

    @property
    def rejected(self) -> int:
        return len(self.rejections)

    @property
    def unaccounted(self) -> int:
        return self.received - self.accepted - self.rejected

    def counts_by_rule(self) -> dict[str, int]:
        return dict(Counter(r.rule for r in self.rejections))

    def verify(self) -> None:
        """Raise unless every received row was accepted or explicitly rejected.

        Checks both directions. Over-accounting (more records than rows) is
        as much a defect as under-accounting: it means a row was counted
        twice, or a record was fabricated from nothing.
        """
        if self.unaccounted == 0:
            return

        direction = (
            f"{self.unaccounted} row(s) received but never accounted for"
            if self.unaccounted > 0
            else f"{-self.unaccounted} more record(s) than rows received"
        )
        raise IngestionIncomplete(
            f"{self.source}: ingestion completeness violated — {direction}. "
            f"received={self.received}, accepted={self.accepted}, "
            f"rejected={self.rejected}. Every row must be either stored or "
            f"explicitly rejected with a rule; a row that is silently dropped is "
            f"indistinguishable from one that never existed, and nothing downstream "
            f"can detect it (ADR 0034). Rules seen: {self.counts_by_rule() or '{}'}."
        )

    def summary(self) -> dict[str, object]:
        """The accounting, for the immutable experiment log."""
        return {
            "source": self.source,
            "rows_received": self.received,
            "rows_accepted": self.accepted,
            "rows_rejected": self.rejected,
            "rows_unaccounted": self.unaccounted,
            "complete": self.unaccounted == 0,
            "rejections_by_rule": self.counts_by_rule(),
            "rejection_samples": [r.summary() for r in self.rejections[:20]],
            "notes": self.notes,
        }
