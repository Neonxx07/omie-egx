"""OMIE's own EGX data, shaped for the trader. Private: never served.

Daily series per security = the split-adjusted price history
(``gold/adjusted_prices``, EGX BFF close + volume) followed by the daily
market-watch captures after it ends (``raw/daily/*/market-watch.json``,
session from ``writeTime``). The splice is checked: where both cover a
session, their closes must agree within ``SPLICE_TOLERANCE``, else the series
is cut at the splice (a corporate action after the history ended would
otherwise look like a move). Quarantined sessions come from
``gold/corporate_action_quarantine``; tiers and short-selling eligibility from
the latest ``stock-categories`` capture.

A security EGX's price history has not supplied (its archive refused or not
yet collected) may instead start from a **vendor history** the owner's own
subscription supplies (``external/eodhd_bars``, raw traded closes, about one
year on the free tier). It is spliced to the captures by the same check, cut
after any one-day move larger than ``MAX_DAILY_MOVE`` (beyond EGX's price
limits, so a corporate action the vendor's raw closes do not adjust for), and
names its source in the series' inputs. Where EGX's own history exists for
that security but no action list could be checked against it (Yahoo has none),
EGX's history -- documented actions applied, cut by the same rule -- replaces
the vendor's when it is longer, since it is the exchange's own record.

No ESTHMR data is read here, by design (ADR 0048 §5).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from trader.signals import Array

__all__ = ["INPUTS", "UNCHECKED_INPUTS", "VENDOR_DIR", "VENDOR_INPUTS", "Series", "load_market",
           "source_disagreements"]

SPLICE_TOLERANCE = 0.01
#: Sessions compared, most recent first, when two sources hold the same security's closes.
CROSS_CHECK_SESSIONS = 60
#: Wider than the splice's: under EGP 1 half a piaster is over 1% (KRDI 2026-08-04, EGX
#: 0.385 vs EODHD 0.39), a last-trade-versus-official-close difference, not an error.
CROSS_CHECK_TOLERANCE = 0.02
MAX_DAILY_MOVE = 0.25
VENDOR_DIR = Path("external") / "eodhd_bars"
INPUTS = ("EGX BFF price-volume-points (adjusted)", "EGX BFF market-watch daily captures",
          "OMIE corporate-action quarantine")
VENDOR_INPUTS = ("EODHD end-of-day closes (owner's subscription)", "EGX BFF market-watch daily captures",
                 "OMIE corporate-action quarantine")
UNCHECKED_INPUTS = ("EGX BFF price-volume-points (documented actions only; no vendor action list)",
                    "EGX BFF market-watch daily captures", "OMIE corporate-action quarantine")


@dataclass
class Series:
    isin: str
    ticker: str
    dates: list[date]
    close: Array
    volume: Array
    quarantined: set[int]
    tier: str | None = None
    shortable: bool = False
    notes: list[str] = field(default_factory=list)
    inputs: tuple[str, ...] = INPUTS


def _market_watch(root: Path) -> dict[str, dict[date, tuple[float, float]]]:
    out: dict[str, dict[date, tuple[float, float]]] = {}
    for path in sorted((root / "raw" / "daily").glob("*/market-watch.json")):
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))["data"]["data"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for r in rows:
            wt, price = str(r.get("writeTime") or ""), r.get("closePrice") or r.get("lastPrice")
            if len(wt) < 8 or not price:
                continue
            day = date(int(wt[:4]), int(wt[4:6]), int(wt[6:8]))
            out.setdefault(str(r["isin"]), {})[day] = (float(price), float(r.get("volume") or 0))
    return out


def _tiers(root: Path) -> tuple[dict[str, str], set[str]]:
    captures = sorted((root / "raw" / "daily").glob("*/stock-categories.json"))
    if not captures:
        return {}, set()
    data = json.loads(captures[-1].read_text(encoding="utf-8")).get("data") or {}
    tiers: dict[str, str] = {}
    for key in ("categoryA", "categoryB", "categoryC", "categoryD", "sme"):
        for m in data.get(key) or []:
            tiers[str(m.get("symboL_CODE"))] = key
    short = {str(m.get("symboL_CODE")) for m in data.get("shortSelling") or []}
    return tiers, short


def load_market(root: Path) -> list[Series]:
    import polars as pl

    every = pl.read_parquet(root / "gold" / "adjusted_prices" / "adjusted_prices.parquet").sort(["isin", "trade_date"])
    adjusted = every.filter(pl.col("actions_checked"))
    unchecked = every.filter(~pl.col("actions_checked"))
    names = dict(pl.read_parquet(root / "silver" / "securities" / "securities.parquet")
                 .select(["isin", "ticker"]).iter_rows())
    q_path = root / "gold" / "corporate_action_quarantine" / "quarantine.parquet"
    quarantine: dict[str, set[date]] = {}
    if q_path.exists():
        for isin, session in pl.read_parquet(q_path).select(["isin", "session"]).iter_rows():
            quarantine.setdefault(isin, set()).add(session)
    recent = _market_watch(root)
    tiers, shortable = _tiers(root)

    histories: dict[str, tuple[list[date], list[float], list[float], tuple[str, ...], list[str]]] = {}
    for isin in adjusted["isin"].unique().sort().to_list():
        hist = adjusted.filter(pl.col("isin") == isin)
        histories[isin] = (hist["trade_date"].to_list(), [float(x) for x in hist["close"].to_list()],
                           [float(x or 0) for x in hist["volume"].to_list()], INPUTS, [])
    for path in sorted((root / VENDOR_DIR).glob("*.parquet")):
        isin = path.stem
        if isin in histories:
            continue
        histories[isin] = _vendor_history(pl.read_parquet(path).sort("trade_date"))
        own = unchecked.filter(pl.col("isin") == isin)
        if own.height:
            candidate = _vendor_history(own, UNCHECKED_INPUTS)
            if len(candidate[0]) > len(histories[isin][0]):
                histories[isin] = candidate

    out: list[Series] = []
    for isin, (days, close, vol, inputs, notes) in sorted(histories.items()):
        if not days:
            continue
        live = recent.get(isin, {})
        overlap = [d for d in live if d in set(days)]
        if overlap:
            d0 = max(overlap)
            ratio = live[d0][0] / close[days.index(d0)]
            if abs(ratio - 1) > SPLICE_TOLERANCE:
                notes.append(f"splice mismatch on {d0} (ratio {ratio:.3f}); daily captures not appended")
                live = {}
        for d in sorted(x for x in live if x > days[-1]):
            days.append(d)
            close.append(live[d][0])
            vol.append(live[d][1])
        qset = {i for i, d in enumerate(days) if d in quarantine.get(isin, set())}
        out.append(Series(isin, names.get(isin, isin), days, np.asarray(close), np.asarray(vol),
                          qset, tiers.get(isin), isin in shortable, notes, inputs))
    return out


def _vendor_history(frame: Any, inputs: tuple[str, ...] = VENDOR_INPUTS
                    ) -> tuple[list[date], list[float], list[float], tuple[str, ...], list[str]]:
    """Closes no vendor action list has checked, cut after the last one-day move EGX's limits could not produce."""
    days: list[date] = frame["trade_date"].to_list()
    close = [float(x) for x in frame["close"].to_list()]
    vol = [float(x or 0) for x in frame["volume"].to_list()]
    notes = [f"history from {inputs[0]}, {days[0] if days else '-'} onwards"]
    jumps = [k for k in range(1, len(close)) if abs(close[k] / close[k - 1] - 1) > MAX_DAILY_MOVE]
    if jumps:
        k = jumps[-1]
        notes.append(f"cut at {days[k]}: a {close[k] / close[k - 1] - 1:+.0%} one-day move, likely a corporate "
                     "action the raw closes do not adjust for")
        days, close, vol = days[k:], close[k:], vol[k:]
    return days, close, vol, inputs, notes


def source_disagreements(root: Path, tolerance: float = CROSS_CHECK_TOLERANCE) -> list[str]:
    """Sessions in the last ``CROSS_CHECK_SESSIONS`` where EGX's raw close and the vendor's
    raw close for the same security differ by more than ``tolerance``. Both are unadjusted,
    so they must agree; a difference is a data error in one of them, worth knowing before
    either is trusted."""
    import polars as pl

    silver = root / "silver" / "daily_prices" / "daily_prices.parquet"
    if not silver.exists():
        return []
    egx = pl.read_parquet(silver).select(["isin", "trade_date", "close"])
    names = dict(pl.read_parquet(root / "silver" / "securities" / "securities.parquet")
                 .select(["isin", "ticker"]).iter_rows())
    out: list[str] = []
    for path in sorted((root / VENDOR_DIR).glob("*.parquet")):
        isin = path.stem
        both = (egx.filter(pl.col("isin") == isin)
                .join(pl.read_parquet(path).select(["trade_date", pl.col("close").alias("vendor")]),
                      on="trade_date")
                .sort("trade_date").tail(CROSS_CHECK_SESSIONS))
        bad = both.filter(((pl.col("vendor") / pl.col("close")) - 1).abs() > tolerance)
        if bad.height:
            worst = bad.with_columns(((pl.col("vendor") / pl.col("close")) - 1).abs().alias("gap")) \
                .sort("gap").row(-1, named=True)
            out.append(f"{names.get(isin, isin)}: EGX and EODHD closes differ on {bad.height} of the last "
                       f"{both.height} sessions (worst {worst['trade_date']}: EGX {worst['close']:g}, "
                       f"EODHD {worst['vendor']:g})")
    return out
