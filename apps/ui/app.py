"""OMIE — asset research page (Phase 5).

A rendering layer and nothing else. Which assets exist, which engines apply
to each, whether a section is available, what its absence means, and every
number shown are all computed in ``packages/``; this file decides only where
things sit on the page.

Every asset renders through the *same* structure. Sections whose engines do
not exist yet are shown with the reason they are missing — never blank, never
zero. That empty state is the normal case for any asset before its engines
are built, so it is designed rather than tolerated.

Enforced by ``tests/test_ui_architecture.py``, which fails the build if this
file imports anything beyond Streamlit and the OMIE packages.

Run with:  uv run streamlit run apps/ui/app.py
"""

import streamlit as st

from core.research import AssetResearchView, PriceSummary, Unavailable, UnavailableReason
from research import build_asset_view, list_assets, open_store

st.set_page_config(page_title="OMIE — Research", layout="centered")


@st.cache_resource
def load_view(symbol: str) -> AssetResearchView:
    """Cached per asset. Every valuation logs a run, so caching is also what
    stops a page refresh from inflating the experiment log."""
    # A store of real, licensed data if OMIE_STORE points at one; otherwise
    # the committed fixtures. The page says which, either way.
    return build_asset_view(symbol, store=open_store())


def show_unavailable(section: Unavailable) -> None:
    """The empty state. Always says what is missing and why; says what would
    change it whenever that is known."""
    if section.reason is UnavailableReason.NOT_APPLICABLE:
        st.info(f"**Does not apply to this asset.** {section.explanation}")
        return

    st.warning(f"**Not available yet.** {section.explanation}")
    if section.blocked_by:
        st.caption(f"Needs: {section.blocked_by}")

    if section.rejected_alternatives:
        # Rendered as its own block rather than folded into the explanation.
        # A reader who has just been told what is missing is at exactly the
        # point of reaching for a shortcut, so the closed doors belong here,
        # with the evidence that closed them (ADR 0034).
        with st.expander(
            f"Ways round this that are closed ({len(section.rejected_alternatives)})"
        ):
            for alternative in section.rejected_alternatives:
                st.markdown(f"**{alternative.name}** — not usable.")
                st.markdown(alternative.why_rejected)
                st.caption(f"Evidence: {alternative.evidence}")


# ---------------------------------------------------------------- select
st.title("OMIE research")

assets = list_assets()
choice = st.selectbox(
    "Choose an asset",
    options=[a.symbol for a in assets],
    format_func=lambda s: next(
        f"{a.symbol} — {a.display_name} ({a.summary})" for a in assets if a.symbol == s
    ),
)

view = load_view(choice)

# ---------------------------------------------------------------- header
st.header(f"{view.display_name} ({view.symbol})")
st.caption(f"{view.venue} · research view as of {view.asof:%d %B %Y}")

if not view.data_source.is_real:
    st.error(f"**{view.data_source.label}.** {view.data_source.detail}")
else:
    # Real data is licensed data. EODHD prohibits "displaying" by name, so a
    # page in this state must not be deployed publicly (ADR 0026).
    st.warning(f"**{view.data_source.label}.** {view.data_source.detail}")

st.info(
    "This is a research tool. It shows evidence and where a price disagrees with a model — "
    "it does not tell you what to do, and it never will."
)

# ----------------------------------------------------------------- price
st.divider()
st.subheader("Price")

if isinstance(view.price, PriceSummary):
    price = view.price
    left, middle, right = st.columns(3)
    left.metric("Latest close", f"{price.latest_close:,.2f} {price.currency}")
    if price.latest_close_usd is not None:
        middle.metric("In USD", f"{price.latest_close_usd:,.2f} USD")
    else:
        middle.metric("In USD", "not available")
    right.metric("Observations", f"{price.n_observations:,}")

    # docs/BRIEF.md §1: returns carry their numeraire, EGP and USD, always
    # both. Between 2016 and 2024 the pound went 8.9 -> 49.5 per dollar, so a
    # nominal EGP return over a long EGX window can have the opposite sign in
    # dollars. Showing one without the other is the error, not the omission.
    if price.period_return_egp is not None and price.period_return_usd is not None:
        egp_col, usd_col, fx_col = st.columns(3)
        egp_col.metric("Return over the window (EGP)", f"{price.period_return_egp:+.2%}")
        usd_col.metric("Same window (USD)", f"{price.period_return_usd:+.2%}")
        fx_col.metric(
            "Of which currency",
            f"{price.fx_effect:+.2%}" if price.fx_effect is not None else "—",
        )
        if price.fx_rate_used is not None:
            st.caption(
                f"Converted at {price.fx_rate_used:,.3f} EGP per USD on "
                f"{price.fx_rate_date:%d %b %Y}, from {price.fx_source}. Rates are never "
                "carried forward: a session with no rate gets no USD figure."
            )
    if price.numeraire_note:
        st.info(f"**USD figures:** {price.numeraire_note}")
    st.write(
        f"Covering {price.first_date:%d %b %Y} to {price.latest_date:%d %b %Y}. "
        f"Halted days: {price.halted_days}. Days that hit a price limit: {price.limit_hit_days}. "
        "Halted and limit-locked days are recorded but are not ordinary returns."
    )
    if not price.is_continuous:
        st.warning(
            f"This price history is **not continuous** — its largest gap is "
            f"{price.largest_gap_days:,} days. It is assembled from separate historical windows "
            "and must not be read as one unbroken series."
        )
    st.line_chart({"close": price.closes})
    st.caption("Raw closing prices, in the order recorded. Not adjusted, not analysed.")
else:
    show_unavailable(view.price)

# ------------------------------------------------------------- valuation
st.divider()
st.subheader("Fair value and divergence")

if isinstance(view.valuation, Unavailable):
    show_unavailable(view.valuation)
else:
    valuation = view.valuation
    result = valuation.result
    st.markdown(f"### {valuation.reading.headline}")
    st.write(valuation.reading.explanation)

    left, middle, right = st.columns(3)
    left.metric("Market price", f"{result.observed_price:,.0f}")
    middle.metric("Model fair value", f"{result.fair_value.value:,.0f}")
    right.metric("Difference", f"{result.divergence.value * 100:+.1f}%")

    st.write(
        f"**Fair-value range:** {result.fair_value.uncertainty.lower:,.0f} – "
        f"{result.fair_value.uncertainty.upper:,.0f} "
        f"({result.fair_value.uncertainty.level * 100:.0f}% interval)"
    )
    st.write(
        f"**Difference range:** {result.divergence.uncertainty.lower * 100:+.1f}% to "
        f"{result.divergence.uncertainty.upper * 100:+.1f}%"
    )
    if valuation.reading.interval_crosses_zero:
        st.warning(
            "This range crosses zero, so no mispricing at all is consistent with the evidence."
        )

    st.write(f"**Macro regime:** {result.regime.replace('_', ' ')}")
    st.write(valuation.regime_plain)
    st.write(
        f"**Observations used:** {result.fair_value.n_observations}. "
        "The model compares today only against past days in this same regime, which keeps the "
        "comparison fair but makes the sample small. Those days fall between "
        f"{result.sample.start:%d %b %Y} and {result.sample.end:%d %b %Y} — not every day in that "
        "period, and not necessarily consecutive."
    )

    st.markdown("**What is moving the estimate**")
    st.caption(
        "How much each input pushes fair value away from the regime's average conditions. "
        "These describe the model's arithmetic — they are not measurements of how the asset "
        "responds to the world."
    )
    st.table(
        [
            {
                "Input": attribution.driver.replace("_", " ").title(),
                "Latest value": f"{attribution.value:,.4g} {attribution.unit}",
                "Effect on fair value": f"{attribution.contribution_pct * 100:+.1f}%",
                "Data age": f"{attribution.staleness_days} days",
            }
            for attribution in result.attributions
        ]
    )

# -------------------------------------------------------------- evidence
st.divider()
st.subheader("Fundamental evidence")
show_unavailable(view.fundamental_evidence)

st.subheader("Event evidence")
show_unavailable(view.event_evidence)

st.subheader("Historical event reactions")
show_unavailable(view.historical_event_reactions)

# ----------------------------------------------------------------- risks
st.divider()
st.subheader("Risks")
for risk in view.risks:
    st.markdown(f"- {risk}")

st.subheader("What would invalidate this")
if isinstance(view.invalidations, Unavailable):
    show_unavailable(view.invalidations)
else:
    for invalidation in view.invalidations:
        st.markdown(f"- {invalidation}")

# ------------------------------------------------------------ provenance
st.divider()
with st.expander("Where every number comes from"):
    for item in view.provenance:
        st.markdown(f"**{item.label}** — {item.detail}")
    if view.run_id:
        st.caption(f"Run id {view.run_id} — logged to the immutable experiment log.")
