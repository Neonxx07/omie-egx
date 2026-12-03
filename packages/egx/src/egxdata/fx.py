"""EGP/USD acquisition, from two independent vendors.

The rate is stored as a ``MacroObservation`` rather than as a ``Bar``: it is a
reference series, not a traded security with an open, high, low and volume,
and modelling it as a bar would invent four fields to hold one number.

**Two sources, because this series is load-bearing.** Every USD figure the
platform reports passes through it, so an error here is not one wrong number —
it rescales everything at once, in the same direction, invisibly. EODHD and
Yahoo are both fetched and reconciled, exactly as for prices.

**Coverage differs sharply between them and that decides which to prefer.**
Measured 2026-08-28:

============  =========  ==========================
vendor        sessions   range
============  =========  ==========================
Yahoo         1,300      2021-08-30 → 2026-08-28
EODHD (free)  366        2025-08-28 → 2026-08-28
============  =========  ==========================

Yahoo's five years span every EGP devaluation in the structural-break table;
EODHD's rolling year spans none of them. For this one series Yahoo is the
primary and EODHD is the check, which is the reverse of the arrangement for
prices — and the reason is coverage, recorded here so the asymmetry does not
look like an oversight.

**Yahoo's bars are dated one day after the Egyptian day they describe**
(ADR 0047). Yahoo stamps each ``USDEGP=X`` bar at 00:00 London, Monday to
Friday; Egypt's FX market trades Sunday to Thursday. Each bar carries the
*previous calendar day's* Egyptian rate, so a bar dated Monday is Sunday's
rate and Friday's is Thursday's. Measured 2026-10-09 against the rate implied
by EGX's own CASE30 / CASE30USD pair, 2017–2026: correlation **+0.048** as
Yahoo dates it, **+0.969** re-dated by one day; EGX sessions with a rate rise
from 80.2% (no Sundays) to **99.7%**. The 2024 float shows it plainly: EGX
translated at the new rate on **2024-03-06**, the announcement day, while
Yahoo's bar for 2024-03-06 still carried the old rate and its 2024-03-07 bar
carried the new one. Every observation is therefore re-dated by
``YAHOO_BAR_TO_EGYPT_DAY`` at ingestion, in one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from core.domain import MacroObservation
from core.ingestion import CompletenessLedger
from core.numeraire import EGP_PER_USD
from core.runlog import run_macro_ingestion
from core.store import BitemporalStore

#: Yahoo's symbol for Egyptian pounds per one US dollar. ``EGP=X`` and
#: ``USDEGP=X`` return the same series; ``EGPUSD=X`` is the reciprocal and is
#: deliberately not used -- the inversion is silent, and every USD figure
#: would be wrong by a factor of about 2,500 with nothing looking odd.
YAHOO_SYMBOL = "USDEGP=X"

#: A Yahoo ``USDEGP=X`` bar dated D carries Egypt's rate for D - 1 (ADR 0047).
YAHOO_BAR_TO_EGYPT_DAY = timedelta(days=-1)

#: EODHD's forex symbol for the same quote direction. Its dating convention
#: has **not** been verified against EGX the way Yahoo's was; ``compare``
#: will show a one-day offset if it shares Yahoo's convention.
EODHD_SYMBOL = "USDEGP.FOREX"

SERIES_ID = EGP_PER_USD
UNIT = "egp_per_usd"
MODEL_ID = "egx.fx_egp_usd"

#: A daily move beyond this is flagged for a human rather than accepted
#: quietly. Set above the largest devaluation on record for this pair
#: (the 2024-03-06 float, well under +100%) so a real event does not trip it, but a decimal-point
#: error would.
IMPLAUSIBLE_DAILY_MOVE = 1.0


@dataclass(frozen=True)
class FxIngestion:
    """What one fetch produced, and what looked wrong about it."""

    symbol: str
    source: str
    observations: list[MacroObservation]
    large_moves: list[tuple[date, float]]
    implausible_moves: list[tuple[date, float]]
    completeness: dict[str, object]

    @property
    def first(self) -> date | None:
        return self.observations[0].effective_date if self.observations else None

    @property
    def last(self) -> date | None:
        return self.observations[-1].effective_date if self.observations else None

    def summary(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "source": self.source,
            "observations": len(self.observations),
            "first": self.first.isoformat() if self.first else None,
            "last": self.last.isoformat() if self.last else None,
            "moves_over_5pct": [
                {"date": d.isoformat(), "move": round(m, 6)} for d, m in self.large_moves
            ],
            "implausible_moves": [
                {"date": d.isoformat(), "move": round(m, 6)}
                for d, m in self.implausible_moves
            ],
            "completeness": self.completeness,
        }


def _flag_moves(
    observations: list[MacroObservation],
) -> tuple[list[tuple[date, float]], list[tuple[date, float]]]:
    """Daily moves worth reporting, and ones too large to be believed.

    A currency series is one of the few where a very large single-day move is
    genuine — so this reports rather than rejects. The 2024-03-06 devaluation
    moved the rate by more than half in a day, and that is real, not an error
    to be cleaned away.
    """
    large: list[tuple[date, float]] = []
    implausible: list[tuple[date, float]] = []
    previous: MacroObservation | None = None
    for observation in observations:
        if previous is not None and previous.value > 0:
            move = observation.value / previous.value - 1.0
            if abs(move) > IMPLAUSIBLE_DAILY_MOVE:
                implausible.append((observation.effective_date, move))
            elif abs(move) > 0.05:
                large.append((observation.effective_date, move))
        previous = observation
    return large, implausible


def _observation(day: date, value: float, source: str) -> MacroObservation:
    return MacroObservation(
        series_id=SERIES_ID,
        source=source,
        effective_date=day,
        # A daily FX close is knowable at that day's end. The same imputation
        # ADR 0004 makes for end-of-day prices, and the same caveat: it is our
        # assumption, not the vendor's assertion.
        knowledge_date=datetime.combine(day, datetime.max.time()),
        value=value,
        unit=UNIT,
    )


def fetch_yahoo(ticker_factory: Any | None = None, period: str = "10y") -> FxIngestion:
    """EGP per USD from Yahoo. The primary, on coverage."""
    if ticker_factory is None:  # pragma: no cover - exercised only with network
        import yfinance  # type: ignore[import-untyped]

        def ticker_factory(symbol: str) -> Any:
            return yfinance.Ticker(symbol)

    frame = ticker_factory(YAHOO_SYMBOL).history(period=period, auto_adjust=False)
    ledger = CompletenessLedger(source=f"fx:{YAHOO_SYMBOL}")
    ledger.receive(len(frame))

    observations: list[MacroObservation] = []
    for index, row in frame.iterrows():
        bar_day = index.date() if hasattr(index, "date") else index
        day = bar_day + YAHOO_BAR_TO_EGYPT_DAY
        try:
            value = float(row["Close"])
        except (TypeError, ValueError, KeyError):
            ledger.reject("unparseable_close", f"{day}: Close is not a number", {"date": str(day)})
            continue
        if value <= 0 or value != value:
            ledger.reject("non_positive_rate", f"{day}: rate {value!r}", {"date": str(day)})
            continue
        observations.append(_observation(day, value, "YAHOO"))
        ledger.accept()

    ledger.verify()
    observations.sort(key=lambda o: o.effective_date)
    large, implausible = _flag_moves(observations)
    return FxIngestion(
        symbol=YAHOO_SYMBOL,
        source="YAHOO",
        observations=observations,
        large_moves=large,
        implausible_moves=implausible,
        completeness=ledger.summary(),
    )


def fetch_eodhd(adapter: Any) -> FxIngestion:
    """EGP per USD from EODHD. The check, on a rolling year."""
    report = adapter.fetch_forex(EODHD_SYMBOL)
    observations = [
        _observation(bar.effective_date, bar.close, "EODHD") for bar in report.bars
    ]
    observations.sort(key=lambda o: o.effective_date)
    large, implausible = _flag_moves(observations)
    return FxIngestion(
        symbol=EODHD_SYMBOL,
        source="EODHD",
        observations=observations,
        large_moves=large,
        implausible_moves=implausible,
        completeness=report.completeness,
    )


@dataclass(frozen=True)
class FxAgreement:
    """How far two vendors' rates differ over the days they share."""

    overlapping_days: int
    max_relative_gap: float | None
    median_relative_gap: float | None
    disagreements: list[tuple[date, float, float]]

    def summary(self) -> dict[str, object]:
        return {
            "overlapping_days": self.overlapping_days,
            "max_relative_gap": self.max_relative_gap,
            "median_relative_gap": self.median_relative_gap,
            "disagreements": [
                {"date": d.isoformat(), "a": a, "b": b} for d, a, b in self.disagreements
            ],
        }


def compare(a: FxIngestion, b: FxIngestion, tolerance: float = 0.005) -> FxAgreement:
    """Reconcile two vendors' rate series over their overlap."""
    left = {o.effective_date: o.value for o in a.observations}
    right = {o.effective_date: o.value for o in b.observations}
    shared = sorted(set(left) & set(right))

    gaps: list[float] = []
    disagreements: list[tuple[date, float, float]] = []
    for day in shared:
        denominator = max(left[day], right[day])
        if denominator <= 0:
            continue
        gap = abs(left[day] - right[day]) / denominator
        gaps.append(gap)
        if gap > tolerance:
            disagreements.append((day, left[day], right[day]))

    ordered = sorted(gaps)
    return FxAgreement(
        overlapping_days=len(shared),
        max_relative_gap=max(gaps) if gaps else None,
        median_relative_gap=ordered[len(ordered) // 2] if ordered else None,
        disagreements=disagreements,
    )


@dataclass(frozen=True)
class BreakCheck:
    """Whether a seeded structural break shows up in the rate series."""

    description: str
    seeded_on: date
    observed_on: date | None
    move: float | None
    lag_sessions: int | None

    @property
    def confirmed(self) -> bool:
        return self.observed_on is not None

    def summary(self) -> dict[str, object]:
        return {
            "description": self.description,
            "seeded_on": self.seeded_on.isoformat(),
            "observed_on": self.observed_on.isoformat() if self.observed_on else None,
            "move": round(self.move, 6) if self.move is not None else None,
            "lag_sessions": self.lag_sessions,
            "confirmed": self.confirmed,
        }


def validate_against_breaks(
    ingestion: FxIngestion,
    breaks: list[Any],
    window_sessions: int = 3,
    threshold: float = 0.05,
) -> list[BreakCheck]:
    """Cross-check seeded currency breaks against the rate series itself.

    Two independent parts of the system are compared: ``core.seeds``, which
    was typed in from the historical record, and a vendor's daily rates. A
    seeded devaluation that leaves no mark on the rate is either the wrong
    date or the wrong series, and both are worth knowing before anything is
    denominated in USD.

    Measured 2026-08-28 every break appeared at **T+1** in Yahoo's dating,
    and that lag was explained here as the announcement/price distinction of
    ADR 0013. **That explanation was wrong** (ADR 0047): EGX's own USD index
    moved on the announcement day itself. The lag was Yahoo's bar dating.
    With bars re-dated at ingestion, each break is confirmed at **T+0**.
    """
    days = [o.effective_date for o in ingestion.observations]
    values = {o.effective_date: o.value for o in ingestion.observations}
    checks: list[BreakCheck] = []

    for brk in breaks:
        seeded = getattr(brk, "starts")
        description = getattr(brk, "description")
        candidates = [d for d in days if d >= seeded][: window_sessions + 1]

        found: tuple[date, float] | None = None
        for day in candidates:
            position = days.index(day)
            if position == 0:
                continue
            previous = days[position - 1]
            if values[previous] <= 0:
                continue
            move = values[day] / values[previous] - 1.0
            if abs(move) >= threshold:
                found = (day, move)
                break

        checks.append(
            BreakCheck(
                description=description,
                seeded_on=seeded,
                observed_on=found[0] if found else None,
                move=found[1] if found else None,
                lag_sessions=(
                    days.index(found[0]) - days.index(candidates[0]) if found else None
                ),
            )
        )
    return checks


def run_fx_ingestion(
    store: BitemporalStore, ingestion: FxIngestion
) -> Any:
    """Seed and log, through the chokepoint every acquisition uses."""
    return run_macro_ingestion(
        store,
        model_id=MODEL_ID,
        parameters={
            "series_id": SERIES_ID,
            "symbol": ingestion.symbol,
            "source": ingestion.source,
            "unit": UNIT,
        },
        fetch=lambda: ingestion.observations,
    )
