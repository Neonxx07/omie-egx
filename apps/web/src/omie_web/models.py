"""Application database schema (PostgreSQL). Market data is *not* stored here.

A scan run stores the signals the engine produced, each with the evidence it
was emitted with — so a signal page shows exactly what was known when it was
made, even after the engine or the data changes. Plans, paper trades and an
audit log are append-friendly; nothing is updated in place except a trade's
close.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

__all__ = ["AuditLog", "Base", "OwnerLimits", "PaperTrade", "Plan", "ScanRun", "SignalRecord"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class ScanRun(Base):
    __tablename__ = "scan_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    as_of: Mapped[date | None] = mapped_column(Date)
    horizon: Mapped[int] = mapped_column(Integer)
    securities: Mapped[int] = mapped_column(Integer)
    family_size: Mapped[int] = mapped_column(Integer)
    engine: Mapped[str] = mapped_column(String(64))
    signals: Mapped[list[SignalRecord]] = relationship(back_populates="scan_run")


class SignalRecord(Base):
    __tablename__ = "signals"
    id: Mapped[int] = mapped_column(primary_key=True)
    scan_run_id: Mapped[int] = mapped_column(ForeignKey("scan_runs.id"), index=True)
    scan_run: Mapped[ScanRun] = relationship(back_populates="signals")
    isin: Mapped[str] = mapped_column(String(12), index=True)
    ticker: Mapped[str] = mapped_column(String(32))
    setup: Mapped[str] = mapped_column(String(64))
    direction: Mapped[str] = mapped_column(String(4))
    as_of: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), index=True)
    horizon: Mapped[int] = mapped_column(Integer)
    occurrences: Mapped[int] = mapped_column(Integer)
    wins: Mapped[int] = mapped_column(Integer)
    hit_rate: Mapped[float | None] = mapped_column(Float)
    ci_low: Mapped[float] = mapped_column(Float)
    ci_high: Mapped[float] = mapped_column(Float)
    base_rate: Mapped[float | None] = mapped_column(Float)
    median_return: Mapped[float | None] = mapped_column(Float)
    p_value: Mapped[float] = mapped_column(Float)
    q_value: Mapped[float] = mapped_column(Float)
    family_size: Mapped[int] = mapped_column(Integer)
    first_date: Mapped[date | None] = mapped_column(Date)
    last_date: Mapped[date | None] = mapped_column(Date)
    excluded_quarantine: Mapped[int] = mapped_column(Integer)
    entry: Mapped[float | None] = mapped_column(Float)
    stop: Mapped[float | None] = mapped_column(Float)
    target: Mapped[float | None] = mapped_column(Float)
    caveats: Mapped[list[str]] = mapped_column(JSON, default=list)
    inputs: Mapped[list[str]] = mapped_column(JSON, default=list)
    t0_eligible: Mapped[bool] = mapped_column(default=False)
    shortable: Mapped[bool] = mapped_column(default=False)


class OwnerLimits(Base):
    """One row. Placeholders until the owner sets real values."""

    __tablename__ = "owner_limits"
    id: Mapped[int] = mapped_column(primary_key=True)
    capital: Mapped[float] = mapped_column(Float, default=100_000.0)
    max_loss_fraction: Mapped[float] = mapped_column(Float, default=0.01)
    position_cap_fraction: Mapped[float] = mapped_column(Float, default=0.20)
    is_placeholder: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    signal_id: Mapped[int | None] = mapped_column(ForeignKey("signals.id"))
    signal: Mapped[SignalRecord | None] = relationship()
    isin: Mapped[str] = mapped_column(String(12))
    ticker: Mapped[str] = mapped_column(String(32))
    direction: Mapped[str] = mapped_column(String(4))
    entry: Mapped[float] = mapped_column(Float)
    stop: Mapped[float] = mapped_column(Float)
    target: Mapped[float] = mapped_column(Float)
    shares: Mapped[int] = mapped_column(Integer)
    risk_per_share: Mapped[float] = mapped_column(Float)
    max_loss: Mapped[float] = mapped_column(Float)
    position_value: Mapped[float] = mapped_column(Float)
    binding_limit: Mapped[str] = mapped_column(String(32))
    limits_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text, default="")


class PaperTrade(Base):
    __tablename__ = "paper_trades"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"), index=True)
    plan: Mapped[Plan] = relationship()
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    open_price: Mapped[float] = mapped_column(Float)
    shares: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_price: Mapped[float | None] = mapped_column(Float)
    close_reason: Mapped[str | None] = mapped_column(String(32))
    pnl: Mapped[float | None] = mapped_column(Float)
    r_multiple: Mapped[float | None] = mapped_column(Float)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
