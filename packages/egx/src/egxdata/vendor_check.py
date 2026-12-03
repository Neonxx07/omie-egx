"""Is a vendor's EGX price history good enough to use? Judged against EGX's own closes.

EGX's ``price-volume-points`` history (raw, unadjusted closes) is the ground
truth OMIE already holds for some securities. A vendor series is compared
with it session by session, and the verdict uses thresholds fixed here,
before any vendor data is seen:

* **agreement**: at least ``MIN_AGREEMENT`` of the sessions both hold have
  closes within ``CLOSE_TOLERANCE`` of each other;
* **completeness**: the vendor misses at most ``MAX_MISSING`` of EGX's
  sessions in the overlap period;
* **no invented sessions**: at most ``MAX_EXTRA`` of the vendor's sessions
  are ones EGX has no trade on.

A comparison never adjusts either side: both are raw closes. A vendor
"adjusted close" is not compared here, because EGX publishes none.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

__all__ = ["CLOSE_TOLERANCE", "MAX_EXTRA", "MAX_MISSING", "MIN_AGREEMENT", "SeriesCheck", "compare", "verdict"]

CLOSE_TOLERANCE = 0.005
MIN_AGREEMENT = 0.99
MAX_MISSING = 0.01
MAX_EXTRA = 0.01


@dataclass(frozen=True)
class SeriesCheck:
    name: str
    vendor_first: date | None
    reference_first: date | None
    overlap: int                         # sessions both hold, inside the shared period
    agree: int                           # of those, closes within CLOSE_TOLERANCE
    missing: int                         # EGX sessions in the shared period the vendor lacks
    extra: int                           # vendor sessions in the shared period EGX lacks
    worst: list[tuple[date, float, float]] = field(default_factory=list)   # (day, vendor, EGX), worst first

    @property
    def agreement(self) -> float | None:
        return self.agree / self.overlap if self.overlap else None

    @property
    def passed(self) -> bool:
        if not self.overlap:
            return False
        span = self.overlap + self.missing
        return (self.agree / self.overlap >= MIN_AGREEMENT and self.missing / span <= MAX_MISSING
                and self.extra / (self.overlap + self.extra) <= MAX_EXTRA)


def compare(name: str, vendor: dict[date, float], reference: dict[date, float], *, worst: int = 5) -> SeriesCheck:
    """Both series as {session: raw close}; only the period both cover is judged."""
    if not vendor or not reference:
        return SeriesCheck(name, min(vendor, default=None), min(reference, default=None), 0, 0, 0, 0)
    start, end = max(min(vendor), min(reference)), min(max(vendor), max(reference))
    v = {d: x for d, x in vendor.items() if start <= d <= end}
    r = {d: x for d, x in reference.items() if start <= d <= end}
    both = sorted(set(v) & set(r))
    gaps = sorted(((abs(v[d] / r[d] - 1), d) for d in both if r[d]), reverse=True)
    agree = sum(1 for g, _ in gaps if g <= CLOSE_TOLERANCE)
    return SeriesCheck(name, min(vendor), min(reference), len(both), agree, len(set(r) - set(v)),
                       len(set(v) - set(r)), [(d, v[d], r[d]) for g, d in gaps[:worst] if g > CLOSE_TOLERANCE])


def verdict(checks: list[SeriesCheck]) -> str:
    judged = [c for c in checks if c.overlap]
    if not judged:
        return "NO VERDICT: nothing overlapped"
    passed = sum(c.passed for c in judged)
    return ("PASS" if passed == len(judged) else "FAIL") + f": {passed} of {len(judged)} series meet every threshold"
