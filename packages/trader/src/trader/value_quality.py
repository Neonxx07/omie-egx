"""The B2-VQ rule as pure functions: value and quality ranks, the monthly portfolio, its costs.

Why this exists: the rule is pre-registered in
``docs/research/atlas/batch2_addendum2_value_quality_2026-11-14.md``. A backtest has to
hand the rule the data as it stood on each date, so this module reads nothing: the caller
passes the fundamentals, the daily prices, the sectors and the quarantine. Everything here
is arithmetic on made-up data in the tests, and the planner runs it once on real data.

No look-ahead: a snapshot at ``t`` uses only rows and sessions dated on or before ``t``,
and a portfolio decided at ``t`` is bought at the first close after it.
"""

from __future__ import annotations

import calendar
import math
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

import polars as pl

from trader.costs import BROKER_2026_LAW153, order_cost

__all__ = [
    "MCAP_SESSIONS",
    "clean_market_cap",
    "with_dividends",
    "BAND",
    "FINANCIAL_SECTORS",
    "FALLBACK_KNOWN_DAYS",
    "MIN_ELIGIBLE",
    "MIN_TRADED_SHARE",
    "MIN_VALUE_TRADED",
    "PORTFOLIO_SIZE",
    "SECTOR_CAP",
    "STALE_MONTHS",
    "backtest",
    "corwin_schultz",
    "eligible_snapshot",
    "group_check",
    "known_date",
    "score",
    "select",
]

FINANCIAL_SECTORS = frozenset({"Banks", "Non-bank financial services"})
FALLBACK_KNOWN_DAYS = 120      # fallback rows: fiscal year end + 120 days (addendum 2 §1)
STALE_MONTHS = 18
MIN_VALUE_TRADED = 1_000_000.0  # EGP, 60-session median
MIN_TRADED_SHARE = 0.80
PORTFOLIO_SIZE = 10
BAND = 20
SECTOR_CAP = 3
MIN_ELIGIBLE = 15

#: Sessions inspected for liquidity and for the quarantine (§1: "the 60 sessions before T").
LIQUIDITY_SESSIONS = 60
#: Sessions averaged for the impact term and the Corwin–Schultz estimate (§1 costs).
COST_SESSIONS = 20
#: Impact coefficient from addendum 2 §1 (0.1 × √(order / value traded)).
IMPACT_COEFFICIENT = 0.1
#: Share of the eligible universe B2-VQ-mom excludes by 12-1 month return (§4).
MOMENTUM_DROP = 0.2

SNAPSHOT_SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "sector": pl.Utf8,
    "M": pl.Float64,
    "net_income": pl.Float64,
    "cfo": pl.Float64,
    "total_assets": pl.Float64,
    "total_equity": pl.Float64,
})

SCORE_SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "sector": pl.Utf8,
    "M": pl.Float64,
    "net_income": pl.Float64,
    "cfo": pl.Float64,
    "total_assets": pl.Float64,
    "total_equity": pl.Float64,
    "ep": pl.Float64,
    "cfop": pl.Float64,
    "roa": pl.Float64,
    "cfo_to_assets": pl.Float64,
    "equity_to_assets": pl.Float64,
    "rank_ep": pl.Float64,
    "rank_cfop": pl.Float64,
    "rank_roa": pl.Float64,
    "rank_cfo_to_assets": pl.Float64,
    "rank_equity_to_assets": pl.Float64,
    "value": pl.Float64,
    "quality": pl.Float64,
    "composite": pl.Float64,
})

SCORE_FINANCIALS_SCHEMA = pl.Schema({
    "isin": pl.Utf8,
    "sector": pl.Utf8,
    "M": pl.Float64,
    "net_income": pl.Float64,
    "cfo": pl.Float64,
    "total_assets": pl.Float64,
    "total_equity": pl.Float64,
    "ep": pl.Float64,
    "roe": pl.Float64,
    "rank_ep": pl.Float64,
    "rank_roe": pl.Float64,
    "value": pl.Float64,
    "quality": pl.Float64,
    "composite": pl.Float64,
})

BACKTEST_SCHEMA = pl.Schema({
    "month": pl.Utf8,
    "variant": pl.Utf8,
    "n_eligible": pl.Int64,
    "held": pl.Utf8,
    "gross": pl.Float64,
    "costs": pl.Float64,
    "net": pl.Float64,
    "ew_universe": pl.Float64,
    "tbill": pl.Float64,
    "g1": pl.Float64,
    "g2": pl.Float64,
    "g3": pl.Float64,
    "g4": pl.Float64,
    "g5": pl.Float64,
    "spearman": pl.Float64,
})

VARIANTS = ("B2-VQ", "B2-VQ-mom", "B2-VQ-noband", "B2-VQ-fin")

REQUIRED_FUND_COLUMNS = (
    "isin", "fiscal_year_end", "known_at", "known_at_source", "net_income", "cfo",
    "total_assets", "total_equity",
)
REQUIRED_DAILY_COLUMNS = ("isin", "trade_date", "high", "low", "close", "turnover", "market_cap")


# ---------------------------------------------------------------- small helpers


def _as_date(value: object) -> date | None:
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


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _subtract_months(day: date, months: int) -> date:
    """The same day ``months`` earlier, clamped to the end of a shorter month."""
    total = day.year * 12 + (day.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _next_month_start(day: date) -> date:
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def _require_columns(frame: pl.DataFrame, required: Sequence[str], what: str) -> None:
    missing = [name for name in required if name not in frame.columns]
    if missing:
        raise ValueError(f"the {what} is missing the required columns: {', '.join(missing)}")


def _rank(values: Sequence[float]) -> list[float]:
    """Percentile ranks in (0, 1]: average ties, rank / count."""
    n = len(values)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        average = (i + j + 2) / 2.0          # mean of the 1-based ranks i+1 .. j+1
        for k in range(i, j + 1):
            ranks[order[k]] = average / n
        i = j + 1
    return ranks


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return 0.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


# ---------------------------------------------------------------- the rule


MCAP_SESSIONS = 10


def clean_market_cap(daily: pl.DataFrame, sessions: int = MCAP_SESSIONS) -> pl.DataFrame:
    """Replace Mubasher's market value with close × the trailing median of its implied shares.

    Addendum 3 (2026-11-16): Mubasher's market value has one-day glitches (1.4% of
    month-ends are more than 5% off their 10-session median), and one bad day at T would
    mis-rank a stock. The median over the ``sessions`` sessions up to and including each
    day uses no later data. Rows without a positive market value or close give no shares;
    a day with none in its window gets a null market value.
    """
    shares = (pl.when((pl.col("market_cap") > 0) & (pl.col("close") > 0))
              .then(pl.col("market_cap") / pl.col("close")).otherwise(None))
    return (daily.sort(["isin", "trade_date"])
            .with_columns(shares.alias("_shares"))
            .with_columns(pl.col("_shares")
                          .rolling_median(window_size=sessions, min_samples=1)
                          .over("isin").alias("_median"))
            .with_columns((pl.col("close") * pl.col("_median")).alias("market_cap"))
            .drop("_shares", "_median"))


def with_dividends(daily: pl.DataFrame, total_return: pl.DataFrame, kept: float = 0.9) -> pl.DataFrame:
    """Scale close, high and low by each stock's reinvested-dividend factor (D5, addendum 4).

    ``total_return``: D5's isin, trade_date, close, dividend. The factor compounds
    (close + kept × dividend) / close over the ex-sessions; ``kept`` = 0.9 is what is left after
    the 10% dividend tax. ``market_cap`` (the ranking) is untouched, so call this after
    ``clean_market_cap``. A day before a stock's first total-return row keeps factor 1.
    """
    factor = (total_return.sort("isin", "trade_date")
              .select("isin", "trade_date",
                      ((pl.col("close") + kept * pl.col("dividend")) / pl.col("close"))
                      .cum_prod().over("isin").alias("_f")))
    return (daily.join(factor, on=["isin", "trade_date"], how="left").sort("isin", "trade_date")
            .with_columns(pl.col("_f").forward_fill().over("isin").fill_null(1.0))
            .with_columns([pl.col(c) * pl.col("_f") for c in ("close", "high", "low")])
            .drop("_f"))


def known_date(row_known_at: date, source: str, fiscal_year_end: date) -> date:
    """The day the year was knowable: an announcement's date, or year end + 120 days."""
    if source == "fallback_100d":
        return fiscal_year_end + timedelta(days=FALLBACK_KNOWN_DAYS)
    return row_known_at


def corwin_schultz(highs: Sequence[float], lows: Sequence[float]) -> float | None:
    """The half-spread from consecutive two-day high-low ranges (Corwin & Schultz, 2012)."""
    if len(highs) != len(lows):
        raise ValueError("highs and lows must have the same length")
    if len(highs) < 2:
        return None
    denominator = 3.0 - 2.0 * math.sqrt(2.0)
    spreads: list[float] = []
    for i in range(1, len(highs)):
        h0, l0, h1, l1 = highs[i - 1], lows[i - 1], highs[i], lows[i]
        if min(h0, l0, h1, l1) <= 0 or h0 < l0 or h1 < l1:
            continue
        beta = math.log(h0 / l0) ** 2 + math.log(h1 / l1) ** 2
        gamma = math.log(max(h0, h1) / min(l0, l1)) ** 2
        alpha = (math.sqrt(2.0 * beta) - math.sqrt(beta)) / denominator \
            - math.sqrt(gamma / denominator)
        # 2(e^a - 1) / (1 + e^a) = 2 tanh(a/2), which cannot overflow.
        spreads.append(max(0.0, 2.0 * math.tanh(alpha / 2.0)))
    if not spreads:
        return None
    return sum(spreads) / len(spreads) / 2.0


def eligible_snapshot(
    fund: pl.DataFrame,
    daily: pl.DataFrame,
    sectors: Mapping[str, str],
    quarantined: Mapping[str, frozenset[date]],
    t: date,
    *,
    financials: bool = False,
) -> pl.DataFrame:
    """The stocks eligible at month-end ``t``, with the figures the scores need.

    A company's latest year known by ``t`` is used; an older year is not a fallback,
    because the market is then looking at a statement the rule would not have seen.
    """
    _require_columns(fund, REQUIRED_FUND_COLUMNS, "fundamentals frame")
    _require_columns(daily, REQUIRED_DAILY_COLUMNS, "daily frame")
    if fund.is_empty() or daily.is_empty():
        return pl.DataFrame(schema=SNAPSHOT_SCHEMA)

    cutoff = _subtract_months(t, STALE_MONTHS)
    latest: dict[str, tuple[date, date, dict[str, Any]]] = {}
    for row in fund.iter_rows(named=True):
        isin = row.get("isin")
        end = _as_date(row.get("fiscal_year_end"))
        known_at = _as_date(row.get("known_at"))
        if not isin or end is None or known_at is None or end < cutoff:
            continue
        known = known_date(known_at, str(row.get("known_at_source") or ""), end)
        if known > t:
            continue
        current = latest.get(str(isin))
        if current is None or (end, known) > (current[0], current[1]):
            latest[str(isin)] = (end, known, row)

    eligible: dict[str, dict[str, Any]] = {}
    for isin, (_, _, row) in latest.items():
        sector = sectors.get(isin, "")
        is_financial = sector in FINANCIAL_SECTORS
        if financials != is_financial:
            continue
        net_income = _as_float(row.get("net_income"))
        cfo = _as_float(row.get("cfo"))
        total_assets = _as_float(row.get("total_assets"))
        total_equity = _as_float(row.get("total_equity"))
        if net_income is None or net_income <= 0:
            continue
        if total_equity is None or total_equity <= 0:
            continue
        if total_assets is None or total_assets <= 0:
            continue
        if cfo is None:
            continue
        eligible[isin] = {
            "sector": sector,
            "net_income": net_income,
            "cfo": cfo,
            "total_assets": total_assets,
            "total_equity": total_equity,
        }

    if not eligible:
        return pl.DataFrame(schema=SNAPSHOT_SCHEMA)

    prices = daily.filter(pl.col("trade_date") <= t).sort(["isin", "trade_date"])
    rows: list[dict[str, Any]] = []
    for key, group in prices.partition_by("isin", as_dict=True).items():
        isin = str(key[0])
        if isin not in eligible or group.height < LIQUIDITY_SESSIONS:
            continue
        window = group.tail(LIQUIDITY_SESSIONS)
        turnovers = [float(value) if value is not None else 0.0
                     for value in window["turnover"].to_list()]
        if median(turnovers) < MIN_VALUE_TRADED:
            continue
        if sum(1 for value in turnovers if value > 0) / len(turnovers) < MIN_TRADED_SHARE:
            continue
        sessions = window["trade_date"].to_list()
        bad = quarantined.get(isin, frozenset())
        if any(session in bad for session in sessions):
            continue
        last = group.row(-1, named=True)
        market_cap = _as_float(last.get("market_cap"))
        if market_cap is None or market_cap <= 0:
            continue
        rows.append({"isin": isin, "M": market_cap, **eligible[isin]})

    if not rows:
        return pl.DataFrame(schema=SNAPSHOT_SCHEMA)
    return pl.DataFrame(rows, schema=SNAPSHOT_SCHEMA).sort("isin")


def score(snapshot: pl.DataFrame, *, financials: bool = False) -> pl.DataFrame:
    """Value and quality percentile ranks within the eligible universe (addendum 2 §1)."""
    schema = SCORE_FINANCIALS_SCHEMA if financials else SCORE_SCHEMA
    if snapshot.is_empty():
        return pl.DataFrame(schema=schema)

    isins = [str(value) for value in snapshot["isin"].to_list()]
    sectors = [str(value) for value in snapshot["sector"].to_list()]
    market = [float(value) for value in snapshot["M"].to_list()]
    net_income = [float(value) for value in snapshot["net_income"].to_list()]
    cfo = [float(value) for value in snapshot["cfo"].to_list()]
    total_assets = [float(value) for value in snapshot["total_assets"].to_list()]
    total_equity = [float(value) for value in snapshot["total_equity"].to_list()]

    ep = [ni / m for ni, m in zip(net_income, market)]
    rank_ep = _rank(ep)

    records: list[dict[str, Any]] = []
    if financials:
        roe = [ni / equity for ni, equity in zip(net_income, total_equity)]
        rank_roe = _rank(roe)
        for i, isin in enumerate(isins):
            value = rank_ep[i]
            quality = rank_roe[i]
            records.append({
                "isin": isin, "sector": sectors[i], "M": market[i],
                "net_income": net_income[i], "cfo": cfo[i],
                "total_assets": total_assets[i], "total_equity": total_equity[i],
                "ep": ep[i], "roe": roe[i], "rank_ep": rank_ep[i], "rank_roe": rank_roe[i],
                "value": value, "quality": quality, "composite": (value + quality) / 2.0,
            })
        return pl.DataFrame(records, schema=schema).sort(
            ["composite", "isin"], descending=[True, False])

    cfop = [c / m for c, m in zip(cfo, market)]
    roa = [ni / assets for ni, assets in zip(net_income, total_assets)]
    cfo_to_assets = [c / assets for c, assets in zip(cfo, total_assets)]
    equity_to_assets = [equity / assets for equity, assets in zip(total_equity, total_assets)]
    rank_cfop = _rank(cfop)
    rank_roa = _rank(roa)
    rank_cfo_to_assets = _rank(cfo_to_assets)
    rank_equity_to_assets = _rank(equity_to_assets)
    for i, isin in enumerate(isins):
        value = (rank_ep[i] + rank_cfop[i]) / 2.0
        quality = (rank_roa[i] + rank_cfo_to_assets[i] + rank_equity_to_assets[i]) / 3.0
        records.append({
            "isin": isin, "sector": sectors[i], "M": market[i],
            "net_income": net_income[i], "cfo": cfo[i],
            "total_assets": total_assets[i], "total_equity": total_equity[i],
            "ep": ep[i], "cfop": cfop[i], "roa": roa[i],
            "cfo_to_assets": cfo_to_assets[i], "equity_to_assets": equity_to_assets[i],
            "rank_ep": rank_ep[i], "rank_cfop": rank_cfop[i], "rank_roa": rank_roa[i],
            "rank_cfo_to_assets": rank_cfo_to_assets[i],
            "rank_equity_to_assets": rank_equity_to_assets[i],
            "value": value, "quality": quality, "composite": (value + quality) / 2.0,
        })
    return pl.DataFrame(records, schema=schema).sort(
        ["composite", "isin"], descending=[True, False])


def select(
    ranked: pl.DataFrame,
    held: Sequence[str],
    sectors: Mapping[str, str],
    *,
    size: int = PORTFOLIO_SIZE,
    band: int | None = BAND,
    cap: int = SECTOR_CAP,
) -> list[str]:
    """The portfolio for the next month: kept winners inside the band, then the best fillers."""
    order = [str(value) for value in ranked["isin"].to_list()]
    position = {isin: i for i, isin in enumerate(order)}

    kept: list[str] = []
    for isin in dict.fromkeys(held):
        index = position.get(isin)
        if index is not None and band is not None and index < band:
            kept.append(isin)

    chosen = set(kept)
    counts: dict[str, int] = {}
    for isin in kept:
        sector = sectors.get(isin, "")
        counts[sector] = counts.get(sector, 0) + 1

    for isin in order:
        if len(chosen) >= size:
            break
        if isin in chosen:
            continue
        sector = sectors.get(isin, "")
        if counts.get(sector, 0) >= cap:
            continue
        chosen.add(isin)
        counts[sector] = counts.get(sector, 0) + 1

    return sorted(chosen, key=lambda isin: position[isin])


def group_check(scores: pl.DataFrame, next_returns: Mapping[str, float]) -> dict[str, float]:
    """Five composite groups against next-month returns, with the monthly rank correlation."""
    rows = [row for row in scores.iter_rows(named=True)
            if str(row["isin"]) in next_returns]
    rows.sort(key=lambda row: (-float(row["composite"]), str(row["isin"])))
    n = len(rows)
    output = {"g1": math.nan, "g2": math.nan, "g3": math.nan, "g4": math.nan,
              "g5": math.nan, "spearman": 0.0, "n": float(n)}
    if n == 0:
        return output

    sizes = [n // 5 + (1 if i < n % 5 else 0) for i in range(5)]
    # Group 5 is the best (largest) chunk; group 1 the worst.
    chunks: list[list[dict[str, Any]]] = []
    start = 0
    for chunk_size in sizes:
        chunks.append(rows[start:start + chunk_size])
        start += chunk_size
    for group in range(1, 6):
        chunk = chunks[5 - group]         # group 5 holds the best-ranked chunk
        if chunk:
            output[f"g{group}"] = sum(float(next_returns[str(row["isin"])])
                                      for row in chunk) / len(chunk)

    composites = [float(row["composite"]) for row in rows]
    returns = [float(next_returns[str(row["isin"])]) for row in rows]
    output["spearman"] = _pearson(_rank(composites), _rank(returns))
    return output


# ---------------------------------------------------------------- the backtest


@dataclass(frozen=True)
class _Bars:
    dates: tuple[date, ...]
    close: tuple[float | None, ...]
    high: tuple[float | None, ...]
    low: tuple[float | None, ...]
    turnover: tuple[float | None, ...]

    def index_at(self, day: date) -> int | None:
        i = bisect_left(self.dates, day)
        return i if i < len(self.dates) and self.dates[i] == day else None

    def index_at_or_before(self, day: date) -> int | None:
        i = bisect_right(self.dates, day) - 1
        return i if i >= 0 else None


def _build_bars(daily: pl.DataFrame) -> dict[str, _Bars]:
    ordered = daily.sort(["isin", "trade_date"])
    bars: dict[str, _Bars] = {}
    for key, group in ordered.partition_by("isin", as_dict=True).items():
        bars[str(key[0])] = _Bars(
            dates=tuple(group["trade_date"].to_list()),
            close=tuple(_as_float(value) for value in group["close"].to_list()),
            high=tuple(_as_float(value) for value in group["high"].to_list()),
            low=tuple(_as_float(value) for value in group["low"].to_list()),
            turnover=tuple(_as_float(value) for value in group["turnover"].to_list()),
        )
    return bars


def _sessions(daily: pl.DataFrame) -> list[date]:
    return sorted(day for day in daily["trade_date"].unique().to_list() if isinstance(day, date))


def _last_session_in_month(sessions: Sequence[date], month_start: date) -> date | None:
    limit = _next_month_start(month_start)
    i = bisect_left(sessions, limit) - 1
    if i < 0:
        return None
    last = sessions[i]
    return last if last >= month_start else None


def _session_after(sessions: Sequence[date], day: date) -> date | None:
    i = bisect_right(sessions, day)
    return sessions[i] if i < len(sessions) else None


def _months(first: date, last: date) -> list[date]:
    out: list[date] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        out.append(date(year, month, 1))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


ENTRY_WINDOW_SESSIONS = 5


def _forward_return(bars: Mapping[str, _Bars], isin: str, entry: date, exit_day: date,
                    sessions: Sequence[date] = ()) -> float | None:
    """Entry: the stock's first own close on or after ``entry``, within 5 market sessions.

    Exit: its last close on or before ``exit_day`` -- a stock that stops trading is valued at
    its last price, never dropped. Whether a stock is held depends only on the entry window,
    so no future price can decide what the portfolio owns (task 013b).
    """
    history = bars.get(isin)
    if history is None:
        return None
    limit = entry
    if sessions:
        k = bisect_left(sessions, entry)
        limit = sessions[min(k + ENTRY_WINDOW_SESSIONS, len(sessions) - 1)]
    i = bisect_left(history.dates, entry)
    while i < len(history.dates) and history.dates[i] <= limit and history.close[i] is None:
        i += 1
    if i >= len(history.dates) or history.dates[i] > limit:
        return None
    j = history.index_at_or_before(exit_day)
    if j is None or j < i:
        return None
    first, last = history.close[i], history.close[j]
    while last is None and j > i:
        j -= 1
        last = history.close[j]
    if first is None or last is None or first <= 0:
        return None
    return last / first - 1.0


def _quarantined_between(quarantined: Mapping[str, frozenset[date]], isin: str, after: date,
                         through: date) -> bool:
    return any(after < day <= through for day in quarantined.get(isin, frozenset()))


def _trade_cost(bars: Mapping[str, _Bars], isin: str, t: date, value: float) -> float:
    """One order's EGP cost: the broker schedule, the half-spread and the impact (§1)."""
    half_spread = 0.0
    mean_turnover = 0.0
    history = bars.get(isin)
    if history is not None:
        end = bisect_right(history.dates, t)
        start = max(0, end - COST_SESSIONS)
        highs: list[float] = []
        lows: list[float] = []
        turnovers: list[float] = []
        for i in range(start, end):
            high, low = history.high[i], history.low[i]
            if high is not None and low is not None and high > 0 and low > 0:
                highs.append(high)
                lows.append(low)
            turnover = history.turnover[i]
            if turnover is not None:
                turnovers.append(turnover)
        if len(highs) >= 2:
            estimate = corwin_schultz(highs, lows)
            half_spread = estimate if estimate is not None else 0.0
        if turnovers:
            mean_turnover = sum(turnovers) / len(turnovers)
    impact = (IMPACT_COEFFICIENT * math.sqrt(value / mean_turnover) * value
              if mean_turnover > 0 else 0.0)
    return order_cost(value, BROKER_2026_LAW153) + half_spread * value + impact


def _momentum(bars: Mapping[str, _Bars], isin: str, t: date) -> float | None:
    """12-1 month return: close a month back over close twelve months back."""
    history = bars.get(isin)
    if history is None:
        return None
    recent_index = history.index_at_or_before(_subtract_months(t, 1))
    past_index = history.index_at_or_before(_subtract_months(t, 12))
    if recent_index is None or past_index is None:
        return None
    recent, past = history.close[recent_index], history.close[past_index]
    if recent is None or past is None or past <= 0:
        return None
    return recent / past - 1.0


def _drop_weak_momentum(
    snapshot: pl.DataFrame, bars: Mapping[str, _Bars], t: date
) -> pl.DataFrame:
    """B2-VQ-mom: remove the bottom fifth by 12-1 month return (no return, no exclusion)."""
    values: list[tuple[str, float]] = []
    for isin in (str(value) for value in snapshot["isin"].to_list()):
        momentum = _momentum(bars, isin, t)
        if momentum is not None:
            values.append((isin, momentum))
    drop_count = int(len(values) * MOMENTUM_DROP)
    if drop_count <= 0:
        return snapshot
    values.sort(key=lambda pair: pair[1])
    drop = [isin for isin, _ in values[:drop_count]]
    return snapshot.filter(~pl.col("isin").is_in(drop))


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else math.nan


def backtest(
    fund: pl.DataFrame,
    daily: pl.DataFrame,
    sectors: Mapping[str, str],
    quarantined: Mapping[str, frozenset[date]],
    tbill_monthly: Mapping[str, float],
    *,
    start: date,
    end: date,
    variant: str = "B2-VQ",
    portfolio_value: float = 1_000_000.0,
    veto: Mapping[str, frozenset[str]] | None = None,
) -> pl.DataFrame:
    """The monthly B2-VQ portfolios with their costs and group check, from ``start`` to ``end``.

    A month needs the entry close after its last session and the exit close after the
    next month's last session; a month the data cannot span is not reported.
    ``veto`` (C7, c7_f5_veto_prereg.md): month -> stocks that may not be newly bought that month.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}; expected one of {', '.join(VARIANTS)}")
    financials = variant == "B2-VQ-fin"
    band = None if variant == "B2-VQ-noband" else BAND
    size = 5 if financials else PORTFOLIO_SIZE

    sessions = _sessions(daily)
    bars = _build_bars(daily)
    value_per_stock = portfolio_value / size
    held: list[str] = []
    records: list[dict[str, Any]] = []

    for month_start in _months(start, end):
        t = _last_session_in_month(sessions, month_start)
        if t is None:
            continue
        entry = _session_after(sessions, t)
        if entry is None:
            continue
        next_start = _next_month_start(month_start)
        next_t = _last_session_in_month(sessions, next_start)
        exit_day = _session_after(sessions, next_t) if next_t is not None else None
        if exit_day is None:
            continue

        month = _month_key(month_start)
        tbill = float(tbill_monthly.get(month, 0.0))
        universe = eligible_snapshot(fund, daily, sectors, quarantined, t, financials=financials)
        if variant == "B2-VQ-mom":
            universe = _drop_weak_momentum(universe, bars, t)
        n_eligible = universe.height

        # Registered rule (addendum 2 §1): a quarantined session in the holding month
        # makes the stock ineligible that month.
        universe = universe.filter(~pl.col("isin").map_elements(
            lambda isin: _quarantined_between(quarantined, str(isin), t, exit_day),
            return_dtype=pl.Boolean))
        n_eligible = universe.height
        stocks = score(universe, financials=financials)
        returns: dict[str, float] = {}
        for isin in (str(value) for value in stocks["isin"].to_list()):
            result = _forward_return(bars, isin, entry, exit_day, sessions)
            if result is not None:
                returns[isin] = result

        if n_eligible < MIN_ELIGIBLE:
            gross = tbill
            new_held: list[str] = []
        else:
            blocked = (veto or {}).get(month, frozenset()) - set(held)   # never forces a sale
            ranked = stocks.filter(~pl.col("isin").is_in(list(blocked))) if blocked else stocks
            selected = select(ranked, held, sectors, size=size, band=band, cap=SECTOR_CAP)
            new_held = [isin for isin in selected if isin in returns]
            priced = [returns[isin] for isin in new_held]
            invested = sum(priced) / size
            cash = (size - len(priced)) / size
            gross = invested + cash * tbill

        sold = [isin for isin in held if isin not in new_held]
        bought = [isin for isin in new_held if isin not in held]
        total_cost = sum(_trade_cost(bars, isin, t, value_per_stock)
                         for isin in sold + bought)
        costs = total_cost / portfolio_value
        check = group_check(stocks, returns)
        universe_returns = list(returns.values())
        records.append({
            "month": month, "variant": variant, "n_eligible": n_eligible,
            "held": ",".join(new_held),
            "gross": gross, "costs": costs, "net": gross - costs,
            "ew_universe": _mean(universe_returns), "tbill": tbill,
            "g1": check["g1"], "g2": check["g2"], "g3": check["g3"],
            "g4": check["g4"], "g5": check["g5"], "spearman": check["spearman"],
        })
        held = new_held

    return pl.DataFrame(records, schema=BACKTEST_SCHEMA)
