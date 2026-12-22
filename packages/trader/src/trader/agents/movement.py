"""The Movement agent: each big move, explained by ``trader.intel.explain``, kept as a finding.

Why: the explanations were printed on demand and then lost. As findings they build a dated
record (roadmap C9): how often moves had a company disclosure before the close, which a card's
"Why" line and later research can read. The rules are intel's, unchanged; this only files them.

* Mechanical moves (splits, bonus issues, beyond the 20% limit) are not moves; no finding.
* One finding per stock and session (check ``big_move``): a re-run, say after a late disclosure
  is caught, updates it instead of adding a second.
* ``known_at`` is the session itself: intel reads only disclosures published up to that day, and
  one published after the close is listed as after the move, never as its cause.
"""

from __future__ import annotations

from collections.abc import Sequence

from trader.findings import Finding
from trader.intel import Explanation

__all__ = ["CHECK", "movement_findings"]

CHECK = "big_move"
SOURCE = "EGX market-watch closes, EGX 30, EGX disclosures (trader.intel.explain)"
_TIER = {"direct": "direct", "indirect": "indirect", "none": "none"}


def _claim(e: Explanation) -> str:
    strongest = e.strongest
    if strongest == "direct":
        why = "; ".join(x.text for x in e.evidence if x.tier == "direct")
        return f"{e.ticker} moved {e.ret:+.1%} on {e.day} ({e.kind}); the company disclosed before the close: {why}"
    if strongest == "indirect":
        why = "; ".join(x.text for x in e.evidence if x.tier == "indirect")
        return f"{e.ticker} moved {e.ret:+.1%} on {e.day} ({e.kind}): {why}"
    return f"{e.ticker} moved {e.ret:+.1%} on {e.day} and nothing OMIE holds explains it"


def movement_findings(explanations: Sequence[Explanation]) -> list[Finding]:
    """One finding per non-mechanical move, with the figures intel computed."""
    out: list[Finding] = []
    for e in explanations:
        if e.kind == "mechanical" or e.strongest == "mechanical":
            continue
        figures = {k: v for k, v in (("return", e.ret), ("egx30_return", e.market),
                                     ("sector_median_return", e.sector_median),
                                     ("volume_ratio", e.volume_ratio)) if v is not None}
        via_esthmr = any(x.tier == "direct" and "via ESTHMR" in x.text for x in e.evidence)
        out.append(Finding(
            e.isin, e.ticker, "movement", "movement", CHECK, _claim(e), figures, e.day, e.day,
            SOURCE + ("; an EGX filing found via ESTHMR" if via_esthmr else ""), "", _TIER[e.strongest]))
    return out
