"""The EGX intelligence agent's deterministic core: why did a stock move, what preceded it.

The agent (``.claude/skills/omie-agent``) investigates and writes; this module
computes. Every number an explanation rests on comes from here, with the rule
that produced it, so an LLM never supplies a figure (ADR 0052, design in
``docs/design/egx-intelligence-agent.md``).

**Explaining a move** (:func:`explain`) runs fixed rules, in order:

1. **Mechanical first.** A corporate-action quarantine on the day, a known
   ex-date (split, bonus) since the previous session, a change in listed
   shares, or a move beyond EGX's 20% daily limit makes the price change
   mechanical (a bonus issue, a
   split, a rights issue): not a move to explain.
2. **Market, sector or company.** The stock's return beside the EGX 30's and
   its sector peers' median (EGX's own sector, at least ``MIN_PEERS``):
   * *market-wide*: the market moved the same way and explains at least half
     of the stock's move;
   * *sector-wide*: the peer median moved the same way and explains at least
     half;
   * otherwise *company-specific*.
3. **Evidence, tiered:**
   * *direct*: a disclosure by the company published before the session
     closed, within ``DISCLOSURE_WINDOW`` days. Published after the close, it
     is listed as after the move and never offered as its cause;
   * *indirect*: the market or sector move from step 2;
   * *none*: nothing OMIE holds explains it, which is said plainly.
4. **History** (stocks with long series): how often a move this size
   happened before and what followed over 20 sessions. A description of the
   past, never a forecast.

**Pre-move profiles** (:func:`precursors`): for every large move in the long
histories, the state of simple features the sessions before it, against the
same features on every session. Exploratory: a lift found here is a
hypothesis for a pre-registered test (``docs/research/atlas/protocol.md``),
never a signal.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from statistics import median
from typing import Any

__all__ = ["DISCLOSURE_WINDOW", "Evidence", "Explanation", "MIN_PEERS", "Profile", "explain", "movers",
           "precursors", "themes"]

MIN_PEERS = 3
DISCLOSURE_WINDOW = 3                 # calendar days before the session a disclosure may explain it
SHARE_CHANGE = 0.005                  # listed shares changing by more than this is a corporate action
EXPLAINS = 0.5                        # a market or sector move explaining at least half of the stock's
SESSION_CLOSE = time(14, 30)          # EGX continuous trading ends 14:30 Cairo
ANALOG_HORIZON = 20
MOVE_SIGMA = 3.0                      # precursors: a large move is beyond this many own-volatility units
#: EGX's widest daily price limit is 20% (closes at exactly +20.00% seen on 2026-11-05); a one-session move
#: beyond this cannot be ordinary trading: a corporate action, a data break or a session without limits.
BEYOND_LIMIT = 0.22


@dataclass(frozen=True)
class Evidence:
    tier: str                         # direct | after | indirect | mechanical | none
    text: str
    source: str
    when: str | None = None


@dataclass
class Explanation:
    ticker: str
    isin: str
    day: date
    ret: float
    volume_ratio: float | None        # the day's volume over its median of the sessions held before it
    market: float | None
    sector: str | None
    sector_median: float | None
    peers: int
    kind: str                         # mechanical | market-wide | sector-wide | company-specific
    evidence: list[Evidence] = field(default_factory=list)
    history: dict[str, Any] = field(default_factory=dict)

    @property
    def strongest(self) -> str:
        for tier in ("mechanical", "direct", "indirect"):
            if any(e.tier == tier for e in self.evidence):
                return tier
        return "none"


Panel = dict[str, dict[date, tuple[float, float]]]     # ISIN -> session -> (close, volume)


def _ret_on(series: dict[date, tuple[float, float]], day: date) -> float | None:
    """The return into ``day`` from the previous session held; None if either close is missing."""
    before = [d for d in series if d < day]
    if day not in series or not before:
        return None
    prev = series[max(before)][0]
    return series[day][0] / prev - 1 if prev else None


def movers(panel: Panel, day: date, *, n: int = 10, min_value: float = 0.0) -> list[tuple[str, float]]:
    """The ``n`` largest absolute moves into ``day``, from securities that traded that day."""
    out = []
    for isin, series in panel.items():
        r = _ret_on(series, day)
        if r is None or series[day][0] * series[day][1] < min_value:
            continue
        out.append((isin, r))
    return sorted(out, key=lambda x: -abs(x[1]))[:n]


def _cairo(stamp: str) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp)
    except ValueError:
        return None


def explain(isin: str, day: date, panel: Panel, *, tickers: dict[str, str], sectors: dict[str, str],
            market: dict[date, float], disclosures: Sequence[dict[str, Any]] = (),
            quarantined: dict[str, set[date]] | None = None, listed_shares: dict[str, dict[date, float]] | None = None,
            actions: dict[str, dict[date, str]] | None = None,
            history: Sequence[tuple[date, float]] = ()) -> Explanation:
    """Why ``isin`` moved into ``day``: fixed rules over the data passed in, nothing else."""
    series = panel.get(isin, {})
    r = _ret_on(series, day)
    if r is None:
        raise ValueError(f"{tickers.get(isin, isin)}: no return into {day} in the data held")
    before = sorted(d for d in series if d < day)
    vols = [series[d][1] for d in before[-20:] if series[d][1]]
    vratio = series[day][1] / median(vols) if vols and series[day][1] else None
    m = _ret_on({d: (v, 0.0) for d, v in market.items()}, day)
    sector = sectors.get(isin)
    peer_rets = [x for p, s in sectors.items() if s == sector and p != isin
                 for x in [_ret_on(panel.get(p, {}), day)] if x is not None]
    sec_med = median(peer_rets) if len(peer_rets) >= MIN_PEERS else None
    e = Explanation(tickers.get(isin, isin), isin, day, r, vratio, m, sector, sec_med, len(peer_rets), "")

    # 1. mechanical
    if quarantined and day in quarantined.get(isin, set()):
        e.evidence.append(Evidence("mechanical", "corporate-action quarantine on this session (a bonus issue, "
                                   "split, rights issue or unexplained break)", "OMIE corporate-action quarantine"))
    prev_session = before[-1] if before else day
    for ex, what in sorted((actions or {}).get(isin, {}).items()):
        if prev_session < ex <= day:             # the first session on or after the ex-date
            e.evidence.append(Evidence("mechanical", f"{what}, ex-date {ex}", "OMIE corporate-action table", str(ex)))
    if abs(r) > BEYOND_LIMIT:
        e.evidence.append(Evidence("mechanical", f"{r:+.1%} in one session is beyond EGX's 20% daily limit: a "
                                   "corporate action, a data break or a session without limits, not ordinary "
                                   "trading", "EGX trading rules"))
    shares = (listed_shares or {}).get(isin, {})
    held = sorted(d for d in shares if d <= day)
    if len(held) >= 2 and shares[held[-2]] and abs(shares[held[-1]] / shares[held[-2]] - 1) > SHARE_CHANGE \
            and held[-1] == day:
        e.evidence.append(Evidence("mechanical", f"listed shares changed x{shares[held[-1]] / shares[held[-2]]:.3f} "
                                   f"({shares[held[-2]]:,.0f} → {shares[held[-1]]:,.0f})", "EGX stock-info", str(day)))

    # 2. market, sector or company
    def same(x: float | None) -> bool:
        return x is not None and x * r > 0 and abs(x) >= EXPLAINS * abs(r)

    if any(x.tier == "mechanical" for x in e.evidence):
        e.kind = "mechanical"
    elif same(m):
        e.kind = "market-wide"
    elif same(sec_med):
        e.kind = "sector-wide"
    else:
        e.kind = "company-specific"
    if m is not None:
        e.evidence.append(Evidence("indirect" if same(m) else "context", f"EGX 30 {m:+.2%} the same session",
                                   "EGX index"))
    if sec_med is not None:
        e.evidence.append(Evidence("indirect" if same(sec_med) else "context",
                                   f"{sector} peers' median {sec_med:+.2%} ({len(peer_rets)} peers)", "EGX market-watch"))

    # 3. disclosures, before or after the close
    close = datetime.combine(day, SESSION_CLOSE)
    for d in disclosures:
        if d.get("isin") != isin:
            continue
        when = _cairo(str(d.get("published", "")))
        if when is None:
            continue
        local = when.replace(tzinfo=None)
        if day - timedelta(days=DISCLOSURE_WINDOW) <= local.date() <= day:
            tier = "direct" if local <= close else "after"
            e.evidence.append(Evidence(tier, str(d.get("title", ""))[:160], "EGX disclosure", local.isoformat(" ")[:16]))
    if not any(x.tier in ("mechanical", "direct", "indirect") for x in e.evidence):
        e.evidence.append(Evidence("none", "nothing OMIE holds explains this move: no company disclosure before the "
                                   "close, and neither the market nor the sector moved with it", "OMIE"))

    # 4. history, described
    if len(history) > 250:
        e.history = _analogs(history, day, r)
    return e


def _analogs(history: Sequence[tuple[date, float]], day: date, r: float) -> dict[str, Any]:
    days = [d for d, _ in history]
    close = [c for _, c in history]
    rets = [(days[k], close[k] / close[k - 1] - 1) for k in range(1, len(close)) if close[k - 1] and days[k] < day]
    similar = [k for k, (_, x) in enumerate(rets, 1) if x * r > 0 and abs(x) >= abs(r)]
    after = [close[k + ANALOG_HORIZON] / close[k] - 1 for k in similar if k + ANALOG_HORIZON < len(close)
             and days[k + ANALOG_HORIZON] < day]
    years = max((days[-1] - days[0]).days / 365.25, 1e-9)
    return {"since": days[0], "similar": len(similar), "per_year": len(similar) / years,
            "after_n": len(after), "after_median": median(after) if after else None,
            "after_up": sum(1 for x in after if x > 0) / len(after) if after else None}


_STOP = {"the", "of", "from", "for", "and", "to", "a", "an", "in", "on", "co", "company", "company's", "companys",
         "release", "regarding", "s.a.e", "ca", "egypt", "egyptian", "misr", "-", "&"}


def _phrases(title: str, own: set[str]) -> set[str]:
    words = [w.strip("()-.,’'").lower() for w in title.replace("’", "'").split()]
    words = [w for w in words if w and w not in _STOP and w not in own and not w.endswith(".ca")]
    return {" ".join(words[k:k + 3]) for k in range(len(words) - 2)}


def themes(explanations: Sequence[Explanation], *, min_stocks: int = 2) -> list[tuple[str, list[str]]]:
    """Three-word topics shared by the *direct* disclosures of several movers: a cross-company event
    (a gas-supply cut, a regulator's decision) that EGX's sector labels may split apart."""
    by_phrase: dict[str, set[str]] = {}
    for e in explanations:
        own = {w.lower() for w in e.ticker.split()} | {e.ticker.lower()}
        for x in e.evidence:
            if x.tier == "direct":
                for ph in _phrases(x.text, own):
                    by_phrase.setdefault(ph, set()).add(e.ticker)
    found = sorted(((ph, sorted(t)) for ph, t in by_phrase.items() if len(t) >= min_stocks),
                   key=lambda x: (-len(x[1]), x[0]))
    out: list[tuple[str, list[str]]] = []
    for ph, tickers in found:                       # one line per group of stocks, its first phrase
        if not any(set(tickers) <= set(t) for _, t in out):
            out.append((ph, tickers))
    return out


@dataclass(frozen=True)
class Profile:
    feature: str
    moves: int                        # large moves examined
    with_feature: int                 # of them, with the feature before
    base_rate: float                  # share of all sessions with the feature
    lift: float | None                # (with_feature / moves) / base_rate


def precursors(histories: Sequence[tuple[str, Sequence[date], Sequence[float], Sequence[float]]],
               *, sigma_window: int = 60, lookback: int = 5) -> list[Profile]:
    """Features in the ``lookback`` sessions before large moves vs on every session; exploratory only.

    ``histories``: (ISIN, dates, closes, volumes). A large move is a one-session
    return beyond ``MOVE_SIGMA`` times the stock's own trailing standard deviation.
    """
    features: dict[str, Callable[[list[float], list[float], int], bool]] = {
        "volume over 2x its 20-session median, in the 5 sessions before": lambda v, c, k: any(
            v[j] > 2 * median(v[j - 20:j]) for j in range(k - lookback, k) if median(v[j - 20:j]) > 0),
        "a 5-session run-up over 5% before": lambda v, c, k: c[k - 1] / c[k - lookback - 1] - 1 > 0.05,
        "a 5-session fall over 5% before": lambda v, c, k: c[k - 1] / c[k - lookback - 1] - 1 < -0.05,
    }
    hits = {f: [0, 0, 0, 0] for f in features}       # moves, moves with feature, sessions, sessions with feature
    for _, days, close, volume in histories:
        c, v = list(close), list(volume)
        rets = [c[k] / c[k - 1] - 1 if c[k - 1] else 0.0 for k in range(1, len(c))]
        for k in range(max(sigma_window, 25) + 1, len(c)):
            window = rets[k - 1 - sigma_window:k - 1]
            mean = sum(window) / len(window)
            sd = math.sqrt(sum((x - mean) ** 2 for x in window) / (len(window) - 1))
            big = sd > 0 and abs(rets[k - 1]) > MOVE_SIGMA * sd
            for f, test in features.items():
                present = bool(test(v, c, k))
                hits[f][2] += 1
                hits[f][3] += present
                if big:
                    hits[f][0] += 1
                    hits[f][1] += present
    out = []
    for f, (moves, with_f, sessions, base) in hits.items():
        rate = base / sessions if sessions else 0.0
        out.append(Profile(f, moves, with_f, rate, (with_f / moves) / rate if moves and rate else None))
    return out
