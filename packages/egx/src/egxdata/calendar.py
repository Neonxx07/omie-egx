"""The EGX trading calendar.

EGX trades **Sunday to Thursday**, 10:00–14:15 EET (``docs/BRIEF.md`` §3).
Reaching for a generic "business days" helper gives Monday–Friday and is
wrong for this venue — a mistake this project has already made once, in the
original fixture generator (ADR 0016).

Until a second venue arrives there is deliberately no venue registry; this
is EGX's calendar and lives with EGX's code. Generalising it is a v2
concern (``docs/design/v2-scope.md`` §1).
"""

from datetime import date

# date.weekday(): Mon=0 ... Sun=6.
EGX_TRADING_WEEKDAYS = frozenset({6, 0, 1, 2, 3})

MARKET_OPEN_EET = "10:00"
MARKET_CLOSE_EET = "14:15"


def is_trading_day(day: date) -> bool:
    """Weekday test only.

    Public holidays are **not** modelled: EGX holidays follow both the
    Gregorian and Hijri calendars, and no authoritative machine-readable
    holiday list is available from a permitted source (``docs/data-sources/egx.md``).
    A day this returns ``True`` for may still have been a holiday, so this is
    a *necessary* condition for trading, not a sufficient one — which is why
    it is used below to flag impossible dates rather than to assert expected
    ones.
    """
    return day.weekday() in EGX_TRADING_WEEKDAYS


def non_trading_days(days: list[date]) -> list[date]:
    """Dates that cannot be EGX trading days.

    A vendor returning a bar dated Friday or Saturday means either the
    vendor's calendar is wrong or the symbol is not what we think it is.
    Either way it is a data-quality finding worth recording rather than
    silently ingesting.
    """
    return [day for day in days if not is_trading_day(day)]
