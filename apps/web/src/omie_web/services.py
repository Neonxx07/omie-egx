"""Application services: the vertical slice scanner → signal → plan → paper trade.

Every calculation is the engine's (``trader.scan``, ``trader.sizing``); this
module persists results and records each write in the audit log. A plan is
always sized against the owner's limits as they stood when it was made, and
that snapshot is stored with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from trader.data import Series, load_market
from trader.scan import ScanResult, scan
from trader.signals import Direction
from trader.sizing import Limits, close_trade, size_position

from omie_web.models import AuditLog, OwnerLimits, PaperTrade, Plan, ScanRun, SignalRecord

__all__ = ["ENGINE", "TrackRow", "close_paper_trade", "create_plan", "get_limits", "latest_scan",
           "open_paper_trade", "run_scan", "set_limits", "track_record"]

ENGINE = "trader 0.1 (FDR-controlled daily setups)"


def _audit(session: Session, action: str, target: str, **detail: Any) -> None:
    session.add(AuditLog(action=action, target=target, detail=detail))


def run_scan(session: Session, warehouse_root: Path, *, horizon: int = 20,
             loader: Callable[[Path], list[Series]] = load_market) -> ScanRun:
    market = loader(warehouse_root)
    results: list[ScanResult] = scan(market, horizon=horizon)
    family = results[0].signal.evidence.family_size if results else 0
    run = ScanRun(as_of=max((s.dates[-1] for s in market), default=None), horizon=horizon,
                  securities=len(market), family_size=family, engine=ENGINE)
    session.add(run)
    for r in results:
        sig, e, plan = r.signal, r.signal.evidence, r.signal.plan
        run.signals.append(SignalRecord(
            isin=sig.isin, ticker=sig.ticker, setup=sig.setup, direction=sig.direction.value,
            as_of=sig.as_of, status=sig.status.value, horizon=e.horizon, occurrences=e.occurrences,
            wins=e.wins, hit_rate=e.hit_rate, ci_low=e.hit_rate_interval[0], ci_high=e.hit_rate_interval[1],
            base_rate=e.base_rate, median_return=e.median_return, p_value=e.p_value, q_value=e.q_value,
            family_size=e.family_size, first_date=e.first_date, last_date=e.last_date,
            excluded_quarantine=e.excluded_quarantine,
            entry=plan.entry if plan else None, stop=plan.stop if plan else None,
            target=plan.target if plan else None, caveats=list(r.caveats), inputs=list(sig.inputs),
            t0_eligible=r.t0_eligible, shortable=r.shortable))
    session.flush()
    _audit(session, "scan", f"scan_run:{run.id}", signals=len(results), securities=len(market))
    return run


def latest_scan(session: Session) -> ScanRun | None:
    return session.scalars(select(ScanRun).order_by(ScanRun.id.desc()).limit(1)).first()


def get_limits(session: Session) -> OwnerLimits:
    row = session.get(OwnerLimits, 1)
    if row is None:
        row = OwnerLimits(id=1)
        session.add(row)
        session.flush()
    return row


def set_limits(session: Session, capital: float, max_loss_fraction: float,
               position_cap_fraction: float) -> OwnerLimits:
    Limits(capital, max_loss_fraction, position_cap_fraction)          # validates
    row = get_limits(session)
    row.capital, row.max_loss_fraction, row.position_cap_fraction = (
        capital, max_loss_fraction, position_cap_fraction)
    row.is_placeholder, row.updated_at = False, datetime.now(timezone.utc)
    _audit(session, "limits", "owner_limits:1", capital=capital, max_loss=max_loss_fraction,
           cap=position_cap_fraction)
    return row


def create_plan(session: Session, *, isin: str, ticker: str, direction: str, entry: float,
                stop: float, target: float, signal_id: int | None = None, note: str = "") -> Plan:
    d = Direction(direction)
    if (target - entry) * d.sign <= 0:
        raise ValueError(f"a {d.value} target must be on the winning side of the entry")
    lim_row = get_limits(session)
    limits = Limits(lim_row.capital, lim_row.max_loss_fraction, lim_row.position_cap_fraction)
    sizing = size_position(d, entry, stop, limits)
    plan = Plan(signal_id=signal_id, isin=isin, ticker=ticker, direction=d.value, entry=entry,
                stop=stop, target=target, shares=sizing.shares, risk_per_share=sizing.risk_per_share,
                max_loss=sizing.max_loss, position_value=sizing.position_value,
                binding_limit=sizing.binding_limit,
                limits_snapshot={"capital": limits.capital, "max_loss_fraction": limits.max_loss_fraction,
                                 "position_cap_fraction": limits.position_cap_fraction,
                                 "placeholder": lim_row.is_placeholder},
                note=note)
    session.add(plan)
    session.flush()
    _audit(session, "plan", f"plan:{plan.id}", signal_id=signal_id, shares=sizing.shares)
    return plan


def open_paper_trade(session: Session, plan_id: int, open_price: float | None = None) -> PaperTrade:
    plan = session.get(Plan, plan_id)
    if plan is None:
        raise LookupError(f"no plan {plan_id}")
    if plan.shares <= 0:
        raise ValueError("the plan sizes to zero shares inside the owner's limits")
    trade = PaperTrade(plan_id=plan.id, open_price=open_price if open_price is not None else plan.entry,
                       shares=plan.shares)
    session.add(trade)
    session.flush()
    _audit(session, "open", f"paper_trade:{trade.id}", plan_id=plan.id, price=trade.open_price)
    return trade


def close_paper_trade(session: Session, trade_id: int, close_price: float, reason: str) -> PaperTrade:
    trade = session.get(PaperTrade, trade_id)
    if trade is None:
        raise LookupError(f"no paper trade {trade_id}")
    if trade.status != "open":
        raise ValueError("trade already closed")
    result = close_trade(Direction(trade.plan.direction), trade.open_price, close_price, trade.shares,
                         trade.plan.risk_per_share)
    trade.status, trade.closed_at = "closed", datetime.now(timezone.utc)
    trade.close_price, trade.close_reason = close_price, reason
    trade.pnl, trade.r_multiple = result.pnl, result.r_multiple
    _audit(session, "close", f"paper_trade:{trade.id}", price=close_price, reason=reason,
           pnl=result.pnl, r=result.r_multiple)
    return trade


@dataclass(frozen=True)
class TrackRow:
    setup: str
    closed: int
    wins: int
    average_r: float | None
    total_pnl: float


def track_record(session: Session) -> list[TrackRow]:
    """Paper results per setup (manual plans count as ``manual``). The live
    record each signal carries alongside its historical evidence (ADR 0048)."""
    rows: dict[str, list[PaperTrade]] = {}
    for t in session.scalars(select(PaperTrade).where(PaperTrade.status == "closed")):
        key = t.plan.signal.setup if t.plan.signal else "manual"
        rows.setdefault(key, []).append(t)
    out = []
    for setup, trades in sorted(rows.items()):
        rs = [t.r_multiple for t in trades if t.r_multiple is not None]
        out.append(TrackRow(setup, len(trades), sum(1 for t in trades if (t.pnl or 0) > 0),
                            sum(rs) / len(rs) if rs else None, sum(t.pnl or 0 for t in trades)))
    return out
