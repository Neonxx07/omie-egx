"""The asset catalogue and research-view composition (Phase 5).

Answers "which assets exist?" and "what does this asset's page contain?" so
that the UI never has to. Which engines apply to which asset is a research
decision, not a rendering one.

**The empty state is the interesting part of this module.** Gold has a
valuation engine; COMI has none, and will show a page that is mostly
"unavailable". That is the correct and intended output, not a degraded one —
it is what every asset class looks like before its engines exist, and the
reasons it gives are the useful content.
"""

from dataclasses import dataclass
from datetime import date, datetime

from core.fixtures import load_bars
from core.research import (
    RejectedAlternative,
    AssetResearchView,
    DataSource,
    PriceSummary,
    ProvenanceItem,
    Unavailable,
    UnavailableReason,
    ValuationSection,
)
from core.store import BitemporalStore
from core.numeraire import (
    EGP_PER_USD,
    ConvertedReturn,
    ConvertedValue,
    FxSeries,
    convert_amount,
    convert_return,
)
from core.types import Currency, EntityRef
from core.valuation import ValuationResult
from eventstudy.events import EventStudyConfig
from gold.research import build_research_view as build_gold_view

GOLD_SYMBOL = "GOLD"
COMI_SYMBOL = "COMI"

#: The EGX market index an event study would measure abnormal returns
#: against. No such series exists in any data source connected so far --
#: naming it here is what lets the page check for it rather than assert its
#: absence.
_EGX_BENCHMARK = EntityRef(ticker="EGX30", venue="EGX")

# A weekend plus a holiday run is an ordinary gap; anything beyond this means
# the series is stitched from separate windows and must not be read as one
# continuous history. Both fixture series are in fact discontinuous.
_MAX_ORDINARY_GAP_DAYS = 14


@dataclass(frozen=True)
class AssetDescriptor:
    """What the search/select list shows before a page is built."""

    symbol: str
    display_name: str
    venue: str
    has_research_engine: bool
    summary: str


_CATALOGUE: tuple[AssetDescriptor, ...] = (
    AssetDescriptor(
        symbol=GOLD_SYMBOL,
        display_name="Gold",
        venue="XAU",
        has_research_engine=True,
        summary="Macro-state valuation model",
    ),
    AssetDescriptor(
        symbol=COMI_SYMBOL,
        display_name="Commercial International Bank",
        venue="EGX",
        has_research_engine=False,
        summary="Price history only — no research engine yet",
    ),
)

# Every asset in this repository is backed by synthetic fixtures. Stated per
# asset rather than once globally, because the moment one asset gains a real
# feed the distinction has to be visible per page, not assumed.
_FIXTURE_SOURCE_GOLD = DataSource(
    is_real=False,
    label="Synthetic fixture data — not real market data",
    detail=(
        "Prices are a seeded random walk committed to this repository for development and testing "
        "(fixtures/README.md). They are not real gold prices, and no number on this page is a "
        "statement about the actual gold market."
    ),
)

_FIXTURE_SOURCE_COMI = DataSource(
    is_real=False,
    label="Synthetic fixture data — not real EGX market data",
    detail=(
        "COMI is a real EGX-listed ticker, but these prices are synthetic — a seeded random walk "
        "committed for development (fixtures/README.md). Real EODHD data exists and can be loaded "
        "with a store; this page is not showing it."
    ),
)

LICENSED_SOURCE_COMI = DataSource(
    is_real=True,
    label="Real EGX prices, licensed from EODHD — not for public display",
    detail=(
        "End-of-day prices under the repository owner's EODHD subscription. EODHD's terms permit "
        "storing, manipulating and analysing this data locally, and prohibit "
        "'selling, reselling, retransmitting, redistributing, displaying, or granting access' to "
        "it. **Displaying is prohibited by name**, so this page must not be deployed publicly "
        "while it shows these prices (ADR 0026, GOVERNANCE.md §5). Storage is subscription-bound: "
        "the data must be deleted within one month of the subscription lapsing."
    ),
)


def list_assets() -> list[AssetDescriptor]:
    """Every asset that can be looked up, in display order."""
    return list(_CATALOGUE)


def find_asset(symbol: str) -> AssetDescriptor | None:
    return next((a for a in _CATALOGUE if a.symbol == symbol), None)


def _fx_series(store: BitemporalStore, asof: date) -> FxSeries:
    """EGP/USD as knowable at ``asof``. Empty when none is loaded."""
    observations = store.macro_observations_asof(
        EGP_PER_USD, asof=datetime.combine(asof, datetime.max.time())
    )
    return FxSeries.from_observations(list(observations))


def _price_summary(store: BitemporalStore, entity: EntityRef, asof: date) -> PriceSummary | Unavailable:
    bars = store.bars_asof(entity, asof=asof)
    if not bars:
        return Unavailable(
            reason=UnavailableReason.DATA_UNAVAILABLE,
            explanation=f"No price history is loaded for {entity.ticker}.",
            blocked_by="Price data for this asset.",
        )

    dates = [b.effective_date for b in bars]
    largest_gap = max(
        ((later - earlier).days for earlier, later in zip(dates, dates[1:])),
        default=0,
    )
    # --- both numeraires, or an explicit reason for one ------------------
    fx = _fx_series(store, asof)
    latest_usd = fx_rate = fx_rate_date = fx_source = None
    return_egp = return_usd = fx_effect = None
    note: str | None = None

    if bars[-1].currency is not Currency.EGP:
        note = f"prices are quoted in {bars[-1].currency.value}; no conversion applied"
    elif len(fx) == 0:
        note = (
            "no EGP/USD series is loaded, so no USD figure is shown. It is deliberately "
            "not approximated: docs/BRIEF.md requires both numeraires or neither."
        )
    else:
        converted = convert_amount(bars[-1].close, dates[-1], fx)
        if isinstance(converted, ConvertedValue):
            latest_usd = converted.usd
            fx_rate = converted.rate_used
            fx_rate_date = converted.rate_date
            fx_source = converted.rate_source
        else:
            note = converted.reason

        if len(bars) >= 2:
            # A "return" over a single session is a zero-length window. It is
            # arithmetically 0% and means nothing; reporting it would put a
            # number on the page that looks like a finding.
            return_egp = bars[-1].close / bars[0].close - 1.0
            as_usd = convert_return(return_egp, dates[0], dates[-1], fx)
            if isinstance(as_usd, ConvertedReturn):
                return_usd = as_usd.usd_return
                fx_effect = as_usd.fx_effect
            elif note is None:
                note = as_usd.reason

    return PriceSummary(
        latest_close_usd=latest_usd,
        fx_rate_used=fx_rate,
        fx_rate_date=fx_rate_date,
        fx_source=fx_source,
        period_return_egp=return_egp,
        period_return_usd=return_usd,
        fx_effect=fx_effect,
        numeraire_note=note,
        is_continuous=largest_gap <= _MAX_ORDINARY_GAP_DAYS,
        latest_close=bars[-1].close,
        currency=bars[-1].currency.value,
        latest_date=dates[-1],
        first_date=dates[0],
        n_observations=len(bars),
        halted_days=sum(1 for b in bars if b.halt_flag),
        limit_hit_days=sum(1 for b in bars if b.limit_hit),
        largest_gap_days=largest_gap,
        closes=[b.close for b in bars],
        dates=dates,
    )


# ---------------------------------------------------------------- gold


def _build_gold_research_view() -> AssetResearchView:
    """Adapts the existing gold view into the shared page shape. The gold
    engine itself is untouched."""
    gold = build_gold_view()

    store = BitemporalStore()
    load_bars(store, tickers={GOLD_SYMBOL})

    return AssetResearchView(
        symbol=GOLD_SYMBOL,
        display_name="Gold",
        venue="XAU",
        asof=gold.asof,
        data_source=_FIXTURE_SOURCE_GOLD,
        price=_price_summary(store, EntityRef(ticker=GOLD_SYMBOL, venue="XAU"), asof=gold.asof),
        valuation=ValuationSection(
            result=ValuationResult(
                fair_value=gold.fair_value,
                divergence=gold.divergence,
                observed_price=gold.observed_price,
                regime=gold.regime,
                attributions=gold.attributions,
                sample=gold.sample,
            ),
            reading=gold.reading,
            regime_plain=gold.regime_plain,
        ),
        fundamental_evidence=Unavailable(
            reason=UnavailableReason.NOT_APPLICABLE,
            explanation=(
                "Gold has no cash flows, no balance sheet and no earnings, so fundamental analysis "
                "does not apply to it. This is not a missing feature — it is the reason the model "
                "here is a macro-state model rather than a discounted cash flow."
            ),
        ),
        event_evidence=_GOLD_EVENT_UNAVAILABLE,
        historical_event_reactions=_GOLD_EVENT_HISTORY_UNAVAILABLE,
        risks=gold.risks,
        invalidations=gold.invalidations,
        provenance=gold.provenance,
        run_id=gold.run_id,
    )


# ---------------------------------------------------------------- COMI

#: EODHD's free tier serves a rolling year, which yielded this many EGX
#: trading days in a real pull (docs/data-sources/eodhd.md §4a/§6). Recorded
#: because it is the ceiling even with the licensed source connected -- the
#: fixture shortfall is not the only shortfall.
#:
#: The exact figure drifts by a session or two as the rolling window moves,
#: and the earlier value of 242 was one session short for a different reason
#: -- the adapter was dropping a row (ADR 0033). Neither matters to the
#: conclusion: the window is a rolling year and the estimation window needs
#: more than a year, so no value this can take is sufficient.
REAL_SOURCE_TRADING_DAYS_AVAILABLE = 243

#: The corporate action found in that same window: a 10% bonus issue on
#: 2025-12-17, which puts a spurious one-day move into the unadjusted series.
#: The factor is a corporate-action fact (docs/CORPORATE_ACTIONS_EVIDENCE.md).
UNADJUSTED_ACTION_FACTOR = 1.10

#: The part of that spurious move the factor alone produces: an unchanged
#: holding re-quoted over 1.1x the shares. Derived from the factor, not from
#: any vendor's prices -- the observed real-data return is deliberately not
#: reproduced in the repository (vendor prices are not ours to redistribute).
UNADJUSTED_ACTION_DISTORTION = f"{1.0 / UNADJUSTED_ACTION_FACTOR - 1.0:.2%}"

# Gold has no issuer and therefore no corporate disclosures. The engine that
# exists studies disclosure events; the macro-event variant it would need is
# specified but not built (docs/design/v2-scope.md §3).
_GOLD_EVENT_UNAVAILABLE = Unavailable(
    reason=UnavailableReason.ENGINE_NOT_BUILT,
    explanation=(
        "The event study engine measures how a security's price reacted around company "
        "announcements. Gold has no issuer and makes no announcements, so what would apply "
        "here instead is a macro-event study — how gold reacted to rate decisions and "
        "inflation releases. That variant needs a different design (reactions are measured "
        "against a policy surprise, and a market-wide event moves the benchmark itself), and "
        "it has not been built."
    ),
    blocked_by="A macro-event study design — specified in docs/design/v2-scope.md §3, not built.",
)

_GOLD_EVENT_HISTORY_UNAVAILABLE = Unavailable(
    reason=UnavailableReason.ENGINE_NOT_BUILT,
    explanation=(
        "No history of past event reactions is available for gold, for the same reason: the "
        "macro-event study that would produce it has not been built."
    ),
    blocked_by="A macro-event study design — specified in docs/design/v2-scope.md §3, not built.",
)


def _event_study_blockers(
    store: BitemporalStore, entity: EntityRef, config: EventStudyConfig
) -> list[str]:
    """What stands between this asset and a real event study, measured.

    Counted from the store and from the engine's own configuration rather
    than written down as prose, so the page cannot drift out of step with
    either. When a blocker clears, it stops being listed.
    """
    blockers: list[str] = []

    trading_days = len({bar.effective_date for bar in store.bars_asof(entity, asof=date.max)})
    required = abs(config.estimation_start)
    if trading_days < required:
        blockers.append(
            f"**Price history.** The market model is fitted over {required} trading days before "
            f"each event (t{config.estimation_start} to t{config.estimation_end}). This dataset "
            f"holds {trading_days}. Even the licensed data source connected in Phase 4a supplies "
            f"only {REAL_SOURCE_TRADING_DAYS_AVAILABLE} on its current tier — still short of "
            f"{required}, so this is not merely a fixture limitation."
        )

    if not store.corporate_actions_asof(entity, asof=datetime.max):
        blockers.append(
            "**Corporate actions (MCDR).** Dividends, splits and bonus issues change the share "
            "price without anyone gaining or losing, so they must be removed before returns mean "
            "anything. No corporate action records exist. This is not theoretical: the one real "
            f"12-month window pulled so far contains a 10% bonus issue that puts a spurious "
            "double-digit one-day 'return' into the unadjusted prices — the 1.1 factor alone "
            f"accounts for {UNADJUSTED_ACTION_DISTORTION} of it. An event study would read that "
            "as a dramatic reaction to nothing."
        )

    return blockers


#: The measured failure of the one benchmark-free specification available.
#: Recorded as constants so the page states numbers that were produced by a
#: test rather than numbers somebody typed (ADR 0031).
MEAN_ADJUSTED_FALSE_CAAR = "+26%"

#: The benchmark symbol, resolved. EODHD files EGX indices under a virtual
#: ``INDX`` exchange, so the series exists under ``EGX30.INDX`` — a fact ADR
#: 0030 concluded the opposite of, because EODHD's own search endpoint
#: returns ``[]`` for it (ADR 0033).
BENCHMARK_SYMBOL = "EGX30.INDX"

#: Sessions the free tier serves for that symbol, measured.
BENCHMARK_SESSIONS_AVAILABLE = 243


def _benchmark_blocker(store: BitemporalStore, required: int) -> str | None:
    """The state of the benchmark: symbol resolved, history short.

    Kept apart from the ordinary data blockers because the *reason it cannot
    be worked around* is methodological. The 243-session shortfall on its own
    would be a plain data gap with an obvious fix. What makes it a
    methodological block is that both ways of proceeding without the full
    series have been closed off — one by argument, one by measurement.
    """
    stored = store.bars_asof(_EGX_BENCHMARK, asof=date.max)
    sessions = len({bar.effective_date for bar in stored})
    if sessions >= required:
        return None

    held = (
        f"{sessions} sessions are stored"
        if stored
        else f"our tier serves {BENCHMARK_SESSIONS_AVAILABLE}"
    )

    return (
        "**A market benchmark. The symbol exists; the history does not.** An abnormal return is "
        "defined as the return beyond what the market did, so the method needs an EGX index "
        f"series spanning the estimation and event windows — {required} trading days before each "
        "event, at minimum.\n\n"
        f"  - *The series is real and identified.* `{BENCHMARK_SYMBOL}` returns data. Earlier "
        "work concluded no EGX index was available, and that conclusion was wrong: the symbol is "
        "filed under a virtual index exchange rather than under EGX, and the vendor's own search "
        "endpoint returns nothing for it, so it is served but undiscoverable (ADR 0033).\n\n"
        f"  - *What blocks the study is length.* {held} against the {required} required. That is "
        "a subscription tier, and it is not worked around — a study fitted on a short window "
        "would be reported as a study, not as a compromise.\n\n"
    )


#: The substitutions a reader is most likely to reach for, and the evidence
#: that closes each. Carried as a separate field on the page rather than
#: encoded in the unavailability *reason* — one field, one question (ADR 0034).
REJECTED_SUBSTITUTIONS: tuple[RejectedAlternative, ...] = (
    RejectedAlternative(
        name="Build the index from its constituents",
        why_rejected=(
            "The only available symbol list is, by its own description, today's **active** EGX "
            "equities. An index built from the survivors of a period cannot measure that period: "
            "it omits exactly the companies that failed, so every abnormal return would be "
            "measured against a market that outperformed the real one. That puts survivorship "
            "bias into the benchmark itself, which is worse than having no benchmark because it "
            "is invisible in the output."
        ),
        evidence=(
            "The borsa symbol dictionary's own source comment reads \"Active EGX equities\"; "
            "shares-outstanding data begins 2020-08-28, so a historical weighting cannot be "
            "reconstructed either (ADR 0030)."
        ),
    ),
    RejectedAlternative(
        name="Drop the benchmark (mean-adjusted returns)",
        why_rejected=(
            "It manufactures significance where there is none. When events cluster in calendar "
            "time the market component is common to all of them, so it accumulates in the average "
            "instead of cancelling. The failure is an identity, not bad luck: the false result is "
            "approximately beta times the market return over the window. It also does not deliver "
            "what motivates it — it still needs the trading calendar, so it removes the index "
            "dependency without removing the calendar dependency."
        ),
        evidence=(
            f"Implemented and measured: CAAR up to {MEAN_ADJUSTED_FALSE_CAAR} with confidence "
            "intervals excluding zero, on synthetic worlds whose true stock-specific effect is "
            "exactly zero. Pinned in a test (ADR 0031)."
        ),
    ),
)


def _event_study_unavailable(
    blockers: list[str], benchmark_blocker: str | None
) -> Unavailable:
    """Why the study has not run.

    ``reason`` answers only "what would unblock this?" — and the answer is
    data in every current case, including the benchmark: the symbol resolves
    and a paid tier supplies the missing sessions. METHODOLOGICALLY_BLOCKED
    would be wrong here, and it was wrong before: it was chosen in order to
    make the page mention the rejected substitutions, which is a real
    requirement served by a real field rather than by bending the reason
    (ADR 0034).
    """
    all_blockers = ([benchmark_blocker] if benchmark_blocker else []) + blockers
    lead = (
        "The event study engine exists and is tested — it recovers a known abnormal return "
        "from data where one was planted, and reports nothing where none was. It has not been "
        "run on real data, because the data does not support it yet:\n\n"
    )
    tail = (
        "\n\nNo result is shown rather than a result carrying a caveat. A CAAR produced by a "
        "specification already measured to invent one would be a finding about the "
        "specification, not about the market."
    )

    if benchmark_blocker is not None:
        return Unavailable(
            reason=UnavailableReason.DATA_UNAVAILABLE,
            explanation=lead + "\n\n".join(f"- {b}" for b in all_blockers) + tail,
            blocked_by=(
                f"Data, not code. Chiefly a longer {BENCHMARK_SYMBOL} history — a paid EODHD "
                f"tier; the symbol is resolved and ingested, and the free tier's "
                f"{BENCHMARK_SESSIONS_AVAILABLE} sessions are short of the {abs(EventStudyConfig().estimation_start)} "
                "required. Also: " + "; ".join(_short(b) for b in blockers) + "."
            ),
            rejected_alternatives=REJECTED_SUBSTITUTIONS,
        )

    return Unavailable(
        reason=UnavailableReason.DATA_UNAVAILABLE,
        explanation=lead + "\n\n".join(f"- {b}" for b in blockers),
        blocked_by="Data, not code: " + "; ".join(_short(b) for b in blockers) + ".",
        rejected_alternatives=REJECTED_SUBSTITUTIONS,
    )


def _short(blocker: str) -> str:
    """The bolded lead of a blocker, for the one-line summary."""
    head = blocker.split("**")
    return head[1].rstrip(".") if len(head) > 1 else blocker[:40]


def _build_comi_research_view(real: BitemporalStore | None = None) -> AssetResearchView:
    """COMI has price fixtures and no research engine. The page therefore
    shows its raw prices and then stops — stating, for each missing section,
    what is missing and why."""
    entity = EntityRef(ticker=COMI_SYMBOL, venue="EGX")

    if real is not None:
        # Real, licensed data. The source label carries EODHD's display
        # prohibition, because a page showing these prices must not be
        # deployed publicly (ADR 0026).
        store, source = real, LICENSED_SOURCE_COMI
        sources = store.sources_for(entity)
        bars = store.bars_asof(entity, asof=date.max, source=sources[0])
    else:
        store = BitemporalStore()
        load_bars(store, tickers={COMI_SYMBOL})
        source, sources = _FIXTURE_SOURCE_COMI, ["FIXTURE"]
        bars = store.bars_asof(entity, asof=date.max)
    asof = bars[-1].effective_date if bars else date.today()
    price = _price_summary(store, entity, asof=asof)

    # Measured against the engine's own configuration, not written down.
    blockers = _event_study_blockers(store, entity, EventStudyConfig())
    event_unavailable = _event_study_unavailable(
        blockers,
        _benchmark_blocker(store, required=abs(EventStudyConfig().estimation_start)),
    )

    risks = [
        "This is research tooling, not advice. Nothing on this page is a suggestion to take any action.",
        source.detail,
        "No research engine has run for this asset. The prices below are raw data, not analysis — "
        "nothing here has been valued, modelled or checked against anything.",
    ]

    return AssetResearchView(
        symbol=COMI_SYMBOL,
        display_name="Commercial International Bank",
        venue="EGX",
        asof=asof,
        data_source=source,
        price=price,
        valuation=Unavailable(
            reason=UnavailableReason.ENGINE_NOT_BUILT,
            explanation=(
                "No fair value or divergence is shown because no equity valuation model exists. "
                "The gold model cannot stand in for one: it prices a non-yielding substitution "
                "asset from macro conditions, whereas a bank has cash flows, a balance sheet and a "
                "sector. Applying it here would produce a number with no meaning."
            ),
            blocked_by="An equity valuation engine, which is not part of v0.1 (docs/BRIEF.md §1).",
        ),
        fundamental_evidence=Unavailable(
            reason=UnavailableReason.ENGINE_NOT_BUILT,
            explanation=(
                "No fundamental metrics — margins, returns, leverage — are computed. Computing them "
                "needs financial statements ingested from EGX and FRA filings, which does not exist."
            ),
            blocked_by=(
                "Financial statement ingestion, then the fundamental quality engine recorded in "
                "docs/design/fundamental-quality-engine.md (v0.2, not scheduled)."
            ),
        ),
        event_evidence=event_unavailable,
        historical_event_reactions=Unavailable(
            reason=UnavailableReason.DATA_UNAVAILABLE,
            explanation=(
                "No history of past event reactions is available. The engine that would produce "
                "it is built and tested; it cannot be run on this data for the reasons listed "
                "under Event evidence above."
            ),
            blocked_by=event_unavailable.blocked_by,
        ),
        risks=risks,
        invalidations=Unavailable(
            reason=UnavailableReason.ENGINE_NOT_BUILT,
            explanation=(
                "There is no thesis to invalidate. Nothing on this page estimates a value for COMI, "
                "so there is no claim that new evidence could overturn."
            ),
            blocked_by="An equity valuation engine.",
        ),
        provenance=[
            ProvenanceItem(
                "Event study status",
                "Engine built and tested in Phase 4b (ADR 0027); not run here. "
                "Blockers measured from this dataset and from the engine's own window "
                "configuration, not hardcoded.",
            ),
            ProvenanceItem(
                "Price history",
                "Committed synthetic fixture (fixtures/eod_prices.csv), Sunday-Thursday EGX trading "
                "calendar. Not real market data.",
            ),
            ProvenanceItem(
                "Why there is no analysis",
                "No equity engine exists (v0.1 scope), and real EGX data acquisition is blocked — "
                "see docs/data-sources/egx.md.",
            ),
        ],
        run_id=None,
    )


_BUILDERS = {
    GOLD_SYMBOL: _build_gold_research_view,
    COMI_SYMBOL: _build_comi_research_view,
}


def open_store(path: str | None = None) -> BitemporalStore | None:
    """A store of real data, if one is configured and non-empty.

    Reads ``OMIE_STORE`` when no path is given. Returns ``None`` rather than
    an empty store so a caller can tell "no real data configured" from "real
    data configured and empty" -- the second is a fault, the first is the
    ordinary state of a fresh checkout.
    """
    import os

    resolved = path or os.environ.get("OMIE_STORE")
    if not resolved or not os.path.exists(resolved):
        return None
    store = BitemporalStore(resolved)
    entity = EntityRef(ticker=COMI_SYMBOL, venue="EGX")
    if not store.sources_for(entity):
        return None
    return store


def build_asset_view(symbol: str, store: BitemporalStore | None = None) -> AssetResearchView:
    """The research page for ``symbol``.

    Raises ``KeyError`` for an unknown symbol rather than returning an empty
    page — "this asset does not exist" and "this asset has no engines" are
    different answers and must not be conflated.
    """
    builder = _BUILDERS.get(symbol)
    if builder is None:
        known = ", ".join(a.symbol for a in _CATALOGUE)
        raise KeyError(f"unknown asset {symbol!r}; known assets are: {known}")
    if symbol == COMI_SYMBOL:
        return _build_comi_research_view(store)
    return builder()
