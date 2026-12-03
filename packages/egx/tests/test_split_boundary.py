"""The split-boundary detector, pinned against constructed series.

The defect this exists to find is ADR 0029's: a vendor whose price series
adjusts from one date while its corporate-action calendar reports another.
Each test builds a series where the answer is known by construction, so a
detector that stopped working would fail here rather than silently reporting
a clean universe.
"""

from datetime import date, datetime, timedelta

from core.domain import Bar, CorporateAction, CorporateActionType
from core.types import Currency, EntityRef
from egxdata.boundary import (
    BoundaryStatus,
    MIN_AUDITABLE_RATIO,
    audit_split_boundaries,
)

COMI = EntityRef(ticker="COMI", venue="EGX")
EGX_WEEKDAYS = frozenset({6, 0, 1, 2, 3})


def sessions(start: date, count: int) -> list[date]:
    days: list[date] = []
    day = start
    while len(days) < count:
        if day.weekday() in EGX_WEEKDAYS:
            days.append(day)
        day += timedelta(days=1)
    return days


def series(days: list[date], closes: list[float]) -> list[Bar]:
    return [
        Bar(
            entity=COMI,
            effective_date=day,
            knowledge_date=day,
            open=close, high=close, low=close, close=close,
            volume=1000, currency=Currency.EGP, halt_flag=False, limit_hit=False,
            source="YAHOO",
        )
        for day, close in zip(days, closes)
    ]


def split(day: date, ratio: float) -> CorporateAction:
    return CorporateAction(
        entity=COMI,
        action_type=CorporateActionType.STOCK_SPLIT,
        effective_date=day,
        knowledge_date=datetime.combine(day, datetime.min.time()),
        source="YAHOO",
        ratio_or_amount=ratio,
    )


DAYS = sessions(date(2025, 11, 3), 60)
ACTION_INDEX = 30
ACTION_DAY = DAYS[ACTION_INDEX]
RATIO = 1.1


def raw_prices() -> list[float]:
    """What the market actually did: flat, then a 1/ratio drop at the split."""
    return [100.0 if i < ACTION_INDEX else 100.0 / RATIO for i in range(len(DAYS))]


def adjusted_from(boundary_index: int) -> list[float]:
    """A vendor series that divides every price before ``boundary_index`` by
    the ratio — the definition of split adjustment, with the boundary made
    an explicit parameter so a misplaced one can be constructed."""
    return [
        price / RATIO if i < boundary_index else price
        for i, price in enumerate(raw_prices())
    ]


def test_a_correctly_adjusted_series_is_reported_aligned() -> None:
    """Boundary at the action date: the division cancels the raw drop
    exactly, the series is smooth, and there is nothing to report."""
    bars = series(DAYS, adjusted_from(ACTION_INDEX))

    findings = audit_split_boundaries("COMI", bars, [split(ACTION_DAY, RATIO)])

    assert len(findings) == 1
    assert findings[0].status is BoundaryStatus.ALIGNED
    assert findings[0].yahoo_boundary is None


def test_an_early_boundary_is_detected_and_located() -> None:
    """ADR 0029's defect, reconstructed: the vendor adjusts nine sessions
    before the action it reports."""
    early = ACTION_INDEX - 9
    bars = series(DAYS, adjusted_from(early))

    findings = audit_split_boundaries("COMI", bars, [split(ACTION_DAY, RATIO)])

    assert findings[0].status is BoundaryStatus.MISALIGNED
    assert findings[0].yahoo_boundary == DAYS[early]
    assert findings[0].gap_sessions == -9


def test_a_late_boundary_is_detected_too() -> None:
    late = ACTION_INDEX + 6
    bars = series(DAYS, adjusted_from(late))

    findings = audit_split_boundaries("COMI", bars, [split(ACTION_DAY, RATIO)])

    assert findings[0].status is BoundaryStatus.MISALIGNED
    assert findings[0].gap_sessions == 6


def test_a_ratio_too_small_to_separate_from_noise_is_not_reported_as_clean() -> None:
    """The distinction that keeps the audit honest: "we could not check" must
    not be reported as "we checked and it was fine"."""
    tiny = 1.01
    assert tiny < MIN_AUDITABLE_RATIO
    bars = series(DAYS, [100.0] * len(DAYS))

    findings = audit_split_boundaries("COMI", bars, [split(ACTION_DAY, tiny)])

    assert findings[0].status is BoundaryStatus.NOT_AUDITABLE
    assert findings[0].status is not BoundaryStatus.ALIGNED


def test_a_split_with_no_surrounding_sessions_is_not_auditable() -> None:
    bars = series(DAYS[:3], [100.0, 100.0, 100.0])

    findings = audit_split_boundaries("COMI", bars, [split(DAYS[40], RATIO)])

    assert findings[0].status is BoundaryStatus.NOT_AUDITABLE
    assert "no sessions on or after" in findings[0].note


def test_the_detector_does_not_correct_anything() -> None:
    """The audit is a report. A caller that wanted the prices fixed would
    have to decide which of the two dates is right, and nothing here does."""
    bars = series(DAYS, adjusted_from(ACTION_INDEX - 9))
    before = [bar.close for bar in bars]

    audit_split_boundaries("COMI", bars, [split(ACTION_DAY, RATIO)])

    assert [bar.close for bar in bars] == before


def test_ordinary_volatility_does_not_produce_a_false_boundary() -> None:
    """A series with realistic daily noise and a correctly placed boundary
    must not report a misalignment — otherwise a universe-wide run would be
    all false positives."""
    import random

    rng = random.Random(7)
    noisy = [price * (1.0 + rng.gauss(0.0, 0.015)) for price in adjusted_from(ACTION_INDEX)]
    bars = series(DAYS, noisy)

    findings = audit_split_boundaries("COMI", bars, [split(ACTION_DAY, RATIO)])

    assert findings[0].status is BoundaryStatus.ALIGNED


def test_a_series_never_adjusted_reports_uncancelled_not_a_boundary() -> None:
    """The raw drop is there, but nothing switches on. Claiming a boundary
    here would be inventing one."""
    bars = series(DAYS, raw_prices())

    findings = audit_split_boundaries("COMI", bars, [split(ACTION_DAY, RATIO)])

    assert findings[0].status is BoundaryStatus.UNCANCELLED
    assert findings[0].yahoo_boundary is None


def test_a_lone_ratio_sized_spike_is_ambiguous_not_a_boundary() -> None:
    """A volatile name can produce a ratio-sized move by trading alone. With
    no uncancelled action-date move to pair it with, the detector must not
    read it as an adjustment switch-on."""
    prices = adjusted_from(ACTION_INDEX)
    prices = [
        price * RATIO if i >= ACTION_INDEX + 15 else price
        for i, price in enumerate(prices)
    ]

    findings = audit_split_boundaries("COMI", series(DAYS, prices), [split(ACTION_DAY, RATIO)])

    assert findings[0].status is BoundaryStatus.AMBIGUOUS
    assert findings[0].yahoo_boundary is None


def test_two_candidate_boundaries_are_ambiguous_rather_than_tie_broken() -> None:
    prices = adjusted_from(ACTION_INDEX - 9)
    prices = [
        price * RATIO if i >= ACTION_INDEX + 12 else price
        for i, price in enumerate(prices)
    ]

    findings = audit_split_boundaries("COMI", series(DAYS, prices), [split(ACTION_DAY, RATIO)])

    assert findings[0].status is BoundaryStatus.AMBIGUOUS


def test_a_block_adjustment_is_reported_uncancelled_with_no_invented_boundary() -> None:
    """COMI's real 2025-12-17 split (ADR 0032), reconstructed in shape.
    Yahoo divided exactly 2025-12-08..2025-12-16 by 1.1 and left everything
    earlier alone. The block's later edge is invisible — the undivision
    cancels the market's own drop — so only the start shows.

    The requirement is that the audit reports what it can see and refuses to
    name a boundary it cannot locate.

    SYNTHETIC — not market data; mirrors the Yahoo COMI.CA series behaviour
    observed for 2025-12-01..2025-12-24 (same sessions, same 1.1 factor, same
    block placement) with round-number closes: raw prices near 110 before the
    split, the block at raw/1.1, and prices near 100 after it.
    """
    observed = [
        ("2025-12-01", 108.00), ("2025-12-02", 109.00), ("2025-12-03", 110.00),
        ("2025-12-04", 111.00), ("2025-12-07", 110.00),
        # the block: divided by 1.1 (raw 110.00, 110.55, 111.10, 110.00, ...)
        ("2025-12-08", 100.00), ("2025-12-09", 100.50), ("2025-12-10", 101.00),
        ("2025-12-11", 100.00), ("2025-12-14", 99.50), ("2025-12-15", 100.00),
        ("2025-12-16", 100.50),
        # the split itself, and after
        ("2025-12-17", 100.00), ("2025-12-18", 101.00), ("2025-12-21", 100.50),
        ("2025-12-22", 101.50), ("2025-12-23", 100.00), ("2025-12-24", 102.00),
    ]
    days = [date.fromisoformat(d) for d, _ in observed]
    bars = series(days, [c for _, c in observed])
    action = split(date(2025, 12, 17), 1.1)

    findings = audit_split_boundaries("COMI", bars, [action])

    assert findings[0].status is BoundaryStatus.UNCANCELLED
    assert findings[0].yahoo_boundary is None, "the block's later edge is unobservable"
    assert "bounded block" in findings[0].note
