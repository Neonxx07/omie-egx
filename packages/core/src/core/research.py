"""Shared research-page types (Phase 5).

The page shape from ``docs/BRIEF.md`` §5 — price, fair-value range, evidence,
historical event reactions, divergence, risks, what would invalidate this —
must be the *same* for every asset, whether or not the engines behind each
section exist yet.

That makes the **empty state a first-class type, not a null**. Today gold has
a valuation engine and COMI has none; tomorrow COMI gets one and some new
asset class has none. A section is therefore either a value or an
``Unavailable`` carrying the reason — there is no third state, so a page
cannot render a blank or a zero where an answer is missing.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from core.interpretation import DivergenceReading
from core.valuation import ValuationResult


class UnavailableReason(Enum):
    """*Why* a section is missing, which matters more than the fact of it.

    "Gold has no fundamentals" and "the equity model isn't written yet" are
    completely different statements about the system, and collapsing them
    into one blank space loses the distinction a reader most needs.
    """

    NOT_APPLICABLE = "not_applicable"
    """Structurally does not apply to this asset class. Not a gap — an
    answer. Fundamental analysis of gold is the example: it has no cash
    flows, which is precisely why its model is a macro-state model."""

    ENGINE_NOT_BUILT = "engine_not_built"
    """The analysis is meaningful for this asset but has not been built."""

    DATA_UNAVAILABLE = "data_unavailable"
    """The engine exists and works; the data it needs does not.

    Covers absent, not-permitted **and insufficient** data — a series that
    is 242 observations long where the method needs 250 belongs here, not
    under ``ENGINE_NOT_BUILT``. The distinction that matters to a reader is
    what would unblock it: writing code, or obtaining data. Quantity and
    absence both point at data, so they share a case, and ``blocked_by``
    carries the specifics.

    A separate case for "insufficient" was considered and rejected: every
    enum member is a concept each future contributor must learn and each
    renderer must handle distinctly, and that one would not change what
    anybody does.

    ``METHODOLOGICALLY_BLOCKED`` earns its place by that same test, and is
    the boundary of this one: there, obtaining more data does not help."""

    METHODOLOGICALLY_BLOCKED = "methodologically_blocked"
    """No obtainable code and no obtainable data would unblock it. The method
    itself has no valid construction available.

    **This member currently has no live instance, and that is deliberate.**
    It was introduced for the EGX event study's benchmark, and on closer
    reading that case is ``DATA_UNAVAILABLE``: the index symbol resolves, the
    history is short, and a paid tier fixes it. The member stays because the
    four reasons partition the question "why is there no value here?" by *what
    would unblock it* — code, data, nothing obtainable, or nothing because it
    is not a gap — and a partition with a missing case forces the next
    ambiguous section into the wrong bucket. Which is precisely what happened
    before it existed.

    That it has no instance today is itself informative: every gap in this
    system right now is fixable by writing code or obtaining data.

    Do not reach for this to convey that alternatives were tried and
    rejected. That is what ``rejected_alternatives`` is for (ADR 0034), and
    conflating the two is the mistake that put the benchmark here in the first
    place. Kept distinct from ``ENGINE_NOT_BUILT`` because the engine is built
    and tested, and telling
    a reader otherwise would invite them to rewrite working code.

    A renderer must handle it differently too: this case has a *measured*
    account of what was tried and why it was rejected, and suppressing that
    would leave the page looking like an unfinished feature rather than a
    stated methodological limit."""


@dataclass(frozen=True)
class RejectedAlternative:
    """A way of proceeding that was considered and closed off.

    Its own type rather than prose inside ``explanation``, because the three
    parts get used differently: a reader needs the *name* to recognise the
    idea they were about to have, the *reason* to know why it fails, and the
    *evidence* to check the claim rather than take it on trust.

    ``evidence`` is what makes this more than an opinion. "Rejected because it
    seemed unsound" and "rejected because it produced CAAR up to +26% on
    zero-effect worlds" are different statements, and only the second survives
    somebody deciding to try it anyway.
    """

    name: str
    why_rejected: str
    evidence: str


@dataclass(frozen=True)
class Unavailable:
    """A section that has no value, and the honest reason.

    ``explanation`` is written for a non-technical reader and is shown
    verbatim. ``blocked_by`` names the concrete thing that would change the
    answer, so the page states a path rather than only a limitation.

    ``reason`` answers exactly one question — *what would unblock this?* — and
    nothing else may be smuggled into it. ``rejected_alternatives`` carries
    the shortcuts a reader might otherwise reach for.

    The rule exists because these two entangled once already and will again.
    The benchmark was classified ``METHODOLOGICALLY_BLOCKED`` in order to make
    the page mention that a synthetic index and mean-adjusted returns had both
    been rejected. That is a real thing the page must say, but encoding it in
    the *reason* made the reason wrong: a paid data tier does unblock the
    benchmark, so the reason is ``DATA_UNAVAILABLE``. One field, one question
    (ADR 0034).
    """

    reason: UnavailableReason
    explanation: str
    blocked_by: str | None = None

    rejected_alternatives: tuple[RejectedAlternative, ...] = ()
    """Ways of proceeding that are closed, with the evidence that closed them.

    Not decoration and not a caveat list. A reader told only "not enough
    data" will reach for whichever substitution looks cheapest, which for an
    event study means dropping the benchmark or building an index from
    today's listings — the two things measured to be unsafe. Stating the gap
    without stating the closed doors invites exactly the wrong next step."""


@dataclass(frozen=True)
class ProvenanceItem:
    """One displayed quantity and where it came from, so §9's "every
    displayed number traces to a source" is satisfiable field by field."""

    label: str
    detail: str


@dataclass(frozen=True)
class DataSource:
    """What the numbers on this page actually are.

    ``is_real`` is deliberately required rather than defaulted. Everything in
    the repository today is synthetic (``fixtures/README.md``), and a page
    that does not say so invites a reader to mistake a seeded random walk for
    a market.
    """

    is_real: bool
    label: str
    detail: str


@dataclass(frozen=True)
class PriceSummary:
    """Raw price history, with enough shape to be read honestly.

    ``halted_days`` / ``limit_hit_days`` are surfaced because on EGX they are
    censored observations rather than returns (``docs/BRIEF.md`` §1), and
    ``largest_gap_days`` because a fixture assembled from separate historical
    windows is not a continuous series and must not look like one.
    """

    latest_close: float
    currency: str
    latest_date: date
    first_date: date
    n_observations: int
    halted_days: int
    limit_hit_days: int
    largest_gap_days: int
    is_continuous: bool
    """False when the series is assembled from separate windows rather than
    being one run of consecutive trading days. The threshold lives here
    rather than in the UI: deciding what counts as a break is a judgement
    about the data, not about layout."""

    closes: list[float]
    dates: list[date]

    latest_close_usd: float | None = None
    """The latest close in USD, when an EGP/USD rate exists for that exact
    session. ``None`` means no rate was available -- never a carried-forward
    one, because the days without a rate are disproportionately the days
    around a disruption."""

    fx_rate_used: float | None = None
    fx_rate_date: date | None = None
    fx_source: str | None = None

    period_return_egp: float | None = None
    period_return_usd: float | None = None
    fx_effect: float | None = None
    """How much of the difference between the two returns is the currency
    alone. ``docs/BRIEF.md`` §1 requires both numeraires, always: between
    2016 and 2024 the pound lost more than four fifths of its dollar value, so a nominal
    EGP return over any long EGX window is not merely imprecise in USD terms
    -- it can have the opposite sign."""

    numeraire_note: str | None = None
    """Why the USD side is absent, when it is."""


@dataclass(frozen=True)
class ValuationSection:
    """A completed valuation, plus its plain-language reading."""

    result: ValuationResult
    reading: DivergenceReading
    regime_plain: str


@dataclass(frozen=True)
class AssetResearchView:
    """One asset's research page. Identical shape for every asset.

    The engine-backed sections are ``X | Unavailable``. The three sections
    with no engine anywhere in v0.1 are typed as plain ``Unavailable``
    deliberately: inventing an ``EventEvidence`` type before the event study
    exists would be scaffolding ahead of the phase that defines it
    (``docs/BRIEF.md`` §10). When Phase 4b lands, that annotation widens.
    """

    symbol: str
    display_name: str
    venue: str
    asof: date
    data_source: DataSource

    price: PriceSummary | Unavailable
    valuation: ValuationSection | Unavailable
    fundamental_evidence: Unavailable
    event_evidence: Unavailable
    historical_event_reactions: Unavailable

    risks: list[str]
    invalidations: list[str] | Unavailable
    provenance: list[ProvenanceItem]
    run_id: str | None
