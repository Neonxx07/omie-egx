"""Which registered card features and situation types hold, per stock and session.

Why this exists: the situation list and every feature level are pre-registered in
``docs/research/atlas/cards_prereg.md`` (§1 features, §2 pool, §3 types) and
``cards_prereg_addendum1_rsi.md`` (§1 RSI features, §2 types D1, D2, U1). The case counter
(C3) must read the levels exactly as they were registered, so this module computes them as
pure functions on frames the caller passes in: it reads nothing, counts no episode and makes
no outcome. Tests use made-up data only.

No look-ahead: every value on session *d* uses only rows dated on or before *d*, and a
divergence is placed five sessions after the swing it rests on -- the session it could first
be known.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

import polars as pl

from trader.value_quality import (
    FINANCIAL_SECTORS,
    LIQUIDITY_SESSIONS,
    MIN_TRADED_SHARE,
    MIN_VALUE_TRADED,
    eligible_snapshot,
    known_date,
    score,
)

__all__ = [
    "month_ends",
    "DIV_MAX_GAP",
    "DIV_MIN_GAP",
    "QUARANTINE_SESSIONS",
    "RSI_LENGTH",
    "STRETCH_LIMIT",
    "STRETCH_SESSIONS",
    "SWING_SIDE",
    "TYPES",
    "TREND_SESSIONS",
    "URSI_LENGTH",
    "URSI_MIN_SESSIONS",
    "URSI_SIGNAL",
    "VOL_LONG",
    "VOL_MULTIPLE",
    "VOL_SHORT",
    "divergence",
    "in_pool",
    "price_features",
    "profit_levels",
    "situations",
    "swings",
    "ultimate_rsi",
    "vq_levels",
    "wilder_rsi",
]

RSI_LENGTH = 14
URSI_LENGTH = 14
URSI_SIGNAL = 14
URSI_MIN_SESSIONS = 60
SWING_SIDE = 5            # sessions each side of a swing low/high
DIV_MIN_GAP = 5           # sessions between the two swings
DIV_MAX_GAP = 60
TREND_SESSIONS = 200
STRETCH_SESSIONS = 50
STRETCH_LIMIT = 0.15
VOL_SHORT = 20
VOL_LONG = 250
VOL_MULTIPLE = 3.0
QUARANTINE_SESSIONS = 60

#: The registered types, in registration order: id -> (expected direction, features).
#: Insider types I1 and I2 are forward-only and deliberately absent (cards_prereg §3).
TYPES: dict[str, tuple[str, dict[str, frozenset[str]]]] = {
    "R1": ("rise", {
        "vq": frozenset({"cheap"}),
        "profit": frozenset({"up"}),
        "trend": frozenset({"above"}),
    }),
    "R2": ("rise", {
        "vq": frozenset({"cheap"}),
        "profit": frozenset({"turned_up"}),
    }),
    "R3": ("rise", {
        "vq": frozenset({"cheap"}),
        "trend": frozenset({"above"}),
        "stretch": frozenset({"low"}),
    }),
    "R4": ("rise", {
        "volume": frozenset({"spike"}),
        "trend": frozenset({"above"}),
        "stretch": frozenset({"high"}),
    }),
    "R5": ("rise", {
        "profit": frozenset({"up"}),
        "trend": frozenset({"above"}),
        "vq": frozenset({"cheap", "middle"}),
    }),
    "F1": ("fall", {
        "vq": frozenset({"expensive"}),
        "profit": frozenset({"down"}),
        "trend": frozenset({"below"}),
    }),
    "F2": ("fall", {
        "profit": frozenset({"turned_down"}),
        "trend": frozenset({"below"}),
    }),
    "F3": ("fall", {
        "vq": frozenset({"expensive"}),
        "stretch": frozenset({"high"}),
    }),
    "F4": ("fall", {
        "vq": frozenset({"cheap"}),
        "profit": frozenset({"down"}),
        "trend": frozenset({"below"}),
    }),
    "F5": ("fall", {
        "volume": frozenset({"spike"}),
        "stretch": frozenset({"high"}),
        "vq": frozenset({"expensive", "none"}),
    }),
    "D1": ("rise", {
        "divergence": frozenset({"bull"}),
    }),
    "D2": ("fall", {
        "divergence": frozenset({"bear"}),
    }),
    "U1": ("rise", {
        "ursi": frozenset({"up_cross"}),
        "trend": frozenset({"above"}),
    }),
}

PRICE_SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "trend": pl.Utf8,
    "stretch": pl.Utf8,
    "volume": pl.Utf8,
    "divergence": pl.Utf8,
    "ursi": pl.Utf8,
})

PROFIT_SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "profit": pl.Utf8,
})

POOL_SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "pool": pl.Boolean,
})

VQ_SCHEMA = pl.Schema({
    "month_end": pl.Date,
    "isin": pl.Utf8,
    "vq": pl.Utf8,
})

# Annotated as Any because the list column is the only entry that is not a simple DataTypeClass.
_SITUATION_DTYPES: dict[str, Any] = {
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "close": pl.Float64,
    "vq": pl.Utf8,
    "profit": pl.Utf8,
    "trend": pl.Utf8,
    "stretch": pl.Utf8,
    "volume": pl.Utf8,
    "divergence": pl.Utf8,
    "ursi": pl.Utf8,
    "types": pl.List(pl.Utf8),
}
SITUATION_SCHEMA = pl.Schema(_SITUATION_DTYPES)


# ---------------------------------------------------------------- small helpers


def _day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _closes(values: Sequence[object]) -> list[float]:
    """Closes as floats; a missing close becomes NaN so no window silently uses a fake price."""
    return [math.nan if (number := _number(value)) is None else number for value in values]


def _turnovers(values: Sequence[object]) -> list[float]:
    """Turnover as floats; a missing value is a session with no trade, which counts as zero."""
    return [0.0 if (number := _number(value)) is None else number for value in values]


def _finite_mean(values: Sequence[float]) -> float | None:
    if not values or any(not math.isfinite(value) for value in values):
        return None
    return sum(values) / len(values)


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 50.0 if avg_gain == 0 else 100.0
    return 100.0 * avg_gain / (avg_gain + avg_loss)


# ---------------------------------------------------------------- indicators


def wilder_rsi(closes: Sequence[float], length: int = RSI_LENGTH) -> list[float | None]:
    """Wilder's RSI: first value at ``length``, seeded by the simple means of the first moves."""
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= length:
        return out
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains[:length]) / length
    avg_loss = sum(losses[:length]) / length
    for i in range(length, len(closes)):
        if i > length:
            avg_gain = (avg_gain * (length - 1) + gains[i - 1]) / length
            avg_loss = (avg_loss * (length - 1) + losses[i - 1]) / length
        out[i] = _rsi_value(avg_gain, avg_loss)
    return out


def ultimate_rsi(
    closes: Sequence[float],
    length: int = URSI_LENGTH,
    signal: int = URSI_SIGNAL,
) -> tuple[list[float | None], list[float | None]]:
    """Ultimate RSI and its EMA signal (addendum 1 §1), both None before session 60."""
    count = len(closes)
    ursi: list[float | None] = [None] * count
    signal_line: list[float | None] = [None] * count
    if count < length:
        return ursi, signal_line

    # Delta: the range of the last window when the window's high rose or its low fell,
    # otherwise the session's own move. That is the published description, made exact.
    deltas: list[float] = [0.0] * count
    for i in range(1, count):
        if i >= length:
            window = closes[i - length + 1:i + 1]
            previous = closes[i - length:i]
            upper, lower = max(window), min(window)
            previous_upper, previous_lower = max(previous), min(previous)
            if upper > previous_upper:
                deltas[i] = upper - lower
            elif lower < previous_lower:
                deltas[i] = -(upper - lower)
            else:
                deltas[i] = closes[i] - closes[i - 1]
        else:
            # No full window yet (and none at all on session 0): only today's move is known.
            deltas[i] = closes[i] - closes[i - 1]

    absolute = [abs(value) for value in deltas]
    avg_delta = sum(deltas[:length]) / length
    avg_absolute = sum(absolute[:length]) / length
    values: list[float | None] = [None] * count
    for i in range(length - 1, count):
        if i > length - 1:
            avg_delta = (avg_delta * (length - 1) + deltas[i]) / length
            avg_absolute = (avg_absolute * (length - 1) + absolute[i]) / length
        values[i] = 50.0 if avg_absolute == 0 else 50.0 + 50.0 * avg_delta / avg_absolute

    alpha = 2.0 / (signal + 1)
    smoothed: list[float | None] = [None] * count
    for i in range(length - 1, count):
        current = values[i]
        prior = smoothed[i - 1] if i > length - 1 else None
        smoothed[i] = current if prior is None or current is None \
            else alpha * current + (1.0 - alpha) * prior

    start = URSI_MIN_SESSIONS - 1
    for i in range(count):
        if i >= start:
            ursi[i] = values[i]
            signal_line[i] = smoothed[i]
    return ursi, signal_line


def swings(closes: Sequence[float], side: int = SWING_SIDE) -> tuple[list[int], list[int]]:
    """Swing lows and highs: the window's extreme, earliest on ties, with ``side`` on both sides."""
    lows: list[int] = []
    highs: list[int] = []
    for p in range(side, len(closes) - side):
        window = closes[p - side:p + side + 1]
        lowest, highest = min(window), max(window)
        if closes[p] == lowest and window.index(lowest) == side:
            lows.append(p)
        if closes[p] == highest and window.index(highest) == side:
            highs.append(p)
    return lows, highs


def _divergences(
    closes: Sequence[float],
    rsi: Sequence[float | None],
    points: Sequence[int],
    *,
    bull: bool,
) -> dict[int, str]:
    """Divergence levels keyed by the session each swing becomes known (``p + SWING_SIDE``)."""
    found: dict[int, str] = {}
    for k in range(1, len(points)):
        first, second = points[k - 1], points[k]
        if not DIV_MIN_GAP <= second - first <= DIV_MAX_GAP:
            continue
        before, after = rsi[first], rsi[second]
        if before is None or after is None:
            continue
        if bull and closes[second] < closes[first] and after > before:
            found[second + SWING_SIDE] = "bull"
        if not bull and closes[second] > closes[first] and after < before:
            found[second + SWING_SIDE] = "bear"
    return found


def divergence(closes: Sequence[float], rsi: Sequence[float | None]) -> list[str | None]:
    """RSI divergence, one-session levels, each placed ``SWING_SIDE`` after its swing."""
    if len(closes) != len(rsi):
        raise ValueError("closes and rsi must have the same length")
    out: list[str | None] = [None] * len(closes)
    lows, highs = swings(closes)
    bulls = _divergences(closes, rsi, lows, bull=True)
    bears = _divergences(closes, rsi, highs, bull=False)
    for index in set(bulls) | set(bears):
        if index in bulls and index in bears:
            continue                       # both readings on one session: no level
        out[index] = bulls.get(index) or bears.get(index)
    return out


# ---------------------------------------------------------------- features


def price_features(daily: pl.DataFrame) -> pl.DataFrame:
    """Trend, stretch, volume, divergence and the Ultimate RSI cross for every session."""
    if daily.is_empty():
        return pl.DataFrame(schema=PRICE_SCHEMA)
    rows: list[dict[str, Any]] = []
    # The rolling windows run in polars (vectorised): the same definitions as before,
    # without sorting a 250-session list in Python for every stock-session (device rule).
    close = pl.col("close").cast(pl.Float64)
    bad = close.is_null() | close.is_nan() | close.is_infinite()
    clean = pl.when(bad).then(0.0).otherwise(close)
    turnover = pl.col("turnover").cast(pl.Float64).fill_null(0.0)
    turnover = pl.when(turnover.is_nan() | turnover.is_infinite()).then(0.0).otherwise(turnover)
    ordered = daily.sort(["isin", "trade_date"]).with_columns(
        clean.rolling_mean(TREND_SESSIONS, min_samples=TREND_SESSIONS).over("isin").alias("_ma_trend"),
        bad.cast(pl.Int32).rolling_sum(TREND_SESSIONS, min_samples=TREND_SESSIONS).over("isin").alias("_bad_trend"),
        clean.rolling_mean(STRETCH_SESSIONS, min_samples=STRETCH_SESSIONS).over("isin").alias("_ma_stretch"),
        bad.cast(pl.Int32).rolling_sum(STRETCH_SESSIONS, min_samples=STRETCH_SESSIONS).over("isin").alias("_bad_stretch"),
        turnover.rolling_median(VOL_SHORT, min_samples=VOL_SHORT).over("isin").alias("_med_short"),
        turnover.rolling_median(VOL_LONG, min_samples=VOL_LONG).over("isin").alias("_med_long"),
    )
    for key, group in ordered.partition_by("isin", as_dict=True).items():
        isin = str(key[0])
        days = group["trade_date"].to_list()
        closes = _closes(group["close"].to_list())
        rsi = wilder_rsi(closes)
        levels = divergence(closes, rsi)
        ursi, signal_line = ultimate_rsi(closes)
        ma_trend, bad_trend = group["_ma_trend"].to_list(), group["_bad_trend"].to_list()
        ma_stretch, bad_stretch = group["_ma_stretch"].to_list(), group["_bad_stretch"].to_list()
        med_short, med_long = group["_med_short"].to_list(), group["_med_long"].to_list()

        for i, day in enumerate(days):
            trend: str | None = None
            if bad_trend[i] == 0 and ma_trend[i] is not None:
                trend = "above" if closes[i] >= ma_trend[i] else "below"

            stretch: str | None = None
            if bad_stretch[i] == 0 and ma_stretch[i] is not None and ma_stretch[i] > 0:
                distance = closes[i] / ma_stretch[i] - 1.0
                if distance > STRETCH_LIMIT:
                    stretch = "high"
                elif distance < -STRETCH_LIMIT:
                    stretch = "low"
                else:
                    stretch = "normal"

            volume: str | None = None
            if med_long[i] is not None and med_short[i] is not None:
                volume = "spike" if med_short[i] >= VOL_MULTIPLE * med_long[i] else "normal"

            cross: str | None = None
            current_ursi, prior_ursi = ursi[i], ursi[i - 1] if i >= 1 else None
            current_signal = signal_line[i]
            if current_ursi is not None and prior_ursi is not None \
                    and current_signal is not None:
                if current_ursi > 50.0 and prior_ursi <= 50.0 and current_ursi > current_signal:
                    cross = "up_cross"

            rows.append({
                "isin": isin, "trade_date": day, "trend": trend, "stretch": stretch,
                "volume": volume, "divergence": levels[i], "ursi": cross,
            })
    return pl.DataFrame(rows, schema=PRICE_SCHEMA).sort(["isin", "trade_date"])


def month_ends(days: Sequence[date]) -> list[date]:
    """The last session of each **finished** month among ``days`` (cards_prereg §1).

    A month's last session held is its month-end only once the month is over: a session of
    a later month is held, or no Sunday-Thursday remains in the month after it. Without
    this, a run in the middle of a month would take its latest session for a month-end
    and rank VQ on a day the history never would (found by the C5 replay, 2026-11-17).
    """
    last: dict[tuple[int, int], date] = {}
    for day in days:
        key = (day.year, day.month)
        if key not in last or day > last[key]:
            last[key] = day
    newest = max(last) if last else None
    ends: list[date] = []
    for key, day in sorted(last.items()):
        if key != newest:
            ends.append(day)
            continue
        probe = day + timedelta(days=1)
        remaining = False
        while probe.month == day.month:
            if probe.weekday() in (6, 0, 1, 2, 3):          # EGX trades Sunday to Thursday
                remaining = True
                break
            probe += timedelta(days=1)
        if not remaining:
            ends.append(day)
    return ends


def vq_levels(
    fund: pl.DataFrame,
    daily: pl.DataFrame,
    sectors: Mapping[str, str],
    quarantined: Mapping[str, frozenset[date]],
) -> pl.DataFrame:
    """The B2-VQ composite thirds at each month-end present in ``daily`` (cards_prereg §1)."""
    if daily.is_empty():
        return pl.DataFrame(schema=VQ_SCHEMA)
    sessions = [d for d in (_day(v) for v in daily["trade_date"].unique().to_list()) if d is not None]
    rows: list[dict[str, Any]] = []
    for month_end in month_ends(sessions):
        ranked = score(eligible_snapshot(fund, daily, sectors, quarantined, month_end))
        count = ranked.height
        for k, isin in enumerate(ranked["isin"].to_list()):
            if k < count / 3:
                level = "cheap"
            elif k >= 2 * count / 3:
                level = "expensive"
            else:
                level = "middle"
            rows.append({"month_end": month_end, "isin": str(isin), "vq": level})
    return pl.DataFrame(rows, schema=VQ_SCHEMA).sort(["month_end", "isin"])


def profit_levels(fund: pl.DataFrame, days: pl.DataFrame) -> pl.DataFrame:
    """The profit level in force on each session from the latest known annual net income."""
    histories: dict[str, list[tuple[date, date, float]]] = {}
    for row in fund.iter_rows(named=True):
        isin = row.get("isin")
        end = _day(row.get("fiscal_year_end"))
        announced = _day(row.get("known_at"))
        income = _number(row.get("net_income"))
        if not isin or end is None or announced is None or income is None:
            continue
        known = known_date(announced, str(row.get("known_at_source") or ""), end)
        histories.setdefault(str(isin), []).append((end, known, income))
    for history in histories.values():
        history.sort()

    rows: list[dict[str, Any]] = []
    for row in days.iter_rows(named=True):
        isin = str(row.get("isin"))
        day = _day(row.get("trade_date"))
        level: str | None = None
        if day is not None:
            usable = [entry for entry in histories.get(isin, []) if entry[1] <= day]
            if usable:
                current = max(usable, key=lambda entry: (entry[0], entry[1]))
                before_year = current[0].year - 1
                earlier = [entry for entry in usable if entry[0].year == before_year]
                if earlier:
                    previous = max(earlier, key=lambda entry: (entry[0], entry[1]))
                    level = _profit_level(previous[2], current[2])
        rows.append({"isin": isin, "trade_date": day, "profit": level})
    return pl.DataFrame(rows, schema=PROFIT_SCHEMA)


def _profit_level(previous: float, current: float) -> str | None:
    """cards_prereg §1: the four levels, null when neither year's sign fits."""
    if current > previous > 0:
        return "up"
    if 0 < current < previous:
        return "down"
    if previous <= 0 < current:
        return "turned_up"
    if previous > 0 >= current:
        return "turned_down"
    return None


def in_pool(
    daily: pl.DataFrame,
    sectors: Mapping[str, str],
    quarantined: Mapping[str, frozenset[date]],
) -> pl.DataFrame:
    """The liquidity pool of cards_prereg §2, session by session, excluding financials."""
    if daily.is_empty():
        return pl.DataFrame(schema=POOL_SCHEMA)
    rows: list[dict[str, Any]] = []
    ordered = daily.sort(["isin", "trade_date"])
    for key, group in ordered.partition_by("isin", as_dict=True).items():
        isin = str(key[0])
        sector = sectors.get(isin)
        allowed = sector is not None and sector not in FINANCIAL_SECTORS
        days = [_day(value) for value in group["trade_date"].to_list()]
        turnovers = _turnovers(group["turnover"].to_list())
        bad = quarantined.get(isin, frozenset())
        for i, day in enumerate(days):
            if day is None:
                continue
            pool = False
            if allowed and i + 1 >= LIQUIDITY_SESSIONS:
                window = turnovers[i - LIQUIDITY_SESSIONS + 1:i + 1]
                sessions = days[i - LIQUIDITY_SESSIONS + 1:i + 1]
                traded = sum(1 for value in window if value > 0) / len(window)
                pool = (median(window) >= MIN_VALUE_TRADED
                        and traded >= MIN_TRADED_SHARE
                        and not any(session in bad for session in sessions))
            rows.append({"isin": isin, "trade_date": day, "pool": pool})
    return pl.DataFrame(rows, schema=POOL_SCHEMA).sort(["isin", "trade_date"])


# ---------------------------------------------------------------- the situations


def _matching_types(row: Mapping[str, Any]) -> list[str]:
    """The type ids whose every registered feature holds on this session, in TYPES order."""
    matched: list[str] = []
    for type_id, (_, features) in TYPES.items():
        holds = True
        for feature, allowed in features.items():
            value = row.get(feature)
            if value is None:
                if "none" not in allowed:      # a null level matches only the registered "none"
                    holds = False
                    break
            elif str(value) not in allowed:
                holds = False
                break
        if holds:
            matched.append(type_id)
    return matched


def situations(
    fund: pl.DataFrame,
    daily: pl.DataFrame,
    sectors: Mapping[str, str],
    quarantined: Mapping[str, frozenset[date]],
) -> pl.DataFrame:
    """Every pool stock and session with its registered feature levels and matching types."""
    if daily.is_empty():
        return pl.DataFrame(schema=SITUATION_SCHEMA)

    prices = price_features(daily)
    days = daily.select("isin", "trade_date").unique()
    profits = profit_levels(fund, days)
    pools = in_pool(daily, sectors, quarantined)
    levels = vq_levels(fund, daily, sectors, quarantined)

    # Month-ends come from the sessions, not from the levels: a month with no eligible stock
    # must give no level rather than let the previous month's thirds run on.
    ends = month_ends([d for d in (_day(v) for v in daily["trade_date"].unique().to_list())
                       if d is not None])
    lookup: dict[tuple[str, date], str] = {}
    for row in levels.iter_rows(named=True):
        month_end = _day(row.get("month_end"))
        if month_end is not None:
            lookup[(str(row.get("isin")), month_end)] = str(row.get("vq"))

    closes = daily.select("isin", "trade_date", "close")
    frame = (pools.filter(pl.col("pool"))
             .select("isin", "trade_date")
             .join(closes, on=["isin", "trade_date"], how="left")
             .join(prices, on=["isin", "trade_date"], how="left")
             .join(profits, on=["isin", "trade_date"], how="left")
             .sort(["isin", "trade_date"]))

    rows: list[dict[str, Any]] = []
    for row in frame.iter_rows(named=True):
        isin = str(row["isin"])
        day = _day(row["trade_date"])
        vq: str | None = None
        if day is not None:
            position = bisect_right(ends, day) - 1
            if position >= 0:
                vq = lookup.get((isin, ends[position]))
        record = {
            "isin": isin,
            "trade_date": day,
            "close": row["close"],
            "vq": vq,
            "profit": row["profit"],
            "trend": row["trend"],
            "stretch": row["stretch"],
            "volume": row["volume"],
            "divergence": row["divergence"],
            "ursi": row["ursi"],
        }
        record["types"] = _matching_types(record)
        rows.append(record)
    return pl.DataFrame(rows, schema=SITUATION_SCHEMA)
