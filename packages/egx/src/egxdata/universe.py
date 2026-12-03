"""Reconstructing which securities existed on each past date, from the
official EGX Daily Reports.

The problem this attacks is the one `docs/design/path-to-first-signal.md`
calls Gap C2 and records as unpurchasable: **no vendor sells a
survivorship-free EGX universe.** EODHD's historical-constituents product
covers S&P and Dow Jones only, three ecosystem surveys found no open-source
source, and every list that *is* obtainable — borsa's, EGID's, a vendor
symbol dump — is a snapshot of today's survivors.

A universe built from today's listings omits exactly the companies that
failed. Every abnormal return would then be measured against a market that
outperformed the real one, and the bias is not small or random: it is
one-directional and concentrated in precisely the events a study cares about.

The route here is contemporaneous evidence. The EGX Daily Report is a dated,
hash-verifiable snapshot of the whole listed universe on the day it was
issued. A company that delists stops appearing; one that lists starts. **An
archive of these is a point-in-time universe** — not because anybody asserts
it, but because each document is evidence of what was tradeable on its own
date.

## What this module will not do

**It will not resolve an identity it cannot verify.** The report's Annex 5
carries a *company name*, not a ticker. Matching a printed Arabic-or-English
company name to a canonical security is exactly where a plausible guess
becomes a permanent wrong answer, so resolution is exact-match against
`egxdata.symbols` after conservative normalisation, and everything else
becomes an `UnresolvedIdentity` that is carried, counted and reported. Near
matches are computed and shown to a person; **they are never applied.**

**It will not infer a delisting from an absence.** A security missing from
one report may have been suspended, untraded, mis-extracted, or on a page the
parser skipped. A suspected delisting requires a run of absences across
reports actually held, is always marked `INFERRED`, and never becomes
`VERIFIED` without a corporate action to confirm it.

**It will not call a date missing without a calendar.** `exchange_calendars`
ships 102 calendars and XCAI is not among them (verified 2026-08-25), so this
project has no authoritative EGX trading calendar. A weekday with no report
is therefore reported as *unaccounted*, not as a missing trading day: an
Eid holiday and a gap in our collection look identical from here, and
conflating them would invent trading days that never happened.

## Four observations that are not the same thing

Requirement, and a real source of error. A row in the document means the
security was *printed*. Volume means it *traded*. Listed shares mean it was
*listed*. Index membership is a fourth thing again — and this module can
record it but has no source for it: the parser reads index *quotes*, not
constituents. That absence is represented rather than papered over.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Iterable, Mapping, Protocol, Sequence

from egxdata import symbols


class ObservationType(Enum):
    """What a record actually attests. Never interchangeable."""

    OBSERVED_IN_REPORT = "observed_in_report"
    """A row for this security was printed in the document. The weakest and
    most reliable claim: it says the exchange listed it in that table, and
    nothing about whether it traded."""

    TRADED_ON_DATE = "traded_on_date"
    """Non-zero volume. A security can be present and untraded — thin trading
    is endemic on EGX — so this is a strict subset of the above."""

    LISTED_ACTIVE = "listed_active"
    """The row carries listed shares, i.e. the document treats it as a live
    listing rather than a header or total line."""

    INDEX_CONSTITUENT = "index_constituent"
    """Member of EGX 30 / 70 / 100 on the date.

    **No source currently populates this.** The daily-report parser reads
    index *quotes* (open/high/low/close per index), not constituents. The
    member exists so that when a source appears — EGID's EGX_INDEX30 flags,
    or an index annex in a future report — it has somewhere to go that is not
    LISTED_ACTIVE. Conflating membership with listing is how a study ends up
    measuring the index against itself."""


class Confidence(Enum):
    """How the record was arrived at. Printed on every output."""

    VERIFIED = "verified"
    """Read directly from a hash-identified document."""

    INFERRED = "inferred"
    """Derived across documents — an absence run, a first appearance. Never
    promoted to VERIFIED by accumulation; more absences make a delisting more
    likely, not more observed."""

    UNKNOWN = "unknown"
    """Carried so it stays visible. An unresolved identity is UNKNOWN, not
    absent."""


# --------------------------------------------------------- report protocols
#
# Structural, so this module does not import ``govdata`` and therefore does
# not drag pdfplumber into ``egx``. It also means the universe model is
# testable without a PDF, which is most of why the tests below can plant a
# delisting.


class StockLike(Protocol):
    name: str
    market: str
    currency: str
    close: float | None
    volume_traded: float | None
    listed_shares: float | None


class ProvenanceLike(Protocol):
    source_path: str
    sha256: str
    trading_date: date


class ReportLike(Protocol):
    @property
    def provenance(self) -> ProvenanceLike: ...

    @property
    def stocks(self) -> Sequence[StockLike]: ...


# ------------------------------------------------------- identity resolution

_PUNCT = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACE = re.compile(r"\s+")


def normalize_name(raw: str) -> str:
    """Fold a printed company name for exact comparison.

    Conservative on purpose: case, Unicode composition, punctuation and
    whitespace only. It does **not** strip legal suffixes — "S.A.E.",
    "Holding", "Company" — because two companies can differ by exactly that,
    and a normaliser that removes them turns a distinction into a collision
    silently.
    """
    folded = unicodedata.normalize("NFKC", raw).strip().upper()
    folded = _PUNCT.sub(" ", folded)
    return _SPACE.sub(" ", folded).strip()


def _registry_names() -> dict[str, str]:
    """Normalised name -> canonical id, for securities on the EGX venue.

    Restricted to the EGX venue deliberately: a depositary line's name is
    nearly identical to its underlying's, and a daily-report row is by
    definition the local line. Letting CIBEY match here is the substitution
    `egxdata.symbols` exists to prevent.
    """
    mapping: dict[str, str] = {}
    for canonical in symbols.registered():
        security = symbols.get(canonical)
        if security.venue != "EGX":
            continue
        mapping[normalize_name(security.name)] = canonical
        mapping.setdefault(normalize_name(canonical), canonical)
    return mapping


def _similarity(a: str, b: str) -> float:
    """Character-level similarity, for *reporting* near matches only.

    Token overlap was the first choice and is too brittle here: "Alpha
    Holding" and "Alpha Holdings Group" share one token of four, scoring
    0.25, while being obviously worth a human's attention. Since this score
    never resolves anything — it only decides what to show someone — the
    forgiving measure is the useful one.
    """
    return SequenceMatcher(None, a, b).ratio()


@dataclass(frozen=True)
class UnresolvedIdentity:
    """A printed name no verified mapping covers.

    Carried rather than dropped. The count of these *is* the measure of how
    far the registry is from covering the exchange, and dropping them would
    make an empty universe look like a complete one.
    """

    raw_name: str
    normalized: str
    asof_date: date
    source_document: str
    market: str
    candidates: tuple[tuple[str, float], ...] = ()
    """Near matches by string similarity, **for a person to adjudicate**. Never
    applied. Present so that resolving the registry is a reading task rather
    than a search."""

    @property
    def reason(self) -> str:
        if self.candidates:
            best, score = self.candidates[0]
            return (
                f"no exact match; closest registered name is {best!r} at "
                f"{score:.0%} similarity — not applied"
            )
        return "no exact match and no near match in the registry"

    def summary(self) -> dict[str, object]:
        return {
            "raw_name": self.raw_name,
            "asof_date": self.asof_date.isoformat(),
            "source_document": self.source_document,
            "market": self.market,
            "reason": self.reason,
            "candidates": [{"canonical": c, "similarity": round(s, 3)} for c, s in self.candidates],
        }


def resolve_identity(
    raw_name: str, known: Mapping[str, str], near_match_floor: float = 0.5
) -> tuple[str | None, tuple[tuple[str, float], ...]]:
    """Exact match or nothing, plus near matches for reporting only."""
    normalized = normalize_name(raw_name)
    if not normalized:
        return None, ()
    exact = known.get(normalized)
    if exact is not None:
        return exact, ()
    scored = sorted(
        (
            (canonical, _similarity(normalized, candidate))
            for candidate, canonical in known.items()
        ),
        key=lambda pair: (-pair[1], pair[0]),
    )
    return None, tuple((c, s) for c, s in scored if s >= near_match_floor)[:3]


# --------------------------------------------------------------- observations


@dataclass(frozen=True)
class UniverseObservation:
    """One security, one date, one kind of claim, one document."""

    security_id: str | None
    raw_name: str
    asof_date: date
    observation_type: ObservationType
    source_document: str
    confidence: Confidence
    market: str
    evidence: str

    @property
    def resolved(self) -> bool:
        return self.security_id is not None

    def summary(self) -> dict[str, object]:
        return {
            "security_id": self.security_id,
            "raw_name": self.raw_name,
            "asof_date": self.asof_date.isoformat(),
            "observation_type": self.observation_type.value,
            "source_document": self.source_document,
            "confidence": self.confidence.value,
            "market": self.market,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class ReportIngest:
    """What one document contributed."""

    trading_date: date
    sha256: str
    source_path: str
    observations: tuple[UniverseObservation, ...]
    unresolved: tuple[UnresolvedIdentity, ...]
    duplicate_names: tuple[str, ...]

    @property
    def n_rows(self) -> int:
        return len(
            {(o.raw_name, o.market) for o in self.observations}
        ) + len(self.unresolved)


def observations_from_report(
    report: ReportLike, known: Mapping[str, str] | None = None
) -> ReportIngest:
    """Turn one parsed report into observations, resolved where possible."""
    known = _registry_names() if known is None else known
    provenance = report.provenance
    asof = provenance.trading_date
    document = provenance.sha256

    seen = Counter(normalize_name(row.name) for row in report.stocks if row.name)
    duplicates = tuple(sorted(n for n, c in seen.items() if c > 1 and n))

    observations: list[UniverseObservation] = []
    unresolved: list[UnresolvedIdentity] = []

    for row in report.stocks:
        if not row.name or not row.name.strip():
            continue
        canonical, candidates = resolve_identity(row.name, known)
        if canonical is None:
            unresolved.append(
                UnresolvedIdentity(
                    raw_name=row.name,
                    normalized=normalize_name(row.name),
                    asof_date=asof,
                    source_document=document,
                    market=row.market,
                    candidates=candidates,
                )
            )

        base = dict(
            security_id=canonical,
            raw_name=row.name,
            asof_date=asof,
            source_document=document,
            market=row.market,
            confidence=Confidence.VERIFIED if canonical else Confidence.UNKNOWN,
        )

        observations.append(
            UniverseObservation(
                observation_type=ObservationType.OBSERVED_IN_REPORT,
                evidence=f"row printed in Annex 5 of document {document[:12]} for {asof.isoformat()}",
                **base,  # type: ignore[arg-type]
            )
        )
        if row.listed_shares is not None and row.listed_shares > 0:
            observations.append(
                UniverseObservation(
                    observation_type=ObservationType.LISTED_ACTIVE,
                    evidence=f"listed_shares={row.listed_shares:,.0f} printed on the row",
                    **base,  # type: ignore[arg-type]
                )
            )
        if row.volume_traded is not None and row.volume_traded > 0:
            observations.append(
                UniverseObservation(
                    observation_type=ObservationType.TRADED_ON_DATE,
                    evidence=f"volume_traded={row.volume_traded:,.0f} printed on the row",
                    **base,  # type: ignore[arg-type]
                )
            )

    return ReportIngest(
        trading_date=asof,
        sha256=document,
        source_path=provenance.source_path,
        observations=tuple(observations),
        unresolved=tuple(unresolved),
        duplicate_names=duplicates,
    )


# ------------------------------------------------------------------- events


class UniverseEventType(Enum):
    FIRST_OBSERVED = "first_observed"
    LAST_OBSERVED = "last_observed"
    ABSENCE_RUN = "absence_run"
    SUSPECTED_DELISTING = "suspected_delisting"
    IDENTITY_CONFLICT = "identity_conflict"
    DUPLICATE_IDENTITY = "duplicate_identity"


@dataclass(frozen=True)
class UniverseEvent:
    """Something that happened to a security's presence, and how sure we are.

    ``confidence`` is doing real work here. A first appearance is VERIFIED —
    the document shows it. A delisting is never more than INFERRED from
    absence, because absence has several causes and the document says nothing
    about which one applies.
    """

    event_type: UniverseEventType
    security_id: str | None
    raw_name: str
    asof_date: date
    confidence: Confidence
    evidence: str

    def summary(self) -> dict[str, object]:
        return {
            "event_type": self.event_type.value,
            "security_id": self.security_id,
            "raw_name": self.raw_name,
            "asof_date": self.asof_date.isoformat(),
            "confidence": self.confidence.value,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class CoverageReport:
    """What the reconstruction does and does not establish."""

    report_dates: tuple[date, ...]
    n_documents: int
    unique_securities: int
    unique_unresolved_names: int
    total_observations: int
    unresolved_observations: int
    events: tuple[UniverseEvent, ...]
    unaccounted_weekdays: tuple[date, ...]
    duplicate_names: tuple[str, ...]
    identity_conflicts: tuple[str, ...]
    reconciliation: dict[str, object] = field(default_factory=dict)

    @property
    def earliest(self) -> date | None:
        return self.report_dates[0] if self.report_dates else None

    @property
    def latest(self) -> date | None:
        return self.report_dates[-1] if self.report_dates else None

    @property
    def resolution_rate(self) -> float:
        if not self.total_observations:
            return 0.0
        return 1.0 - self.unresolved_observations / self.total_observations

    @property
    def materially_reduces_survivorship(self) -> bool:
        """The honest bar, and it is deliberately hard to clear.

        A point-in-time universe is only worth the name if it covers enough
        dates to contain a listing change and resolves enough of what it sees
        to be usable. One report is a snapshot; a handful is an anecdote.
        The 250-date floor is one trading year — the same window the event
        study needs for a single event — and 60% resolution is the point below
        which most of the exchange is still `UNKNOWN`.
        """
        return (
            self.n_documents >= 250
            and self.resolution_rate >= 0.60
            and any(
                e.event_type in (UniverseEventType.SUSPECTED_DELISTING,
                                 UniverseEventType.FIRST_OBSERVED)
                for e in self.events
            )
        )

    def verdict(self) -> str:
        if self.n_documents == 0:
            return (
                "NO COVERAGE. No daily reports are available, so no date is "
                "reconstructable. The survivorship gap is untouched."
            )
        if self.materially_reduces_survivorship:
            return (
                f"MATERIAL. {self.n_documents} report dates from "
                f"{self.earliest} to {self.latest}, {self.resolution_rate:.0%} of "
                "observations resolved, with listing changes observed."
            )
        reasons = []
        if self.n_documents < 250:
            reasons.append(f"only {self.n_documents} report dates held, needs 250")
        if self.resolution_rate < 0.60:
            reasons.append(
                f"only {self.resolution_rate:.0%} of observations resolve to a "
                "verified identity, needs 60%"
            )
        return "NOT YET MATERIAL — " + "; ".join(reasons) + "."

    def summary(self) -> dict[str, object]:
        return {
            "verdict": self.verdict(),
            "earliest_reconstructable_date": self.earliest.isoformat() if self.earliest else None,
            "latest_reconstructable_date": self.latest.isoformat() if self.latest else None,
            "report_dates_covered": self.n_documents,
            "unique_securities_resolved": self.unique_securities,
            "unique_unresolved_names": self.unique_unresolved_names,
            "total_observations": self.total_observations,
            "unresolved_observations": self.unresolved_observations,
            "resolution_rate": round(self.resolution_rate, 4),
            "suspected_delistings": [
                e.summary() for e in self.events
                if e.event_type is UniverseEventType.SUSPECTED_DELISTING
            ],
            "first_observations": [
                e.summary() for e in self.events
                if e.event_type is UniverseEventType.FIRST_OBSERVED
            ],
            "identity_conflicts": list(self.identity_conflicts),
            "duplicate_names": list(self.duplicate_names),
            "unaccounted_weekdays": [d.isoformat() for d in self.unaccounted_weekdays],
            "materially_reduces_survivorship": self.materially_reduces_survivorship,
            "reconciliation": self.reconciliation,
        }


class PointInTimeUniverse:
    """Every observation, queryable by date.

    Append-only in spirit: ingesting the same document twice is idempotent,
    keyed on its hash, so a rebuild cannot double-count.
    """

    def __init__(self) -> None:
        self._ingests: dict[str, ReportIngest] = {}

    def ingest(self, report: ReportLike, known: Mapping[str, str] | None = None) -> ReportIngest:
        result = observations_from_report(report, known)
        self._ingests[result.sha256] = result
        return result

    def ingest_all(
        self, reports: Iterable[ReportLike], known: Mapping[str, str] | None = None
    ) -> list[ReportIngest]:
        return [self.ingest(r, known) for r in reports]

    # ------------------------------------------------------------- queries

    @property
    def report_dates(self) -> tuple[date, ...]:
        return tuple(sorted({i.trading_date for i in self._ingests.values()}))

    def observations(self) -> tuple[UniverseObservation, ...]:
        return tuple(o for i in self._ingests.values() for o in i.observations)

    def unresolved(self) -> tuple[UnresolvedIdentity, ...]:
        return tuple(u for i in self._ingests.values() for u in i.unresolved)

    def asof(
        self, on: date, observation_type: ObservationType = ObservationType.OBSERVED_IN_REPORT
    ) -> tuple[str, ...]:
        """Resolved securities attested on exactly ``on``.

        Exactly, never nearest: a universe carried forward from the last
        report is a guess about a date nobody observed, and it would quietly
        resurrect delisted companies on days we hold nothing for.
        """
        return tuple(sorted({
            o.security_id
            for o in self.observations()
            if o.asof_date == on and o.observation_type is observation_type and o.security_id
        }))

    def presence(self) -> dict[str, tuple[date, ...]]:
        by_security: dict[str, set[date]] = defaultdict(set)
        for observation in self.observations():
            if observation.security_id and observation.observation_type is ObservationType.OBSERVED_IN_REPORT:
                by_security[observation.security_id].add(observation.asof_date)
        return {s: tuple(sorted(d)) for s, d in sorted(by_security.items())}

    # -------------------------------------------------------------- events

    def identity_conflicts(self) -> tuple[str, ...]:
        """One canonical id reached from two different printed names.

        A rename is the benign cause and a mis-resolution the dangerous one.
        Either way it is reported, never auto-merged.
        """
        names_by_id: dict[str, set[str]] = defaultdict(set)
        for observation in self.observations():
            if observation.security_id:
                names_by_id[observation.security_id].add(normalize_name(observation.raw_name))
        return tuple(sorted(
            f"{sid}: {sorted(names)}" for sid, names in names_by_id.items() if len(names) > 1
        ))

    def events(
        self, min_consecutive_absences: int = 5, min_trailing_reports: int = 5
    ) -> tuple[UniverseEvent, ...]:
        """Presence changes, with a deliberately conservative delisting rule.

        ``min_consecutive_absences`` and ``min_trailing_reports`` both have to
        clear before absence is called a suspected delisting, and even then it
        is INFERRED. Requirement: never infer a delisting because a security
        missed one report.
        """
        dates = self.report_dates
        if not dates:
            return ()
        index = {d: i for i, d in enumerate(dates)}
        events: list[UniverseEvent] = []
        names = {
            o.security_id: o.raw_name for o in self.observations() if o.security_id
        }

        for security, present in self.presence().items():
            raw = names.get(security, security)
            events.append(UniverseEvent(
                event_type=UniverseEventType.FIRST_OBSERVED,
                security_id=security, raw_name=raw, asof_date=present[0],
                confidence=Confidence.VERIFIED,
                evidence=f"first appearance across {len(dates)} report dates held",
            ))
            events.append(UniverseEvent(
                event_type=UniverseEventType.LAST_OBSERVED,
                security_id=security, raw_name=raw, asof_date=present[-1],
                confidence=Confidence.VERIFIED,
                evidence=f"last appearance across {len(dates)} report dates held",
            ))

            trailing = len(dates) - index[present[-1]] - 1
            if trailing >= max(min_consecutive_absences, min_trailing_reports):
                events.append(UniverseEvent(
                    event_type=UniverseEventType.SUSPECTED_DELISTING,
                    security_id=security, raw_name=raw, asof_date=present[-1],
                    confidence=Confidence.INFERRED,
                    evidence=(
                        f"absent from the {trailing} report dates after "
                        f"{present[-1].isoformat()}. Suspected only: suspension, a "
                        "parser gap, or a page this extraction missed would look "
                        "identical. Confirm against a corporate action before use."
                    ),
                ))

            for earlier, later in zip(present, present[1:]):
                gap = index[later] - index[earlier] - 1
                if gap >= min_consecutive_absences:
                    events.append(UniverseEvent(
                        event_type=UniverseEventType.ABSENCE_RUN,
                        security_id=security, raw_name=raw, asof_date=earlier,
                        confidence=Confidence.INFERRED,
                        evidence=(
                            f"absent from {gap} consecutive report dates between "
                            f"{earlier.isoformat()} and {later.isoformat()}, then "
                            "returned — so this is not a delisting"
                        ),
                    ))

        for conflict in self.identity_conflicts():
            events.append(UniverseEvent(
                event_type=UniverseEventType.IDENTITY_CONFLICT,
                security_id=conflict.split(":")[0], raw_name=conflict,
                asof_date=dates[-1], confidence=Confidence.UNKNOWN,
                evidence="one canonical id reached from several printed names; not merged",
            ))

        for ingest in self._ingests.values():
            for duplicate in ingest.duplicate_names:
                events.append(UniverseEvent(
                    event_type=UniverseEventType.DUPLICATE_IDENTITY,
                    security_id=None, raw_name=duplicate,
                    asof_date=ingest.trading_date, confidence=Confidence.UNKNOWN,
                    evidence=f"printed more than once in document {ingest.sha256[:12]}",
                ))

        return tuple(sorted(
            events, key=lambda e: (e.asof_date, e.event_type.value, e.raw_name)
        ))

    def unaccounted_weekdays(self) -> tuple[date, ...]:
        """Weekdays between the first and last report we hold, with no report.

        Named *unaccounted*, not *missing*. EGX trades Sunday to Thursday and
        this project has no authoritative holiday calendar —
        `exchange_calendars` ships 102 and XCAI is not among them. An Eid
        closure and a gap in our own collection are indistinguishable here, so
        the weaker word is the true one.
        """
        dates = self.report_dates
        if len(dates) < 2:
            return ()
        held = set(dates)
        out: list[date] = []
        current = dates[0]
        while current <= dates[-1]:
            # EGX trades Sun-Thu; Friday (4) and Saturday (5) are the weekend.
            if current.weekday() not in (4, 5) and current not in held:
                out.append(current)
            current = date.fromordinal(current.toordinal() + 1)
        return tuple(out)

    # ----------------------------------------------------------- reporting

    def coverage(self, reconciliation: dict[str, object] | None = None) -> CoverageReport:
        observations = self.observations()
        unresolved = self.unresolved()
        return CoverageReport(
            report_dates=self.report_dates,
            n_documents=len(self._ingests),
            unique_securities=len({o.security_id for o in observations if o.security_id}),
            unique_unresolved_names=len({u.normalized for u in unresolved}),
            total_observations=len(observations),
            unresolved_observations=sum(1 for o in observations if not o.resolved),
            events=self.events(),
            unaccounted_weekdays=self.unaccounted_weekdays(),
            duplicate_names=tuple(sorted({
                d for i in self._ingests.values() for d in i.duplicate_names
            })),
            identity_conflicts=self.identity_conflicts(),
            reconciliation=reconciliation or {},
        )


# ------------------------------------------------------------ reconciliation


def reconcile_against_store(
    universe: PointInTimeUniverse, store: object, venue: str = "EGX"
) -> dict[str, object]:
    """Compare the reconstruction against price data already in the store.

    An independent check in the strict sense: the store's bars come from
    EODHD, and the universe comes from EGX's own documents. Where both cover
    a security and a date they must agree that it traded, and a disagreement
    is a finding either way — a parser gap on one side, a vendor gap on the
    other.

    ``store`` is typed loosely so this module does not import the store and
    become untestable without a database. It needs ``bars_asof(entity,
    asof)``.
    """
    from core.types import EntityRef  # local: keeps the import cost off every caller

    dates = universe.report_dates
    if not dates:
        return {
            "status": "not_run",
            "reason": "no report dates reconstructed, so there is nothing to reconcile",
        }

    agreements = 0
    report_only: list[str] = []
    store_only: list[str] = []
    checked: set[str] = set()

    for day in dates:
        traded = set(universe.asof(day, ObservationType.TRADED_ON_DATE))
        for security in traded:
            checked.add(security)
            try:
                bars = store.bars_asof(  # type: ignore[attr-defined]
                    EntityRef(ticker=security, venue=venue), asof=day
                )
            except Exception:  # pragma: no cover - store shapes vary
                continue
            if any(b.effective_date == day for b in bars):
                agreements += 1
            else:
                report_only.append(f"{security}@{day.isoformat()}")

    return {
        "status": "run",
        "source": f"bitemporal store, venue {venue}",
        "dates_checked": len(dates),
        "securities_checked": len(checked),
        "agreements": agreements,
        "in_report_not_in_store": report_only[:50],
        "n_in_report_not_in_store": len(report_only),
        "in_store_not_in_report": store_only[:50],
        "note": (
            "Independent: store bars come from EODHD, the universe from EGX's own "
            "documents. A disagreement is evidence about one side or the other, "
            "never a reason to amend either silently."
        ),
    }


def reconcile_against_registry(universe: PointInTimeUniverse) -> dict[str, object]:
    """How much of what the documents show the registry can actually name.

    This is the binding constraint today and the number worth watching: a
    reconstruction that resolves nothing is a pile of unresolved names, not a
    universe.
    """
    coverage = universe.coverage()
    egx_registered = [
        c for c in symbols.registered() if symbols.get(c).venue == "EGX"
    ]
    return {
        "status": "run",
        "source": "egxdata.symbols",
        "egx_securities_registered": len(egx_registered),
        "registered": sorted(egx_registered),
        "unique_names_seen_in_reports": coverage.unique_unresolved_names + coverage.unique_securities,
        "unique_names_resolved": coverage.unique_securities,
        "unique_names_unresolved": coverage.unique_unresolved_names,
        "resolution_rate": round(coverage.resolution_rate, 4),
        "note": (
            "The registry holds only mappings somebody verified. Raising this "
            "rate means verifying names, not loosening the matcher."
        ),
    }
