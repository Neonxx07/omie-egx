# Task 003 — event-drift engine (pure functions) for pilot P1

Rules: `docs/research/atlas/old_data_review_2026-11-14.md` §P1. You build only the
engine; the planner runs it on real data. Everything is tested on made-up data.

## Create `packages/trader/src/trader/event_drift.py`

```python
@dataclass(frozen=True)
class Event:
    isin: str
    announced: date        # the announcement DAY (calendar date)
    score: float           # the surprise; higher = better news

@dataclass(frozen=True)
class EventReturn:
    isin: str
    announced: date
    entry: date            # first session strictly after `announced` for that stock
    exit: date             # `hold` sessions after entry (market sessions, see below)
    stock: float           # close[exit] / close[entry] - 1
    benchmark: float       # equal-weighted mean of the same ratio over every OTHER stock
                           # with a close on both entry and exit
    net_excess: float      # stock - benchmark - cost

def surprise(net_profit: float | None, comparative: float | None, *, clip: float = 5.0) -> float | None:
    """(net - comp) / |comp|, clipped to [-clip, clip]; None if either is None or comp == 0."""

def event_returns(closes: Mapping[str, Mapping[date, float]], events: Sequence[Event], *,
                  hold: int = 60, cost: float = 0.015, min_history: int = 250) -> list[EventReturn]:
```

`event_returns` rules:
- **Market sessions** = sorted union of all dates in `closes`.
- `entry` = first market session strictly after `event.announced` on which the stock
  has a close. `exit` = the market session `hold` positions after `entry` in the
  market-session list; if the stock has no close that day, use its last close on or
  before that session. Skip the event (no row) if: the stock is not in `closes`; it
  has fewer than `min_history` closes before `entry`; there is no entry; or the
  market-session list ends before `exit`.
- The benchmark uses the same entry and exit dates with the same "last close on or
  before" rule; a stock with no close on or before entry is left out of the benchmark.
  If no other stock qualifies, benchmark = 0.0.
- **No look-ahead:** nothing on or before `announced` may be the entry, ever.

```python
def quintile_portfolios(rows: Sequence[EventReturn], scores: Mapping[tuple[str, date], float]
                        ) -> dict[str, list[EventReturn]]:
```
- Group rows by calendar quarter of `announced`. Within each quarter with **at
  least 5** rows, sort by score (ties broken by isin), take the top `n // 5` as
  "top" and the bottom `n // 5` as "bottom". Return `{"top": [...], "bottom": [...]}`.

```python
def block_bootstrap_mean(values_by_month: Mapping[str, Sequence[float]], *,
                         resamples: int = 10_000, seed: int = 20261114,
                         level: float = 0.90) -> tuple[float, float, float]:
```
- Input: calendar month "YYYY-MM" → values. Resample **whole months** with
  replacement (`random.Random(seed)`), same number of months each draw; statistic =
  mean of all values in the drawn months. Return (point mean over all values, lower,
  upper) with percentile bounds. Empty input → `ValueError`.

Module docstring: why (pilot P1; pure, no file reads, no look-ahead). Full type hints,
`__all__` listing the public names.

## Create `packages/trader/tests/test_event_drift.py`

Made-up data only (3–6 stocks, simple dates; build market sessions with a helper).
1. `surprise`: normal case, clip both sides, comp 0 → None, None input → None.
2. Entry is strictly after the announcement day, even when the stock trades that day.
3. An announcement on a non-trading day enters at the next session.
4. Exit is `hold` market sessions after entry; a stock missing that day uses its prior close.
5. Benchmark excludes the event's own stock and equals the hand-computed mean.
6. `net_excess == stock - benchmark - cost` exactly.
7. Events skipped: unknown isin, short history (`min_history`), data ending before exit.
8. **Look-ahead guard:** changing any close strictly after `exit` or strictly before
   `entry` (other than history count) leaves the result unchanged; changing the close
   on `announced` leaves it unchanged.
9. `quintile_portfolios`: 10 rows in one quarter → 2 top, 2 bottom, correct ones;
   a quarter with 4 rows contributes nothing; quarters are separate.
10. `block_bootstrap_mean`: deterministic for a seed; bounds contain the mean; a
    single month repeated gives lower == upper == mean; empty → ValueError.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_event_drift.py -q
.venv/bin/python -m mypy
```

## Out of scope

Reading any file, `tools/`, any existing module.
