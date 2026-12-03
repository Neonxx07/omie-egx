# Task 017 — C3: count the cases (episodes, outcomes after costs, chances, pass rule)

The spec is pre-registered — read it; **do not edit it**: `docs/research/atlas/cards_prereg.md`
§4–§6 (and its addendum 1), and roadmap `docs/ROADMAP_2027.md` §11a rules 3, 5, 6, 9, 10,
12, 13, 14. This task turns the C2 table (`trader.situations.situations`, task 016) into
counted chances. Pure functions tested on made-up data, plus a runner the planner runs
**once**. You never read `egx_data/` and never run the runner.

## 1. `packages/trader/src/trader/case_count.py` (new)

```python
WINDOWS = (20, 60)               # sessions: 4 and 12 weeks
QUIET_SESSIONS = 20              # sessions outside the situation before a new episode
MOVE = 0.10
TICKET_EGP = 1_000.0
COST_SESSIONS = 20
MIN_EPISODES, MIN_MONTHS, MIN_STOCKS = 30, 12, 10
QUALIFY_EDGE = 0.10              # build: chance − usual ≥ 10 points
CHECK_DRIFT = 0.10               # check chance within 10 points of build
CHECK_EDGE = 0.05                # check: ≥ 5 points above usual
SHRINK = 0.5
CAP = 0.80
REPS = 10_000
SEED = 20261114
PERIODS = {"build": (date(2019, 1, 1), date(2022, 12, 31)),
           "check": (date(2023, 1, 1), date(2024, 12, 31)),
           "final": (date(2025, 1, 1), date(9999, 12, 31))}

@dataclass(frozen=True)
class Case:
    type_id: str; isin: str; signal: date; entry: date; entry_close: float
    cost: float; hit: bool; end_return: float; peak: float

def round_trip_cost(highs: Sequence[float], lows: Sequence[float]) -> float
def episodes(frame: pl.DataFrame, daily: pl.DataFrame, type_id: str) -> list[tuple[str, date]]
def outcome(closes: Sequence[float], entry_index: int, window: int, expects: str,
            cost: float) -> tuple[bool, float, float] | None
def cases(frame, daily, type_id: str, window: int) -> list[Case]
def usual_rates(frame, daily, months: Sequence[str], window: int, expects: str) -> dict[str, float]
def summarize(type_cases: Sequence[Case], usual: Mapping[str, float]) -> dict[str, Any]
def count_table(frame, daily, *, include_final: bool = False) -> pl.DataFrame
def verdicts(table: pl.DataFrame) -> pl.DataFrame
```

`frame` = the C2 output (`isin, trade_date, close, …, types`; pool rows only). `daily` =
`mubasher_daily` (`isin, trade_date, high, low, close`). A stock's sessions are its dates in
`daily`, sorted. "Month" = `"YYYY-MM"`. Type ids and `expects` come from
`trader.situations.TYPES`.

Exact behaviour:

* `round_trip_cost`: `2 × (order_cost(TICKET_EGP, BROKER_2026_LAW153) / TICKET_EGP + h)`,
  h = `corwin_schultz(highs, lows)` from `trader.value_quality` (None → 0). The caller passes
  the `COST_SESSIONS` sessions ending at the signal session.
* `episodes` (rule 5): per stock, a session is "in" when `type_id` is in that row's `types`
  (a session of `daily` missing from `frame` is "out"). An episode starts on an "in"
  session whose previous `QUIET_SESSIONS` sessions of that stock exist and are all "out".
  Also, a new episode may not start before the previous episode's entry index + 60 (the
  longer window, so one stock's windows never overlap). Returns (isin, signal date), sorted.
* `outcome`: entry = closes[entry_index]; the window is closes[entry_index+1 …
  entry_index+window]; None if the stock has fewer sessions than that (an unfinished case is
  not counted). rise: hit = any close ≥ entry × (1 + MOVE) × (1 + cost); peak = max
  close / entry − 1. fall: hit = any close ≤ entry × (1 − MOVE) / (1 + cost); peak = min
  close / entry − 1. end_return = last window close / entry − 1. Returns (hit, end_return, peak).
* `cases`: for each episode, entry = the **next** session after the signal (rule 7); cost
  from the 20 sessions ending at the signal; `outcome` with the type's `expects`.
* `usual_rates` (rule 9): for each month, the first session of that month among `daily`'s
  dates; every isin present in `frame` on that session is a case with entry at its next
  session and cost as above; value = hit rate (months with no finished case omitted).
* `summarize`: months = the cases' entry months. Chance = mean of the monthly hit rates;
  usual = mean of `usual[m]` over the same months (months missing from `usual` are dropped
  from both). Edge = chance − usual. Bootstrap: `numpy.random.default_rng(SEED)`, REPS
  resamples of the month list with replacement, each giving mean(monthly hit) − mean(usual)
  over the drawn months; lo90/hi90 = 5th/95th percentiles of that edge. Also median,
  25th and 75th percentile of end_return over all cases, and median peak of the hit cases
  (null if none). `enough` = episodes ≥ 30 and months ≥ 12 and stocks ≥ 10. Returns a dict
  with keys `episodes, months, stocks, hits, chance, usual, edge, lo90, hi90, median_end,
  q25_end, q75_end, median_peak_hits, enough`.
* `count_table`: for every type in TYPES, every window, every period (final only when
  `include_final`): cases whose **entry** falls in the period → `summarize`. One row per
  type × window × period with `type, expects, window, period` + the summary keys.
* `verdicts` (rules 10, 12, 14): one row per type. Window = the one with the larger build
  edge (ties → 20; a window without `enough` in build cannot be chosen; neither → window
  null, status "not enough evidence"). `qualifies` = build enough and build edge ≥ 0.10.
  `passes` = qualifies and check enough and |check chance − build chance| ≤ 0.10 and check
  edge ≥ 0.05 and check lo90 > 0. `shown` = min(CAP, usual + SHRINK × (chance − usual))
  from the check row of the chosen window (from the final row when present). Status:
  "passes", "fails check", "does not qualify", or "not enough evidence". Columns `type,
  expects, window, status, qualifies, passes, build_chance, build_usual, check_chance,
  check_usual, check_lo90, shown`.

## 2. `tools/omie_cards_count.py` (new; the planner runs it once)

Reads as `tools/omie_b2vq.py` (import its `_sectors` and `_quarantine`; fundamentals and
mubasher_daily parquet under `--root`, default `egx_data`). Runs `situations(...)`, then
`count_table` and `verdicts`. `--final` adds the final period (default off; it is run once,
later). Writes `research/cards_count_<date>.parquet` (the table) and
`research/cards_verdict_<date>.md` (the verdict rows as a markdown table, plus one line:
"Ledger rows: 26 (batch cards_v1)"). Prints the verdict table. No network.

## 3. Tests — `packages/trader/tests/test_case_count.py` (made-up data only)

1. `round_trip_cost` > 2 × the Law-153 fee share; identical highs and lows → just fees.
2. `episodes`: a stock "in" for 10 sessions counts once; back "in" after 19 quiet sessions
   → no new episode, after 20 → a new one unless within 60 sessions of the last entry.
3. `outcome`: a rise of exactly 10% does not hit when cost > 0; 12% does; the fall mirror;
   too few sessions → None; entry is the session after the signal (test via `cases`).
4. `usual_rates`: two stocks on a month's first session, one hits → 0.5.
5. `summarize`: hand-checked chance as the mean of monthly rates (not the pooled rate);
   enough False below each minimum; the same seed gives the same lo90.
6. `verdicts`: a made-up table where the 60-session window has the larger build edge → it is
   chosen; a type that qualifies but drifts 15 points in check → "fails check"; shown =
   usual + half the edge, capped at 0.80.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_case_count.py -q
.venv/bin/python -m mypy
```
Touch only `case_count.py`, `test_case_count.py` and `tools/omie_cards_count.py`. Never run the tool.
