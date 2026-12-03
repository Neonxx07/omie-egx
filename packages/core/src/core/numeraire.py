"""Converting values and returns between EGP and USD, without inventing a rate.

``docs/BRIEF.md`` §1 requires it twice: *"Returns carry their numeraire. EGP
and USD, always both, never implicit"* and *"Model in real terms or USD, never
nominal EGP."*

The reason is not tidiness. Between 2022-03-21 and 2024-03-06 the pound lost
roughly two thirds of its dollar value, including a **single session in which
EGP per USD rose by more than half** (dates are Egyptian sessions; ADR 0047
corrected a one-day vendor dating offset). Over a stretch like that a nominal
EGP gain is a USD loss (SYNTHETIC illustration: +20% in EGP with the rate up
50% is −20% in USD). A
return reported without its numeraire is not imprecise; it has the wrong sign.

Three rules, and they are the whole module:

**No forward-fill, ever.** If there is no rate on the exact date, the
conversion is ``Unavailable`` with a reason. Carrying yesterday's rate across
a devaluation would hide the devaluation — the one event the conversion exists
to capture. This is the same rule ``eventstudy.returns`` applies to prices,
for the same reason.

**Rates obey ``asof``.** A conversion positioned in the past may only use
rates knowable then, or it leaks tomorrow's exchange rate into yesterday's
research.

**A converted value says it was converted.** ``ConvertedValue`` carries both
sides and the rates used, so a USD figure can always be walked back to the EGP
figure and the two rates that produced it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Mapping

from core.types import Currency

#: The series this module expects: Egyptian pounds per one US dollar.
#:
#: The direction is stated here because getting it inverted is silent — both
#: orientations are plausible-looking positive numbers, and a study would run
#: to completion with every USD figure wrong by a factor of ~2,500.
EGP_PER_USD = "EGP_PER_USD"


class NumeraireError(Exception):
    """A conversion was requested that cannot be performed honestly."""


@dataclass(frozen=True)
class FxRate:
    """One exchange-rate observation, with the date it became knowable."""

    on: date
    egp_per_usd: float
    knowledge_date: datetime
    source: str

    def __post_init__(self) -> None:
        if self.egp_per_usd <= 0:
            raise ValueError(
                f"egp_per_usd must be positive, got {self.egp_per_usd!r}. A "
                "non-positive rate is not a rate."
            )


@dataclass(frozen=True)
class Unavailable:
    """A conversion that could not be performed, and exactly why.

    Returned rather than raised: one missing rate in a long series should
    leave a hole that is visible in the output, not end the computation.
    """

    reason: str
    missing_dates: tuple[date, ...] = ()

    @property
    def available(self) -> bool:
        return False


@dataclass(frozen=True)
class ConvertedValue:
    """A value in both numeraires, plus the rates that connect them."""

    egp: float
    usd: float
    rate_used: float
    rate_date: date
    rate_source: str

    @property
    def available(self) -> bool:
        return True

    def summary(self) -> dict[str, object]:
        return {
            "egp": self.egp,
            "usd": self.usd,
            "egp_per_usd": self.rate_used,
            "rate_date": self.rate_date.isoformat(),
            "rate_source": self.rate_source,
        }


@dataclass(frozen=True)
class ConvertedReturn:
    """A return in both numeraires, and the two rates that separate them.

    ``fx_effect`` is the part of the difference attributable to the currency
    alone. Reporting it is what turns "the USD number is different" into "the
    USD number is different *because the pound moved 60% that session*".
    """

    egp_return: float
    usd_return: float
    rate_start: float
    rate_end: float
    start: date
    end: date
    rate_source: str

    @property
    def available(self) -> bool:
        return True

    @property
    def fx_effect(self) -> float:
        """Return contribution of the currency move alone."""
        return self.rate_start / self.rate_end - 1.0

    def summary(self) -> dict[str, object]:
        return {
            "egp_return": self.egp_return,
            "usd_return": self.usd_return,
            "fx_effect": self.fx_effect,
            "egp_per_usd_start": self.rate_start,
            "egp_per_usd_end": self.rate_end,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "rate_source": self.rate_source,
        }


class FxSeries:
    """EGP-per-USD rates, queryable point-in-time.

    Deliberately offers **no** "nearest rate" or "last known rate" accessor.
    Every such convenience is a forward-fill wearing a different name, and the
    one place it would be used is the place it does most damage: a date with
    no rate is very often a date around a disruption.
    """

    def __init__(self, rates: list[FxRate]) -> None:
        # Every vintage is kept. Collapsing to one rate per day at
        # construction would make `asof` unable to recover an earlier print:
        # the revision would already have replaced it, and a query positioned
        # before the revision would return nothing rather than the rate that
        # was actually known then. Resolution happens at query time instead.
        self._rates: list[FxRate] = sorted(rates, key=lambda r: (r.on, r.knowledge_date))

    @classmethod
    def from_observations(
        cls, observations: list[object], source: str = "unknown"
    ) -> "FxSeries":
        """Build from ``MacroObservation`` rows without importing the store."""
        rates: list[FxRate] = []
        for observation in observations:
            rates.append(
                FxRate(
                    on=getattr(observation, "effective_date"),
                    egp_per_usd=float(getattr(observation, "value")),
                    knowledge_date=getattr(observation, "knowledge_date"),
                    source=getattr(observation, "source", source),
                )
            )
        return cls(rates)

    def asof(self, asof: datetime) -> "FxSeries":
        """The series as it was knowable at ``asof``."""
        return FxSeries([r for r in self._rates if r.knowledge_date <= asof])

    def on(self, day: date) -> FxRate | None:
        """The rate for exactly ``day``, or ``None``. Never a neighbour.

        Where a day has several vintages, the most recently known wins -- a
        revision supersedes the first print. Filter with ``asof`` first to ask
        what was known at a past moment.
        """
        candidates = [r for r in self._rates if r.on == day]
        if not candidates:
            return None
        return max(candidates, key=lambda r: r.knowledge_date)

    @property
    def dates(self) -> list[date]:
        return sorted({r.on for r in self._rates})

    def __len__(self) -> int:
        """Distinct dates, not vintages."""
        return len(self.dates)


def convert_amount(
    amount: float,
    on: date,
    fx: FxSeries,
    from_currency: Currency = Currency.EGP,
) -> ConvertedValue | Unavailable:
    """One monetary amount in both numeraires, using ``on``'s rate only."""
    rate = fx.on(on)
    if rate is None:
        return Unavailable(
            reason=(
                f"no EGP/USD rate for {on.isoformat()}; refusing to carry a "
                "neighbouring day's rate, which would hide any move that "
                "happened on this date"
            ),
            missing_dates=(on,),
        )

    if from_currency is Currency.EGP:
        egp, usd = amount, amount / rate.egp_per_usd
    else:
        egp, usd = amount * rate.egp_per_usd, amount

    return ConvertedValue(
        egp=egp,
        usd=usd,
        rate_used=rate.egp_per_usd,
        rate_date=rate.on,
        rate_source=rate.source,
    )


def convert_return(
    egp_return: float, start: date, end: date, fx: FxSeries
) -> ConvertedReturn | Unavailable:
    """An EGP return restated in USD over the same window.

    ``(1 + r_usd) = (1 + r_egp) × (X_start / X_end)`` where ``X`` is EGP per
    USD. Both endpoints are required; there is no partial answer, because a
    return computed from one real rate and one guessed one is not a return.
    """
    if end < start:
        raise NumeraireError(
            f"end {end.isoformat()} precedes start {start.isoformat()}"
        )

    rate_start, rate_end = fx.on(start), fx.on(end)
    missing = tuple(
        day for day, rate in ((start, rate_start), (end, rate_end)) if rate is None
    )
    if rate_start is None or rate_end is None:
        return Unavailable(
            reason=(
                "an EGP return cannot be restated in USD without a rate at both "
                f"ends of the window; missing {', '.join(d.isoformat() for d in missing)}"
            ),
            missing_dates=missing,
        )

    usd_return = (1.0 + egp_return) * (rate_start.egp_per_usd / rate_end.egp_per_usd) - 1.0
    return ConvertedReturn(
        egp_return=egp_return,
        usd_return=usd_return,
        rate_start=rate_start.egp_per_usd,
        rate_end=rate_end.egp_per_usd,
        start=start,
        end=end,
        rate_source=rate_start.source,
    )


def convert_series(
    values: Mapping[date, float], fx: FxSeries
) -> tuple[dict[date, ConvertedValue], dict[date, Unavailable]]:
    """Convert many amounts, returning the conversions and the holes apart.

    Two dictionaries rather than one with ``None`` values: the holes are a
    result in their own right, and a caller that ignores them has to do so
    deliberately.
    """
    done: dict[date, ConvertedValue] = {}
    missing: dict[date, Unavailable] = {}
    for day, amount in values.items():
        outcome = convert_amount(amount, day, fx)
        if isinstance(outcome, ConvertedValue):
            done[day] = outcome
        else:
            missing[day] = outcome
    return done, missing
