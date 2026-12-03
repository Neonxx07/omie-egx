"""End-to-end smoke test of the Streamlit page (Phase 5).

Runs the actual app script through Streamlit's own test harness, so a runtime
error in the page — a bad attribute, a broken format string — fails the build
rather than waiting to be found by a human opening a browser.

Both assets are exercised, because the COMI path is a *different* rendering
path (mostly empty state) and is the one most likely to break silently.

Assertions check content rules from docs/BRIEF.md §5 — required sections, no
verdict language, inconclusive wording, honest empty states — never layout,
which is free to change.
"""

from pathlib import Path

import pytest

from core.interpretation import find_verdict_language

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest

# AppTest resolves relative paths against the calling file, so be explicit.
APP_PATH = str(Path(__file__).resolve().parents[1] / "apps" / "ui" / "app.py")
# The page loads fixtures and fits a model on first run.
STARTUP_TIMEOUT_SECONDS = 90


def run_app(symbol: str | None = None) -> object:
    app = AppTest.from_file(APP_PATH, default_timeout=STARTUP_TIMEOUT_SECONDS).run()
    if symbol is not None:
        app.selectbox[0].set_value(symbol).run()
    return app


@pytest.fixture(scope="module")
def gold_page() -> object:
    return run_app("GOLD")


@pytest.fixture(scope="module")
def comi_page() -> object:
    return run_app("COMI")


def _all_text(app: object) -> str:
    """Every string the page rendered, lowercased."""
    parts: list[str] = []
    for attribute in (
        "title", "header", "subheader", "markdown", "caption",
        "info", "warning", "error", "text",
    ):
        block = getattr(app, attribute, None)
        if block is None:
            continue
        for element in block:
            value = getattr(element, "value", None)
            if isinstance(value, str):
                parts.append(value)
    return "\n".join(parts).lower()


# ---- both assets -------------------------------------------------------


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_page_runs_without_raising(symbol: str) -> None:
    app = run_app(symbol)
    assert not app.exception, f"{symbol} page raised: {[e.value for e in app.exception]}"


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_page_never_says_buy_or_sell(symbol: str) -> None:
    offending = find_verdict_language(_all_text(run_app(symbol)))
    assert not offending, f"{symbol} page rendered verdict language: {offending}"


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_page_declares_that_the_data_is_synthetic(symbol: str) -> None:
    """Required on the page itself, not only in the repository docs."""
    text = _all_text(run_app(symbol))
    assert "synthetic fixture data" in text


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_page_shows_the_shared_section_structure(symbol: str) -> None:
    """Same structure for every asset, regardless of which engines exist."""
    text = _all_text(run_app(symbol))

    for section in (
        "price",
        "fair value and divergence",
        "fundamental evidence",
        "event evidence",
        "historical event reactions",
        "risks",
        "what would invalidate this",
    ):
        assert section in text, f"{symbol} page is missing section {section!r}"


@pytest.mark.parametrize("symbol", ["GOLD", "COMI"])
def test_page_carries_a_research_not_advice_disclaimer(symbol: str) -> None:
    assert "does not tell you what to do" in _all_text(run_app(symbol))


def test_asset_selector_offers_both_assets() -> None:
    """One selector, both assets. ``options`` returns the formatted labels
    (the selector uses a format function), so match on the symbols appearing
    within them rather than on exact equality."""
    app = run_app()
    assert len(app.selectbox) == 1

    labels = " ".join(app.selectbox[0].options)
    assert "GOLD" in labels
    assert "COMI" in labels
    assert len(app.selectbox[0].options) == 2


# ---- GOLD: engine present ---------------------------------------------


def test_gold_page_shows_a_valuation_and_its_basis(gold_page: object) -> None:
    text = _all_text(gold_page)

    assert "fair-value range" in text
    assert "difference range" in text
    assert "observations used" in text
    assert "macro regime" in text


def test_gold_page_states_inconclusiveness_when_the_interval_crosses_zero(gold_page: object) -> None:
    """On the committed fixtures the divergence interval spans zero, so the
    page must show the inconclusive wording rather than a directional claim."""
    text = _all_text(gold_page)

    assert "evidence is inconclusive" in text
    assert "crosses zero" in text
    assert "does not have strong evidence of mispricing" in text


def test_gold_page_says_fundamentals_do_not_apply(gold_page: object) -> None:
    """Not "coming soon" -- gold has no cash flows, so this is an answer."""
    text = _all_text(gold_page)

    assert "does not apply to this asset" in text
    assert "no cash flows" in text


# ---- COMI: honest empty state -----------------------------------------


def test_comi_page_shows_raw_price_data(comi_page: object) -> None:
    text = _all_text(comi_page)

    assert "latest close" in text or len(comi_page.metric) >= 1
    assert "halted days" in text


def test_comi_page_shows_no_fair_value_or_divergence(comi_page: object) -> None:
    """The failure this guards: filling an empty equity page with a number
    invented to make it look complete."""
    text = _all_text(comi_page)

    assert "fair-value range" not in text
    assert "difference range" not in text
    assert "evidence is inconclusive" not in text


def test_comi_page_explains_every_absence(comi_page: object) -> None:
    text = _all_text(comi_page)

    assert "not available yet" in text
    assert "no equity valuation model exists" in text
    assert "no thesis to invalidate" in text
    # States what would unblock it, not merely that it is missing.
    assert "needs:" in text


def test_comi_page_still_shows_risks(comi_page: object) -> None:
    text = _all_text(comi_page)

    assert "risks" in text
    assert "no research engine has run" in text


def test_comi_page_warns_that_its_price_history_is_discontinuous(comi_page: object) -> None:
    assert "not continuous" in _all_text(comi_page)
