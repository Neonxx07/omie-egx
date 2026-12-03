"""This project's candidate research lanes, declared from recorded facts.

Separated from ``router.py`` on purpose. That module is the mechanism and is
testable with invented lanes; this one is the *evidence*, and every gate
verdict below cites an ADR, an audit, or a computation over the store. When a
fact changes — a licence is granted, an artifact is reconstructed, a tier is
bought — the change belongs here, and the recommendation moves on its own.

**Nothing here is a score.** Each gate is a yes/no with a citation, and where
nobody has checked, the verdict is ``UNKNOWN``, which fails closed.

The MDE thresholds are the one place a judgement enters. They are declared
per lane, in named units, with provenance that says plainly when the number
is a routing convention rather than a result. That is deliberate: a judgement
written down where a reader can attack it is worth more than one dissolved
into a weight.
"""

from __future__ import annotations

from core.types import EntityRef
from research.router import (
    Blocker,
    BlockerKind,
    GateResult,
    GateStatus,
    ResearchLane,
    daily_return_sigma,
)

#: The instruments each lane would run over.
GOLD_PRICE = EntityRef(ticker="XAUUSD", venue="FOREX")
COMI = EntityRef(ticker="COMI", venue="EGX")
EGX_BENCHMARK = EntityRef(ticker="EGX30.INDX", venue="INDX")

#: Estimation window + the gap to the event, from ``EventStudyConfig``'s
#: defaults (t−250..t−31, event from t−10): 250 estimation sessions plus the
#: 21 sessions separating the windows. This is the floor for **one** event.
EVENT_STUDY_MIN_SESSIONS = 271

#: A year of daily observations, the standard estimation window in
#: ``docs/BRIEF.md`` §4, applied as the floor for a regime-conditioned fit.
MACRO_MIN_SESSIONS = 250


# ------------------------------------------------------------------- gold

GOLD_MACRO_VALUATION = ResearchLane(
    lane_id="gold.macro_valuation",
    question="Is gold trading away from what the macro state implies, by more than the model's own uncertainty?",
    gates=(
        GateResult(
            gate="legal_access",
            status=GateStatus.PASS,
            detail=(
                "FRED is published by the Federal Reserve Bank of St. Louis with no "
                "known restriction on redistributing derived statistics; the gold "
                "price comes from EODHD under a licence already assessed"
            ),
            evidence="docs/data-sources/fred.md (licence section); ADR 0026",
        ),
        GateResult(
            gate="leakage_coverage",
            status=GateStatus.PASS,
            detail=(
                "macro observations are covered by the leakage suite, and "
                "latest-known-at-asof was settled as the correct macro semantics"
            ),
            evidence="ADR 0020 (coverage gap identified and closed); ADR 0022",
        ),
        GateResult(
            gate="survivorship",
            status=GateStatus.PASS,
            detail="not applicable: one instrument, not a universe to reconstruct",
            evidence="structural — a commodity has no membership history",
        ),
        GateResult(
            gate="corporate_action_integrity",
            status=GateStatus.PASS,
            detail="not applicable: a commodity has no splits, dividends or rights issues",
            evidence="structural — no corporate actions exist for XAUUSD",
        ),
    ),
    blockers=(
        Blocker(
            kind=BlockerKind.ENGINEERING,
            description=(
                "FRED observations and the gold price are not persisted to a store, "
                "and catalog.py calls build_gold_view() with no store, so the page "
                "falls through to fixtures"
            ),
            action=(
                "Build tools/rebuild_gold_store.py to persist DFII10, DTWEXBGS, "
                "CPIAUCSL and XAUUSD.FOREX, then pass that store through "
                "research/catalog.py to build_gold_view()"
            ),
            evidence="packages/research/src/research/catalog.py:217; packages/gold/src/gold/research.py:187-188",
        ),
        Blocker(
            kind=BlockerKind.ENGINEERING,
            description=(
                "the gold price would have one wired source (EODHD), so no "
                "cross-source reconciliation is possible"
            ),
            action="Wire yfinance as a second gold price source and reconcile before use",
            evidence="docs/data-sources/eodhd.md §5 (single-source reconciliation gap); yfinance adopted per docs/research/README.md",
        ),
    ),
    n_required=MACRO_MIN_SESSIONS,
    mde_threshold=0.0004,
    mde_units="mean daily log return",
    threshold_provenance=(
        "declared for routing, not taken from an ADR: 0.0004/day is roughly 10% "
        "annualised, below which a divergence sits inside the interval widths the "
        "gold model already reports and would not change a conclusion. Open to "
        "revision; ADR 0023's near-unit-root caveat argues for widening it, not "
        "narrowing it."
    ),
    sample=daily_return_sigma(GOLD_PRICE),
)


# -------------------------------------------------------------------- EGX

EGX_EVENT_STUDY = ResearchLane(
    lane_id="egx.event_study",
    question="Do corporate actions move EGX prices, measured as CAAR against a benchmark?",
    gates=(
        GateResult(
            gate="legal_access",
            status=GateStatus.PASS,
            detail=(
                "prices come from EODHD under licence, not from the EGX website — "
                "it is the site's terms that prohibit archiving, not the vendor's"
            ),
            evidence="ADR 0026",
        ),
        GateResult(
            gate="leakage_coverage",
            status=GateStatus.PASS,
            detail="the event study engine reads bars through the bitemporal asof API",
            evidence="ADR 0027; leakage suite property tests",
        ),
        GateResult(
            gate="survivorship",
            status=GateStatus.FAIL,
            detail=(
                "no point-in-time EGX universe exists. EODHD's historical-constituents "
                "product covers S&P and Dow Jones only, and three ecosystem surveys "
                "found no open-source source. A universe from today's listings omits "
                "exactly the companies that failed"
            ),
            evidence="docs/data-sources/eodhd-tiers.md §5; docs/research/README.md",
        ),
        GateResult(
            gate="corporate_action_integrity",
            status=GateStatus.FAIL,
            detail=(
                "138 of 604 audited split events carry an adjustment artifact (23%), "
                "and only 14 are reconstructable with evidence in hand"
            ),
            evidence="docs/audits/2026-08-24-split-artifacts.md",
        ),
    ),
    blockers=(
        Blocker(
            kind=BlockerKind.PURCHASE,
            description=(
                "the benchmark holds far less history than one event needs, let alone "
                "a non-overlapping sample"
            ),
            action=(
                "Email support@eodhd.com asking how far back EGX30.INDX daily history "
                "goes, then buy 'EOD Historical Data — All World' if the answer is a "
                "decade or more"
            ),
            evidence="docs/data-sources/eodhd-tiers.md",
            cost_usd=199.0,
        ),
        Blocker(
            kind=BlockerKind.UNOBTAINABLE,
            description="no vendor sells a survivorship-free EGX universe at any tier",
            action=(
                "None available for purchase. The only identified route is written "
                "permission from EGX to archive daily reports — see "
                "egx.daily_report_archive"
            ),
            evidence="docs/data-sources/eodhd-tiers.md §5",
        ),
    ),
    n_required=EVENT_STUDY_MIN_SESSIONS,
    mde_threshold=0.0005,
    mde_units="mean daily abnormal return",
    threshold_provenance=(
        "declared for routing: 0.0005/day over a 41-session event window is a CAAR "
        "of about 2%, the smallest cumulative move that would be economically "
        "interesting for a corporate action. Not from an ADR."
    ),
    sample=daily_return_sigma(EGX_BENCHMARK),
)


EGX_DAILY_REPORT_ARCHIVE = ResearchLane(
    lane_id="egx.daily_report_archive",
    question="Can a survivorship-free EGX universe be reconstructed from archived daily reports?",
    gates=(
        GateResult(
            gate="legal_access",
            status=GateStatus.FAIL,
            detail=(
                "EGX's terms permit viewing and printing one copy for personal "
                "non-commercial use. Storing in an electronic retrieval system, "
                "creating derivative works and distributing are all prohibited — "
                "which covers a purely local archive, not merely publication"
            ),
            evidence="ADR 0026",
        ),
        GateResult(
            gate="leakage_coverage",
            status=GateStatus.UNKNOWN,
            detail=(
                "the parser writes JSON and CSV, not the bitemporal store, so parsed "
                "reports have never been exercised by the leakage suite"
            ),
            evidence="docs/design/path-to-first-signal.md §3",
        ),
        GateResult(
            gate="survivorship",
            status=GateStatus.PASS,
            detail=(
                "this is the one identified route that solves survivorship: a dated "
                "snapshot of the whole listed universe, where a delisted company "
                "simply stops appearing"
            ),
            evidence=(
                "docs/design/path-to-first-signal.md §3; parser reconciles to within 2 EGP "
                "of the market-wide turnover total"
            ),
        ),
        GateResult(
            gate="corporate_action_integrity",
            status=GateStatus.PASS,
            detail="the report carries the corporate-action calendar as published, unadjusted",
            evidence="packages/govdata/src/govdata/parsers/egx_daily.py",
        ),
    ),
    unblocks=("egx.event_study",),
    blockers=(
        Blocker(
            kind=BlockerKind.FREE_REQUEST,
            description="collecting daily without written permission is what the terms forbid",
            action="Write to info@egx.com.eg requesting written permission to archive daily reports for research",
            evidence="ADR 0026",
            cost_usd=0.0,
        ),
    ),
)


EGX_SOURCE_RECONCILIATION = ResearchLane(
    lane_id="egx.source_reconciliation",
    question="Do EODHD and Yahoo agree on COMI's daily closes, and where do they diverge?",
    gates=(
        GateResult(
            gate="legal_access",
            status=GateStatus.PASS,
            detail="both sources are already licensed and in use",
            evidence="ADR 0026 (EODHD); ADR 0029 (Yahoo adapter)",
        ),
        GateResult(
            gate="leakage_coverage",
            status=GateStatus.PASS,
            detail="a same-date comparison between two stored series involves no forward information",
            evidence="structural — reconciliation compares observations at identical effective dates",
        ),
        GateResult(
            gate="survivorship",
            status=GateStatus.PASS,
            detail="not applicable: one named instrument, no universe",
            evidence="structural",
        ),
        GateResult(
            gate="corporate_action_integrity",
            status=GateStatus.PASS,
            detail=(
                "not a precondition here — disagreement between sources is how "
                "adjustment artifacts are detected, so this lane produces the "
                "evidence the gate asks for rather than depending on it"
            ),
            evidence="docs/audits/2026-08-24-split-artifacts.md (the audit was built this way)",
        ),
    ),
    unblocks=("fx.official_rate_transactability", "egx.event_study"),
    blockers=(
        Blocker(
            kind=BlockerKind.ENGINEERING,
            description="the store holds COMI from EODHD only; the Yahoo series is not persisted alongside it",
            action="Extend tools/rebuild_store.py to persist the Yahoo COMI series, then reconcile per effective date",
            evidence="computed: store.sources_for(COMI) returns ['EODHD']",
        ),
    ),
    n_required=60,
    mde_threshold=0.001,
    mde_units="mean daily log return difference between sources",
    threshold_provenance=(
        "declared for routing: a systematic mean difference below 0.001/day between "
        "two vendors of the same instrument is within rounding and fixing-time "
        "convention, and would not indicate an adjustment error. Not from an ADR."
    ),
    sample=daily_return_sigma(COMI),
)


FX_OFFICIAL_RATE_TRANSACTABILITY = ResearchLane(
    lane_id="fx.official_rate_transactability",
    question="Does the premium of CIB's foreign lines over its local line, converted at the official rate, measure whether that rate is transactable?",
    gates=(
        GateResult(
            gate="legal_access",
            status=GateStatus.PASS,
            detail="COMI.EGX, USDEGP.FOREX and the depositary lines are all available under the EODHD licence",
            evidence="ADR 0026",
        ),
        GateResult(
            gate="leakage_coverage",
            status=GateStatus.PASS,
            detail="FX rates are stored bitemporally and resolved at query time, with no forward-fill",
            evidence="ADR 0036; core/numeraire.py FxSeries",
        ),
        GateResult(
            gate="survivorship",
            status=GateStatus.PASS,
            detail="not applicable: three named instruments, no universe",
            evidence="structural",
        ),
        GateResult(
            gate="corporate_action_integrity",
            status=GateStatus.FAIL,
            detail=(
                "the local leg is COMI, which carries an uncancelled 1.1000 split "
                "artifact at 2025-12-17 with a −7 session offset. That date is inside "
                "the stored window, so a spread computed across it would move for a "
                "reason that has nothing to do with the currency"
            ),
            evidence="docs/audits/2026-08-24-split-artifacts.md (reconstructable set)",
        ),
    ),
    blockers=(
        Blocker(
            kind=BlockerKind.ENGINEERING,
            description=(
                "COMI's 2025-12-17 artifact is one of the 14 the audit found "
                "reconstructable, so this is repairable with evidence already held"
            ),
            action=(
                "Reconstruct COMI's 2025-12-17 boundary from independent raw prices "
                "and record the correction, then re-run this lane's gate"
            ),
            evidence="docs/audits/2026-08-24-split-artifacts.md line 148",
        ),
        Blocker(
            kind=BlockerKind.ENGINEERING,
            description="the depositary lines (CBKD.LON, CIBEY) are not in the store",
            action="Persist CBKD.LON and CIBEY alongside COMI.EGX and USDEGP.FOREX",
            evidence="computed: neither ticker appears in the store",
        ),
    ),
)


#: Every lane the router considers. Order is irrelevant — the router sorts.
ALL_LANES: tuple[ResearchLane, ...] = (
    GOLD_MACRO_VALUATION,
    EGX_EVENT_STUDY,
    EGX_DAILY_REPORT_ARCHIVE,
    EGX_SOURCE_RECONCILIATION,
    FX_OFFICIAL_RATE_TRANSACTABILITY,
)
