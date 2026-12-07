"""Company share buybacks (treasury-stock purchases) from EGX section 7 notices (S19).

A notice is classified from its heading; a heading that only says "Concerning Treasury Stocks"
is decided by the notice text (English, then Arabic). A notice that says both or neither is
``unclear`` and never becomes an event. Pure functions; no network.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta

__all__ = ["GAP_DAYS", "isins", "kind", "program_starts"]

#: A buyback notice starts a new program when the company had none in the previous 90 days.
GAP_DAYS = 90

_TAGS = re.compile(r"<[^>]+>")
_ISIN = re.compile(r"EG[A-Z0-9]{10}")
_EN_BUY = re.compile(r"purchas|\bbuy", re.I)
_EN_SALE = re.compile(r"\bsell|\bsale|dispos", re.I)
_AR_BUY = re.compile("شراء")
_AR_SALE = re.compile(r"بيع\s+[اأإ]سهم")


def _body(html: str | None, marker: str) -> str:
    """The notice text after its 'Content' marker, tags removed (the whole text without one)."""
    text = _TAGS.sub(" ", html or "")
    return text.split(marker)[-1]


def kind(heading: str, heading_ar: str = "", content: str | None = "", content_ar: str | None = "") -> str:
    """``insider_bulletin``, ``buy``, ``sale``, ``unclear`` (treasury, says both or neither) or ``other``."""
    if "insider" in heading.lower():
        return "insider_bulletin"
    if "treasury" not in heading.lower() and "خزينة" not in (heading_ar or ""):
        return "other"
    for en, ar in ((heading, ""), (_body(content, "Content"), _body(content_ar, "مضمون"))):
        buy = bool(_EN_BUY.search(en) or _AR_BUY.search(ar))
        sale = bool(_EN_SALE.search(en) or _AR_SALE.search(ar))
        if buy != sale:
            return "buy" if buy else "sale"
    return "unclear"


def isins(field: str | None, content: str | None) -> list[str]:
    """Every EGX ISIN a notice names: its isin field and any in its text, in order, once each."""
    found = _ISIN.findall(field or "") + _ISIN.findall(_TAGS.sub(" ", content or ""))
    return list(dict.fromkeys(found))


def program_starts(buys: Iterable[tuple[str, date]], gap_days: int = GAP_DAYS) -> list[tuple[str, date]]:
    """(isin, day) of each buy notice with no buy notice for that ISIN in the ``gap_days`` before it."""
    out: list[tuple[str, date]] = []
    last: dict[str, date] = {}
    for isin, day in sorted(set(buys)):
        if isin not in last or day - last[isin] > timedelta(days=gap_days):
            out.append((isin, day))
        last[isin] = day
    return out
