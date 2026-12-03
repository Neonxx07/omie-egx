"""Events detected as changes between daily EGX reference snapshots.

EGX's ``stock-info`` and ``stock-categories`` feeds describe each listed
security *now*: its liquidity tier (A/B/C/D, SME), short-selling eligibility,
listed shares and index memberships. They have no history, so a change is
only visible as a difference between two captures OMIE made. Each difference
becomes an ``Event``.

**Timestamp = when OMIE first observed the change** (the later capture's
``captured_at``), never earlier. That is an *upper bound* on when the change
became public -- EGX may have announced a tier revision days before it showed
in the feed -- so a study using these timestamps cannot look ahead, but can
place t=0 late. ``metadata["timestamp_basis"]`` says so on every event, and a
study should treat any pre-t=0 movement as possibly post-announcement.

**A partial snapshot does not delist the market.** If a capture holds fewer
than ``min_coverage`` of the previous capture's securities, disappearances
are not reported for that pair (a truncated response is not 40 delistings).

Pure functions over parsed payloads; ``load_snapshots`` is the only I/O.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from core.types import EntityRef

from eventstudy.events import Event

__all__ = [
    "INDEX_FLAGS",
    "TIMESTAMP_BASIS",
    "TIERS",
    "Snapshot",
    "detect_all",
    "detect_changes",
    "load_snapshots",
    "snapshot_from_payloads",
]

TIMESTAMP_BASIS = "first observed by OMIE; upper bound on publication time"

#: Tier lists in ``stock-categories``, in EGX's order. ``shortSelling`` is an
#: eligibility list, not a tier, and is tracked separately.
TIERS = ("categoryA", "categoryB", "categoryC", "categoryD", "sme")

#: ``stock-info`` index-membership flags ("Y" or null), server casing.
INDEX_FLAGS = {
    "casE30": "EGX30", "egX30_CAP": "EGX30 Capped", "egX50": "EGX50",
    "egX70": "EGX70", "egX100": "EGX100", "shariah": "Shariah",
    "tamayouz": "Tamayuz", "volatility": "EGX35-LV",
}


@dataclass(frozen=True)
class Snapshot:
    observed_at: datetime
    ticker: dict[str, str]                 # isin -> Reuters code without ".CA"
    tier: dict[str, str]                   # isin -> tier key
    short_selling: frozenset[str]          # isins
    listed_shares: dict[str, int]          # isin -> shares
    indices: dict[str, frozenset[str]]     # isin -> index names


def _rows(payload: Any) -> list[dict[str, Any]]:
    data = payload.get("data") if isinstance(payload, dict) else None
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def snapshot_from_payloads(observed_at: datetime, stock_info: Any,
                           stock_categories: Any) -> Snapshot:
    """Parse the two raw payloads (as EGX sends them) into one snapshot."""
    ticker: dict[str, str] = {}
    shares: dict[str, int] = {}
    indices: dict[str, frozenset[str]] = {}
    for row in _rows(stock_info):
        isin = str(row.get("isin") or "").strip().upper()
        if not isin:
            continue
        ticker[isin] = str(row.get("reuters") or isin).removesuffix(".CA")
        if isinstance(row.get("listeD_SHARES"), (int, float)):
            shares[isin] = int(row["listeD_SHARES"])
        indices[isin] = frozenset(name for key, name in INDEX_FLAGS.items()
                                  if str(row.get(key) or "").upper() == "Y")

    categories = stock_categories.get("data") if isinstance(stock_categories, dict) else None
    tier: dict[str, str] = {}
    shorting: set[str] = set()
    if isinstance(categories, dict):
        for key in (*TIERS, "shortSelling"):
            for member in categories.get(key) or []:
                isin = str((member or {}).get("symboL_CODE") or "").strip().upper()
                if not isin:
                    continue
                if key == "shortSelling":
                    shorting.add(isin)
                else:
                    tier[isin] = key
    return Snapshot(observed_at, ticker, tier, frozenset(shorting), shares, indices)


def _event(kind: str, isin: str, curr: Snapshot, prev: Snapshot, **detail: Any) -> Event:
    ticker = curr.ticker.get(isin) or prev.ticker.get(isin) or isin
    return Event(
        event_id=f"{kind}:{isin}:{curr.observed_at.isoformat()}",
        event_type=kind,
        timestamp=curr.observed_at,
        scheduled=False,
        entity=EntityRef(ticker=ticker, venue="EGX"),
        metadata={"isin": isin, "timestamp_basis": TIMESTAMP_BASIS,
                  "previous_observation": prev.observed_at.isoformat(), **detail},
    )


def detect_changes(prev: Snapshot, curr: Snapshot, *,
                   min_coverage: float = 0.9) -> list[Event]:
    """Every reference change between two consecutive snapshots."""
    if curr.observed_at <= prev.observed_at:
        raise ValueError("snapshots must be in observation order")
    events: list[Event] = []
    complete = len(curr.ticker) >= min_coverage * len(prev.ticker)

    for isin in sorted(set(curr.ticker) - set(prev.ticker)):
        if prev.ticker:   # the first snapshot is a baseline, not 260 listings
            events.append(_event("new_security", isin, curr, prev))
    if complete:
        for isin in sorted(set(prev.ticker) - set(curr.ticker)):
            events.append(_event("security_disappeared", isin, curr, prev))

    for isin in sorted(set(prev.tier) | set(curr.tier)):
        before, after = prev.tier.get(isin), curr.tier.get(isin)
        if before != after and (after is not None or complete):
            events.append(_event("tier_change", isin, curr, prev, before=before, after=after))

    for isin in sorted(curr.short_selling - prev.short_selling):
        events.append(_event("short_selling_added", isin, curr, prev))
    if complete:
        for isin in sorted(prev.short_selling - curr.short_selling):
            events.append(_event("short_selling_removed", isin, curr, prev))

    for isin in sorted(set(prev.listed_shares) & set(curr.listed_shares)):
        shares_before, shares_after = prev.listed_shares[isin], curr.listed_shares[isin]
        if shares_before != shares_after and shares_before > 0:
            events.append(_event("listed_shares_change", isin, curr, prev,
                                 before=shares_before, after=shares_after,
                                 ratio=shares_after / shares_before))

    for isin in sorted(set(prev.indices) & set(curr.indices)):
        for name in sorted(curr.indices[isin] - prev.indices[isin]):
            events.append(_event("index_added", isin, curr, prev, index=name))
        for name in sorted(prev.indices[isin] - curr.indices[isin]):
            events.append(_event("index_removed", isin, curr, prev, index=name))
    return events


def load_snapshots(daily_root: Path) -> list[Snapshot]:
    """Snapshots from ``raw/daily/<date>/stock-{info,categories}.json``.

    A day needs both files; ``observed_at`` is the later of the two
    ``captured_at`` stamps in their ``.meta.json`` (conservative). Days with
    an identical pair of payloads to the previous day are kept -- they are
    evidence that nothing changed.
    """
    out: list[Snapshot] = []
    for day in sorted(p for p in daily_root.iterdir() if p.is_dir()) if daily_root.is_dir() else []:
        try:
            info = json.loads((day / "stock-info.json").read_text(encoding="utf-8"))
            cats = json.loads((day / "stock-categories.json").read_text(encoding="utf-8"))
            stamps = [json.loads((day / f"{n}.meta.json").read_text(encoding="utf-8"))["captured_at"]
                      for n in ("stock-info", "stock-categories")]
        except (OSError, ValueError, KeyError):
            continue
        out.append(snapshot_from_payloads(max(datetime.fromisoformat(s) for s in stamps),
                                          info, cats))
    return out


def detect_all(snapshots: Sequence[Snapshot], *, min_coverage: float = 0.9) -> list[Event]:
    """Changes across a whole ordered series of snapshots."""
    ordered = sorted(snapshots, key=lambda s: s.observed_at)
    return [e for a, b in zip(ordered, ordered[1:])
            for e in detect_changes(a, b, min_coverage=min_coverage)]
