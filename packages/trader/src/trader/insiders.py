"""Insider and major-shareholder trades from EGX's daily section-7 bulletins (C9 Whale agent, data only).

Two printed forms exist:

* 2017-04 to 2020-04: the trades are in the notice text, one block per trade
  ("Company Name : ... Position : ... Type of Transaction : Buy Volume : 30,000");
* 2020 on: an English PDF attachment whose text runs "<company> <position> buy|sell <shares>".

Rows carry the company as printed, a role, the side and the number of shares; no price and no
trader name (EGX prints neither). Pure functions; no network.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

__all__ = ["GAP_DAYS", "buying_starts", "inline_trades", "pdf_trades", "role", "side"]

#: S25: a buy starts a new episode when the company had no insider or related buy in the 90 days before.
GAP_DAYS = 90

_TAGS = re.compile(r"<[^>]+>")
_FIELD = re.compile(r"(Company Name|Position|Type of Transaction|Volume)\s*:\s*([^\n]*)", re.I)
_NUMBER = re.compile(r"^[\d,]+$")
#: The PDF form's positions, longest first so "related parties for insider" is not read as "insider".
_HOLDER = r"(?:main|major)\s+sh\w*holder"
_PDF_ROW = re.compile(
    r"(?P<company>.+?)\s+(?P<position>related parties (?:for|of)\s+(?:insider|" + _HOLDER + r")|" + _HOLDER
    + r"|insider|ESOP)\s+(?P<side>buy|bought|sell|sold)\s+(?P<shares>[\d,]+)", re.I | re.S)


def side(text: str) -> str | None:
    """``buy`` or ``sell`` from a printed transaction type; None when it is neither."""
    t = text.strip().lower()
    return "buy" if t in ("buy", "bbuy") else "sell" if t == "sell" else None


def role(position: str) -> str:
    """The printed position folded to ``insider``, ``related``, ``major_holder``, ``employee_scheme`` or ``other``."""
    p = " ".join(position.lower().split())
    if p.startswith(("related", "relat")):
        return "related"
    if any(w in p for w in ("employee", "reward", "motivation", "stimulation", "incentive", "esop")):
        return "employee_scheme"
    if any(w in p for w in ("holder", "contributor")):
        return "major_holder"
    if any(w in p for w in ("board", "manag", "insider", "chairman", "director")):
        return "insider"
    return "other"


def _shares(text: str) -> int | None:
    t = text.strip()
    return int(t.replace(",", "")) if _NUMBER.match(t) and t.replace(",", "") else None


def inline_trades(content: str) -> list[dict[str, Any]]:
    """Trades printed in a bulletin's own text (2017-2020 form); a block missing a field is skipped."""
    text = _TAGS.sub("\n", (content or "").replace("&amp;", "&"))
    out = []
    for block in re.split(r"(?=Company Name\s*:)", text):
        f = {k.lower(): v.strip() for k, v in _FIELD.findall(block)}
        s, n = side(f.get("type of transaction", "")), _shares(f.get("volume", ""))
        if f.get("company name") and s and n is not None:
            out.append({"company": f["company name"], "position": f.get("position", ""),
                        "role": role(f.get("position", "")), "side": s, "shares": n})
    return out


def pdf_trades(text: str) -> list[dict[str, Any]]:
    """Trades in the text of a bulletin's English PDF (2020 on form); header and title lines removed."""
    t = " ".join((text or "").split())
    t = re.sub(r"Company Name\s+Position\s+Trans\w*\s+Volume", " ", t, flags=re.I)
    t = re.sub(r"Trading of Insiders, Major Shareholders.*?Trading Session\s*\d{1,2}/\d{1,2}/\d{4}", " ", t, flags=re.I)
    return [{"company": m["company"].strip(), "position": m["position"], "role": role(m["position"]),
             "side": "buy" if m["side"].lower() in ("buy", "bought") else "sell",
             "shares": int(m["shares"].replace(",", ""))}
            for m in _PDF_ROW.finditer(t)]


def buying_starts(bulletins: Iterable[tuple[str, date, int, int]], gap_days: int = GAP_DAYS) -> list[tuple[str, date]]:
    """S25 events: (isin, day) of each bulletin where insiders and related parties bought, bought at least as
    many shares as they sold, and had bought nothing in the ``gap_days`` before. Input rows are
    (isin, publication day, shares bought, shares sold) per bulletin, insider and related roles only.
    Any buy, even a net-sell bulletin's, resets the gap: a start must follow a quiet period."""
    out: list[tuple[str, date]] = []
    last: dict[str, date] = {}
    for isin, day, bought, sold in sorted(bulletins):
        if bought <= 0:
            continue
        if (isin not in last or day - last[isin] > timedelta(days=gap_days)) and bought >= sold:
            out.append((isin, day))
        last[isin] = day
    return out
