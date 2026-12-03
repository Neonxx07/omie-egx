"""The daily scanner: every setup on every security, signals with evidence.

EGX rules the scan states rather than assumes: whether the security is in a
tier eligible for same-day (T+0) trading and margin (categories A and B per
EGX's own labels), and whether it may be sold short (the securities lending
and borrowing list). A SELL signal on a security that cannot be shorted is a
signal to exit a holding, and says so.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from trader.data import Series
from trader.engine import DEFAULT_HORIZON, evaluate, signal_today
from trader.signals import SETUPS, Direction, Setup, Signal, SignalStatus, benjamini_hochberg

__all__ = ["ScanResult", "scan"]

T0_TIERS = frozenset({"categoryA", "categoryB"})


@dataclass(frozen=True)
class ScanResult:
    signal: Signal
    t0_eligible: bool
    shortable: bool

    @property
    def caveats(self) -> tuple[str, ...]:
        out = list(self.signal.notes)
        if self.signal.direction is Direction.SELL and not self.shortable:
            out.append("not on the short-selling list: SELL means exit a holding, not open a short")
        if not self.t0_eligible:
            out.append("not in a T+0 tier: same-day round trips are not allowed")
        return tuple(out)


def scan(market: list[Series], setups: tuple[Setup, ...] = SETUPS,
         horizon: int = DEFAULT_HORIZON) -> list[ScanResult]:
    """Signals that fired on each security's latest session, ranked:
    actionable first, then by the margin of the hit rate over the base rate.

    The false-discovery family is **every security × setup the scan could
    have reported**, whether or not it fired today — that is the number of
    chances the scan had to find something by luck.
    """
    family: dict[tuple[str, str], float] = {}
    for s in market:
        if len(s.close) < 2 * horizon:
            continue
        for setup in setups:
            family[(s.isin, setup.name)] = evaluate(
                setup, s.dates, s.close, s.volume, s.quarantined, horizon).p_value
    keys = list(family)
    qvalues = dict(zip(keys, benjamini_hochberg([family[k] for k in keys])))

    results: list[ScanResult] = []
    for s in market:
        for setup in setups:
            sig = signal_today(setup, s.isin, s.ticker, s.dates, s.close, s.volume, s.quarantined,
                               s.inputs, horizon)
            if sig is not None:
                evidence = replace(sig.evidence, q_value=qvalues.get((s.isin, setup.name), 1.0),
                                   family_size=len(keys))
                results.append(ScanResult(replace(sig, evidence=evidence), s.tier in T0_TIERS, s.shortable))

    def rank(r: ScanResult) -> tuple[int, float]:
        e = r.signal.evidence
        edge = (e.hit_rate or 0) - (e.base_rate or 0)
        order = {SignalStatus.ACTIONABLE: 0, SignalStatus.NO_EDGE: 1, SignalStatus.INSUFFICIENT_EVIDENCE: 2}
        return order[r.signal.status], -edge
    return sorted(results, key=rank)
