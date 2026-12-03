"""Turning an ``Evidence`` into plain language, in ``packages/``.

This lives here rather than in the UI on purpose. "Does this interval cross
zero, and if so is the evidence inconclusive?" is a research-integrity
judgement, not formatting — docs/BRIEF.md §5 forbids BUY/SELL framing and
requires results phrased as evidence with stated grounds for doubt. A rule
that important has to be testable without launching a web app, and has to
stay identical if the Streamlit layer is ever replaced by a web frontend
(§6: "a frontend swap rather than an untangling exercise").
"""

import re
from dataclasses import dataclass

from core.types import Evidence

# The vocabulary this project refuses to produce (docs/BRIEF.md §5, §8).
#
# Matched on word boundaries, not as substrings, which matters more than it
# looks: "buying" appears legitimately in "net gold buying by central banks",
# and "holding" in "holding a non-yielding asset". Substring matching would
# flag both and push whoever hit it toward weakening the rule rather than
# fixing real language. "recommend" is deliberately absent — a disclaimer
# ("this is not a recommendation") is the opposite of a verdict, and
# forbidding the word outright bans the safest sentence on the page.
FORBIDDEN_VERDICT_WORDS = ("buy", "sell", "hold", "overweight", "underweight", "target price")

_VERDICT_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(word) for word in FORBIDDEN_VERDICT_WORDS) + r")\b",
    flags=re.IGNORECASE,
)


def find_verdict_language(text: str) -> list[str]:
    """Every forbidden verdict word appearing in ``text`` as a whole word.

    Lives in ``packages/`` rather than in a test so the rule is one
    definition shared by the reading logic, the page test and anything added
    later, instead of a regex copy-pasted into each.
    """
    return sorted({match.group(0).lower() for match in _VERDICT_PATTERN.finditer(text)})


@dataclass(frozen=True)
class DivergenceReading:
    """A plain-language reading of a divergence estimate.

    ``headline`` is safe to show a non-technical reader on its own. It never
    contains a recommendation — the strongest form it takes is "potentially
    undervalued", always paired with ``explanation`` giving the grounds and
    ``inconclusive`` marking whether the evidence actually supports even
    that much.
    """

    headline: str
    explanation: str
    inconclusive: bool
    interval_crosses_zero: bool
    direction: str  # "above" | "below" | "indistinguishable"


def read_divergence(divergence: Evidence) -> DivergenceReading:
    """Interpret a divergence ``Evidence`` for display.

    The governing rule: if the uncertainty interval spans zero, the model
    has not distinguished mispricing from normal variation, and the reading
    says so in those words regardless of how large the point estimate looks.
    A large-looking central estimate with an interval through zero is the
    single most misleading thing this system could show, so it is handled
    first and explicitly.
    """
    lower = divergence.uncertainty.lower
    upper = divergence.uncertainty.upper
    crosses_zero = lower <= 0.0 <= upper

    if crosses_zero:
        return DivergenceReading(
            headline="Evidence is inconclusive",
            explanation=(
                "The estimated range spans both downside and upside, so the model does not have "
                "strong evidence of mispricing. The central estimate is "
                f"{_percent(divergence.value)}, but the range runs from {_percent(lower)} to "
                f"{_percent(upper)} — it crosses zero, which means 'no mispricing at all' remains "
                "entirely consistent with the evidence."
            ),
            inconclusive=True,
            interval_crosses_zero=True,
            direction="indistinguishable",
        )

    if divergence.value < 0.0:
        return DivergenceReading(
            headline="Potentially undervalued",
            explanation=(
                f"The market price sits about {_percent(abs(divergence.value))} below what this "
                "model implies for the current macro regime, and the estimated range "
                f"({_percent(lower)} to {_percent(upper)}) stays below zero throughout. That is "
                "evidence of a gap, not proof of one — see the risks and invalidation conditions "
                "below for what would overturn it."
            ),
            inconclusive=False,
            interval_crosses_zero=False,
            direction="below",
        )

    return DivergenceReading(
        headline="Potentially overvalued",
        explanation=(
            f"The market price sits about {_percent(divergence.value)} above what this model "
            "implies for the current macro regime, and the estimated range "
            f"({_percent(lower)} to {_percent(upper)}) stays above zero throughout. That is "
            "evidence of a gap, not proof of one — see the risks and invalidation conditions "
            "below for what would overturn it."
        ),
        inconclusive=False,
        interval_crosses_zero=False,
        direction="above",
    )


def _percent(fraction: float) -> str:
    return f"{fraction * 100:+.1f}%"
