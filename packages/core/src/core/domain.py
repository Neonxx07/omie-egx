"""Bitemporal domain tables (docs/BRIEF.md §1, Phase 1).

Every fact here carries ``effective_date`` (what it describes) and
``knowledge_date`` (when it became public) — the pair the store's asof
methods filter on.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

from core.types import Currency, EntityRef


@dataclass(frozen=True)
class Bar:
    """One OHLCV bar. ``halt_flag``/``limit_hit`` mark it as censored, not a
    return — a limit-locked or halted day must never be silently treated as a
    normal observation by a downstream model."""

    entity: EntityRef
    effective_date: date
    knowledge_date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    currency: Currency
    halt_flag: bool
    limit_hit: bool

    source: str
    """Which vendor or dataset this bar came from — e.g. ``EODHD``,
    ``YAHOO``, ``FIXTURE``.

    Required, with no default, so every construction site must say where its
    data came from. Outstanding since Phase 4a and added in ADR 0032: without
    it, reconciliation could only run over two in-memory fetches, never over
    what the store actually holds, and a store containing two vendors could
    not tell them apart."""

    def __post_init__(self) -> None:
        if not self.source.strip():
            raise ValueError(
                "Bar.source must name a vendor or dataset; an empty string satisfies "
                "the required-field rule while saying nothing, which is what the field "
                "exists to prevent (ADR 0032)."
            )


@dataclass(frozen=True)
class UniverseMembership:
    """Venue listing membership, point-in-time reconstructable.

    ``knowledge_date`` covers amendments too: a delisting recorded here is
    invisible to an asof query before the delisting itself was known, which
    is what keeps survivorship bias out of a universe reconstructed as of a
    past date.

    **Rows are full-state snapshots, not partial patches.** An amendment
    (e.g. recording a delisting) is a *new* row for the same entity with a
    later ``knowledge_date`` — but that new row must restate every field of
    the entity's current membership state, not just the field that changed.
    ``BitemporalStore.universe_asof`` keeps only the single most recently
    known row per entity and discards earlier ones entirely (see ADR 0010),
    so any field silently left at its default in an amendment row is lost,
    not inherited from the prior row. There are deliberately no defaults on
    ``delisted_at``/``delisting_reason``/``delisting_return`` — every
    construction site must decide their values explicitly, precisely so a
    caller can't accidentally "undelist" an entity by omission when writing
    an unrelated amendment.
    """

    entity: EntityRef
    listed_from: date
    knowledge_date: date
    delisted_at: date | None
    delisting_reason: str | None
    delisting_return: float | None

    sector: str | None
    """The venue's sector classification, as of this row's knowledge_date.

    A reclassification is a new snapshot row, like a delisting: sectors are
    revised, and a study that groups by *today's* sector silently regroups
    history. ``None`` means no source supplied one -- which is the honest
    state today, since no permitted source carries per-security sector for
    EGX (the daily report has sector aggregates only, and EODHD's symbol list
    has no sector field)."""

    suspended_at: date | None
    """When trading was suspended, if it was. Suspension is not delisting: a
    suspended security is still listed, still in the universe, and still has
    a price history either side of the gap. Conflating them would drop it
    from a universe it belonged to."""

    suspension_reason: str | None


class CorporateActionType(Enum):
    REGULAR_DIVIDEND = "regular_dividend"
    SPECIAL_DIVIDEND = "special_dividend"
    DIVIDEND_INCREASE = "dividend_increase"
    DIVIDEND_CUT = "dividend_cut"
    STOCK_SPLIT = "stock_split"
    REVERSE_SPLIT = "reverse_split"
    STOCK_REPURCHASE = "stock_repurchase"
    CAPITAL_INCREASE = "capital_increase"

    BONUS_ISSUE = "bonus_issue"
    """Reserves capitalised into share capital. Economically distinct from a
    split, which subdivides existing shares and changes nothing on the balance
    sheet. The price arithmetic coincides, which is why vendors conflate them
    -- but "how does the market react to a bonus issue" is a question that
    cannot be asked while they share a type, and on EGX it is the common one.

    **No permitted source distinguishes this today.** Yahoo and EODHD both
    report bonus issues as splits. A value of BONUS_ISSUE therefore means an
    authoritative source said so, not that this system inferred it."""

    RIGHTS_ISSUE = "rights_issue"
    """Distinct from CAPITAL_INCREASE, and the hardest action to adjust for:
    the ex-rights price drop is not a ratio. It depends on the subscription
    price and the subscription ratio together, so a vendor applying a naive
    ratio produces a wrong series that a ratio-matching detector cannot see
    (``egxdata.boundary`` searches for moves of R and 1/R; a TERP-implied move
    is neither)."""

    SUSPENSION = "suspension"
    """Not a price adjustment -- a censoring event. Belongs beside
    ``Bar.halt_flag`` rather than in an adjustment factor."""


@dataclass(frozen=True)
class CorporateAction:
    """Source: MCDR (docs/BRIEF.md §3). Required for a correct adjusted price
    series — an event study built without this is invalid.

    ``knowledge_date`` is a full timestamp, not just a date — see ADR 0013.
    An announcement made at 16:00 EGX time (after the 14:15 EET close) is
    knowable only from the *next* trading day on; same-day granularity alone
    can't express that, and it's exactly the kind of thing that shifts an
    event study's t=0 by one day.
    """

    entity: EntityRef
    action_type: CorporateActionType
    effective_date: date
    knowledge_date: datetime
    source: str
    ratio_or_amount: float | None = None

    announcement_date: datetime | None = None
    """When the issuer announced it, as distinct from when the market could
    act on it.

    Defaults to ``None`` rather than to ``knowledge_date``: for Egyptian
    disclosures the announcement, the regulator filing and the exchange's
    dissemination can differ by days, and copying one into the other would
    manufacture a precision nobody measured. Neither Yahoo nor EODHD supplies
    it, so it is ``None`` for every action currently in the store -- see
    docs/design/external-audit-2026-08.md §3.4."""

    ex_date: date | None = None
    """The first session trading without the entitlement.

    Distinct from ``effective_date``, which vendors use inconsistently: for a
    dividend the ex-date is what moves the price, and for a split the two
    usually coincide. Keeping them separate means a study never has to guess
    which one a vendor meant."""

    subscription_price: float | None = None
    """Rights issues only. Required with ``ratio_or_amount`` to compute a
    theoretical ex-rights price; without both, a rights issue cannot be
    adjusted for at all."""


@dataclass(frozen=True)
class ExtractedFact:
    """One number read out of one page of one document.

    This is the join between the government-document pipeline and the
    research engines, and it exists so that a figure appearing in an analysis
    can be walked back to the exact page it came from. Every field below is
    part of that chain; none is decoration.

    **Bitemporal, like everything else.** ``effective_date`` is the period the
    number describes; ``knowledge_date`` is when it became public. A revised
    statistic is a *new* fact with a later ``knowledge_date``, never an
    overwrite -- CAPMAS revises CPI, and a study positioned before the
    revision must see the original print.

    **Three dates, not two.** ``retrieval_date`` records when *we* fetched the
    document, which is neither of the above. A document published in March,
    describing January, downloaded in August, has three distinct dates, and
    collapsing any pair loses a real distinction: the gap between publication
    and retrieval is our own coverage lag, and it is the one thing that
    reveals a backfill.

    **``value`` is a float and ``unit`` is required.** A number without its
    unit is not a fact. Percent, EGP, EGP millions and tonnes have all
    appeared in the same Egyptian document.

    **``confidence`` is not optional and not defaulted.** A value read from a
    text layer and one guessed from pixels are different evidence, and the
    caller is the only stage that still knows which.
    """

    source: str
    """Which institution published it: ``CBE``, ``CAPMAS``, ``EGX``, ``FRA``."""

    document_url: str
    document_sha256: str
    """The bytes as received. Names change; digests do not, and this is what
    makes the citation checkable rather than merely plausible."""

    page: int
    """1-based, as printed. The page travels with the value, never beside it."""

    label: str
    """What the document called it, verbatim and untranslated."""

    value: float
    unit: str
    entity: EntityRef | None
    """The security or issuer, when the fact is about one. ``None`` for
    market-wide or macroeconomic figures."""

    effective_date: date
    knowledge_date: datetime
    retrieval_date: datetime

    extraction_method: str
    """``text_layer``, ``ocr``, or ``table``. Provenance of the reading
    itself, not of the document."""

    confidence: float
    """0.0-1.0. 1.0 for a value read from an embedded text layer; for OCR,
    the engine's own mean confidence rescaled. Never assumed."""

    publication_date: date | None = None
    """What the document states about itself, when it says. Distinct from
    ``knowledge_date``, which is when it became *knowable to us*."""

    page_label: str | None = None
    """The page number as printed, when it differs from the PDF index -- in
    the EGX daily report, printed "Page 1" is PDF page 3, and printed
    "Page 8" appears twice."""

    note: str | None = None

    def citation(self) -> str:
        """A one-line, checkable reference."""
        printed = f" (printed {self.page_label})" if self.page_label else ""
        return (
            f"{self.source} {self.document_url} p.{self.page}{printed} "
            f"sha256:{self.document_sha256[:12]} — {self.label} = "
            f"{self.value:g} {self.unit}"
        )


@dataclass(frozen=True)
class StructuralBreak:
    """Seed data only (docs/BRIEF.md §5) — every time-series model must be
    able to declare a break rather than modeling across it."""

    description: str
    starts: date
    knowledge_date: date
    ends: date | None = None


@dataclass(frozen=True)
class FinancialStatement:
    """As-first-reported. A restatement is a new row with a later
    ``knowledge_date`` — the store never overwrites one of these.

    ``knowledge_date`` is a full timestamp — see ADR 0013. A filing's
    publication time relative to market close determines which trading day
    an event study anchors t=0 on; a bare date can't express that.
    """

    entity: EntityRef
    fiscal_period: str
    effective_date: date
    knowledge_date: datetime
    currency: Currency
    line_items: dict[str, float]


@dataclass(frozen=True)
class MacroObservation:
    """One point in a macro/reference-price time series (FRED real yields,
    DXY, CPI; LBMA gold reference price; WGC central-bank purchases —
    docs/BRIEF.md §3). Deliberately generic across all three sources rather
    than a bespoke type per series, since they're structurally identical: an
    identified series, a value, a unit, and the same effective/knowledge
    split as everything else in this module.

    ``knowledge_date`` is a full timestamp and is the *publication* date —
    for FRED this is the series' own ``realtime_start`` (the vintage a value
    was first reported under, which may differ from today if the value was
    later revised), never "whenever our pipeline happened to fetch it". Two
    rows can share ``(series_id, effective_date)` with different
    ``knowledge_date``/``value`` — a revision, exactly like
    ``FinancialStatement``'s restatement pattern — and the store does not
    collapse them (see ADR 0018).
    """

    series_id: str
    source: str
    effective_date: date
    knowledge_date: datetime
    value: float
    unit: str


class RunKind(Enum):
    """Whether a logged run counts as a *trial* for multiple-testing
    purposes.

    Fetching data is not a hypothesis test; fitting a model or running a
    study is. Without this distinction a trial count would be inflated by
    every data refresh, and researchers would (rightly) stop believing it.

    Classified explicitly rather than inferred from ``model_id`` naming:
    guessing which runs count as trials is precisely the judgement that must
    not be guessable.
    """

    RESEARCH = "research"
    """A hypothesis test, model fit or study. Counts as a trial."""

    INGESTION = "ingestion"
    """Data acquisition. Does not count as a trial."""


@dataclass(frozen=True)
class ExperimentRun:
    """One immutable entry in the experiment log.

    ``docs/BRIEF.md`` §1 required this from Phase 1 so that early
    experiments would not go uncounted — "which defeats its entire purpose
    (multiple-testing correction)". As of Phase 4c it is finally *read*:
    ``core.trials.TrialLedger`` derives trial counts from it, and no caller
    may supply a trial count by hand.

    ``kind`` defaults to ``RESEARCH`` deliberately. An unclassified run
    should inflate the trial count rather than vanish from it — erring
    toward over-correction is the safe direction.
    """

    run_id: str
    timestamp: datetime
    model_id: str
    parameters: dict[str, Any]
    git_sha: str
    result: dict[str, Any]
    kind: RunKind = RunKind.RESEARCH
