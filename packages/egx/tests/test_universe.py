"""Point-in-time universe reconstruction.

Every report here is synthetic and built in-process. That is the point of
taking reports through a Protocol rather than importing the parser: a
delisting can be *planted* and the reconstruction checked against a known
answer, which is not possible with real documents where nobody knows the
answer in advance.

The scenarios are the ones that break naive implementations: a listing that
appears mid-series, one that vanishes, a rename, two companies printed under
one name, a date with no report, and a name nothing in the registry covers.
"""

from datetime import date

import pytest

from egxdata.universe import (
    Confidence,
    ObservationType,
    PointInTimeUniverse,
    UniverseEventType,
    normalize_name,
    observations_from_report,
    resolve_identity,
)


class FakeStock:
    def __init__(self, name: str, *, volume: float | None = 1000.0,
                 listed: float | None = 1_000_000.0, market: str = "MAIN") -> None:
        self.name = name
        self.market = market
        self.currency = "EGP"
        self.close = 10.0
        self.volume_traded = volume
        self.listed_shares = listed


class FakeProvenance:
    def __init__(self, trading_date: date, sha: str) -> None:
        self.trading_date = trading_date
        self.sha256 = sha
        self.source_path = f"/archive/{sha[:8]}.pdf"


class FakeReport:
    def __init__(self, trading_date: date, names: list[str], sha: str | None = None,
                 stocks: list[FakeStock] | None = None) -> None:
        self._provenance = FakeProvenance(trading_date, sha or f"sha{trading_date.isoformat()}")
        self._stocks = stocks if stocks is not None else [FakeStock(n) for n in names]

    @property
    def provenance(self) -> FakeProvenance:
        return self._provenance

    @property
    def stocks(self) -> list[FakeStock]:
        return self._stocks


#: A registry standing in for egxdata.symbols, so these tests do not break
#: when a real mapping is added.
KNOWN = {
    normalize_name("Alpha Holding"): "ALPH",
    normalize_name("Beta Industries"): "BETA",
    normalize_name("Gamma Bank"): "GAMM",
}

# EGX trades Sun-Thu. These are consecutive trading days.
D1, D2, D3 = date(2026, 9, 6), date(2026, 9, 7), date(2026, 9, 8)
D4, D5, D6 = date(2026, 9, 9), date(2026, 9, 10), date(2026, 9, 13)
D7, D8 = date(2026, 9, 14), date(2026, 9, 15)
ALL_DATES = [D1, D2, D3, D4, D5, D6, D7, D8]


# ------------------------------------------------------- identity resolution


def test_normalisation_folds_case_punctuation_and_spacing() -> None:
    assert normalize_name("  Alpha   Holding, S.A.E. ") == "ALPHA HOLDING S A E"


def test_normalisation_does_not_strip_legal_suffixes() -> None:
    """Two companies can differ by exactly 'Holding'. A normaliser that
    removes it turns a distinction into a silent collision."""
    assert normalize_name("Alpha") != normalize_name("Alpha Holding")


def test_exact_match_resolves_and_near_match_does_not() -> None:
    resolved, candidates = resolve_identity("Alpha Holding", KNOWN)
    assert resolved == "ALPH" and candidates == ()

    resolved, candidates = resolve_identity("Alpha Holdings Group", KNOWN)
    assert resolved is None
    assert candidates and candidates[0][0] == "ALPH"


def test_near_matches_are_reported_but_never_applied() -> None:
    """The failure this prevents: a 67%-similar name silently becoming a
    resolved security."""
    ingest = observations_from_report(FakeReport(D1, ["Alpha Holdings Group"]), KNOWN)
    assert len(ingest.unresolved) == 1
    unresolved = ingest.unresolved[0]
    assert unresolved.candidates[0][0] == "ALPH"
    assert "not applied" in unresolved.reason
    assert all(o.security_id is None for o in ingest.observations)


def test_unresolved_identities_are_carried_not_dropped() -> None:
    ingest = observations_from_report(FakeReport(D1, ["Alpha Holding", "Totally Unknown Co"]), KNOWN)
    assert len(ingest.unresolved) == 1
    assert {o.raw_name for o in ingest.observations} == {"Alpha Holding", "Totally Unknown Co"}
    unknown = [o for o in ingest.observations if o.raw_name == "Totally Unknown Co"]
    assert all(o.confidence is Confidence.UNKNOWN for o in unknown)


# --------------------------------------------- the four observation types


def test_observation_types_are_not_interchangeable() -> None:
    """Printed, traded and listed are three different claims."""
    stocks = [
        FakeStock("Alpha Holding", volume=0.0, listed=5_000.0),   # present, untraded
        FakeStock("Beta Industries", volume=900.0, listed=None),  # traded, no listed shares
    ]
    ingest = observations_from_report(FakeReport(D1, [], stocks=stocks), KNOWN)
    kinds = {(o.security_id, o.observation_type) for o in ingest.observations}
    assert ("ALPH", ObservationType.OBSERVED_IN_REPORT) in kinds
    assert ("ALPH", ObservationType.LISTED_ACTIVE) in kinds
    assert ("ALPH", ObservationType.TRADED_ON_DATE) not in kinds
    assert ("BETA", ObservationType.TRADED_ON_DATE) in kinds
    assert ("BETA", ObservationType.LISTED_ACTIVE) not in kinds


def test_index_membership_has_no_source_and_is_never_asserted() -> None:
    """The parser reads index quotes, not constituents. Nothing may
    manufacture membership from a listing."""
    universe = PointInTimeUniverse()
    universe.ingest(FakeReport(D1, ["Alpha Holding"]), KNOWN)
    assert universe.asof(D1, ObservationType.INDEX_CONSTITUENT) == ()


# ------------------------------------------------------- planted scenarios


def _series(universe: PointInTimeUniverse, membership: dict[date, list[str]]) -> None:
    for day, names in membership.items():
        universe.ingest(FakeReport(day, names), KNOWN)


def test_planted_new_listing_is_detected_as_first_observed() -> None:
    universe = PointInTimeUniverse()
    _series(universe, {
        d: (["Alpha Holding"] + (["Gamma Bank"] if d >= D5 else [])) for d in ALL_DATES
    })
    first = [e for e in universe.events()
             if e.event_type is UniverseEventType.FIRST_OBSERVED and e.security_id == "GAMM"]
    assert len(first) == 1
    assert first[0].asof_date == D5
    assert first[0].confidence is Confidence.VERIFIED
    assert "GAMM" not in universe.asof(D4)
    assert "GAMM" in universe.asof(D5)


def test_planted_delisting_is_suspected_not_asserted() -> None:
    universe = PointInTimeUniverse()
    _series(universe, {
        d: (["Alpha Holding"] + (["Beta Industries"] if d <= D3 else [])) for d in ALL_DATES
    })
    suspected = [e for e in universe.events()
                 if e.event_type is UniverseEventType.SUSPECTED_DELISTING]
    assert [e.security_id for e in suspected] == ["BETA"]
    assert suspected[0].asof_date == D3
    assert suspected[0].confidence is Confidence.INFERRED
    assert "Suspected only" in suspected[0].evidence


def test_a_single_absence_is_never_a_delisting() -> None:
    """Requirement: never infer a delisting because a security missed one
    report. Suspension, thin trading and a parser gap all look like this."""
    universe = PointInTimeUniverse()
    _series(universe, {
        d: (["Alpha Holding"] + ([] if d == D4 else ["Beta Industries"])) for d in ALL_DATES
    })
    assert not [e for e in universe.events()
                if e.event_type is UniverseEventType.SUSPECTED_DELISTING]


def test_a_gap_that_closes_is_an_absence_run_not_a_delisting() -> None:
    absent = {D3, D4, D5, D6, D7}
    universe = PointInTimeUniverse()
    _series(universe, {
        d: (["Alpha Holding"] + ([] if d in absent else ["Beta Industries"])) for d in ALL_DATES
    })
    kinds = {e.event_type for e in universe.events() if e.security_id == "BETA"}
    assert UniverseEventType.ABSENCE_RUN in kinds
    assert UniverseEventType.SUSPECTED_DELISTING not in kinds


def test_planted_ticker_or_name_change_surfaces_as_an_identity_conflict() -> None:
    """A rename reaches one canonical id from two printed names. Reported,
    never auto-merged: the benign cause is a rename and the dangerous one is
    a mis-resolution, and they look the same from here."""
    known = dict(KNOWN)
    known[normalize_name("Alpha Holding S.A.E.")] = "ALPH"
    universe = PointInTimeUniverse()
    for day in ALL_DATES[:4]:
        universe.ingest(FakeReport(day, ["Alpha Holding"]), known)
    for day in ALL_DATES[4:]:
        universe.ingest(FakeReport(day, ["Alpha Holding S.A.E."]), known)

    conflicts = universe.identity_conflicts()
    assert len(conflicts) == 1 and conflicts[0].startswith("ALPH")
    assert any(e.event_type is UniverseEventType.IDENTITY_CONFLICT for e in universe.events())


def test_planted_duplicate_company_names_are_reported() -> None:
    universe = PointInTimeUniverse()
    universe.ingest(
        FakeReport(D1, ["Alpha Holding", "Alpha Holding", "Beta Industries"]), KNOWN
    )
    coverage = universe.coverage()
    assert coverage.duplicate_names == ("ALPHA HOLDING",)
    assert any(e.event_type is UniverseEventType.DUPLICATE_IDENTITY for e in universe.events())


def test_planted_missing_report_is_unaccounted_not_missing() -> None:
    """EGX has no calendar in exchange_calendars, so a holiday and a
    collection gap are indistinguishable. The weaker word is the true one."""
    universe = PointInTimeUniverse()
    _series(universe, {d: ["Alpha Holding"] for d in ALL_DATES if d != D3})
    unaccounted = universe.unaccounted_weekdays()
    assert D3 in unaccounted
    assert all(d.weekday() not in (4, 5) for d in unaccounted)


def test_weekend_days_are_never_counted_as_unaccounted() -> None:
    universe = PointInTimeUniverse()
    _series(universe, {d: ["Alpha Holding"] for d in (D1, D8)})
    # 2026-09-11 is a Friday and 2026-09-12 a Saturday.
    assert date(2026, 9, 11) not in universe.unaccounted_weekdays()
    assert date(2026, 9, 12) not in universe.unaccounted_weekdays()


# ------------------------------------------------------------ asof semantics


def test_asof_is_exact_and_never_carries_forward() -> None:
    """Carrying a universe forward would resurrect delisted companies on
    dates nobody observed."""
    universe = PointInTimeUniverse()
    universe.ingest(FakeReport(D1, ["Alpha Holding"]), KNOWN)
    assert universe.asof(D1) == ("ALPH",)
    assert universe.asof(D2) == ()


def test_ingesting_the_same_document_twice_is_idempotent() -> None:
    universe = PointInTimeUniverse()
    report = FakeReport(D1, ["Alpha Holding"], sha="identical")
    universe.ingest(report, KNOWN)
    universe.ingest(FakeReport(D1, ["Alpha Holding"], sha="identical"), KNOWN)
    assert universe.coverage().n_documents == 1


def test_every_observation_names_its_source_document() -> None:
    universe = PointInTimeUniverse()
    universe.ingest(FakeReport(D1, ["Alpha Holding"], sha="abc123def456"), KNOWN)
    assert all(o.source_document == "abc123def456" for o in universe.observations())
    assert all(o.evidence.strip() for o in universe.observations())


# ----------------------------------------------------------------- coverage


def test_empty_universe_fails_closed() -> None:
    coverage = PointInTimeUniverse().coverage()
    assert coverage.n_documents == 0
    assert coverage.materially_reduces_survivorship is False
    assert "NO COVERAGE" in coverage.verdict()


def test_a_handful_of_reports_is_not_material() -> None:
    """One report is a snapshot and eight are an anecdote. The bar is a
    trading year, because that is what one event study event needs."""
    universe = PointInTimeUniverse()
    _series(universe, {d: ["Alpha Holding"] for d in ALL_DATES})
    coverage = universe.coverage()
    assert coverage.resolution_rate == 1.0
    assert coverage.materially_reduces_survivorship is False
    assert "NOT YET MATERIAL" in coverage.verdict()
    assert "only 8 report dates" in coverage.verdict()


def test_low_resolution_blocks_materiality_even_with_many_dates() -> None:
    """Covering a year of dates while resolving nothing is not a universe."""
    universe = PointInTimeUniverse()
    for offset in range(400):
        day = date.fromordinal(date(2024, 1, 1).toordinal() + offset)
        if day.weekday() in (4, 5):
            continue
        universe.ingest(FakeReport(day, ["Unregistered Company"]), KNOWN)
    coverage = universe.coverage()
    assert coverage.n_documents >= 250
    assert coverage.resolution_rate == 0.0
    assert coverage.materially_reduces_survivorship is False
    assert "resolve to a verified identity" in coverage.verdict()


def test_coverage_summary_distinguishes_verified_inferred_and_unknown() -> None:
    universe = PointInTimeUniverse()
    _series(universe, {
        d: (["Alpha Holding", "Mystery Co"] + (["Beta Industries"] if d <= D2 else []))
        for d in ALL_DATES
    })
    confidences = {e.confidence for e in universe.events()}
    assert Confidence.VERIFIED in confidences
    assert Confidence.INFERRED in confidences
    summary = universe.coverage().summary()
    assert summary["unresolved_observations"] > 0
    assert summary["suspected_delistings"]
