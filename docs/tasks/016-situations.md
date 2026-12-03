# Task 016 — C2: situation features and types per stock per session

The spec is pre-registered — read both; **do not edit them**:
`docs/research/atlas/cards_prereg.md` (§1 features, §2 pool, §3 types) and
`docs/research/atlas/cards_prereg_addendum1_rsi.md` (§1 RSI features, §2 types D1, D2, U1).
This task computes, for every stock and session, which feature levels hold and which
registered types match. It does **not** count episodes or outcomes (that is C3). Pure
functions, tested on made-up data. You never read `egx_data/` and there is no runner.

## 1. `packages/trader/src/trader/situations.py` (new)

Reuse from `trader.value_quality`: `known_date`, `eligible_snapshot`, `score`,
`FINANCIAL_SECTORS`, `MIN_VALUE_TRADED`, `MIN_TRADED_SHARE`, `LIQUIDITY_SESSIONS`.
Do not change `value_quality.py`.

```python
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

TYPES: dict[str, tuple[str, dict[str, frozenset[str]]]]   # id -> (expects, feature -> allowed levels)

def wilder_rsi(closes: Sequence[float], length: int = RSI_LENGTH) -> list[float | None]
def ultimate_rsi(closes: Sequence[float], length: int = URSI_LENGTH,
                 signal: int = URSI_SIGNAL) -> tuple[list[float | None], list[float | None]]
def swings(closes: Sequence[float], side: int = SWING_SIDE) -> tuple[list[int], list[int]]
def divergence(closes: Sequence[float], rsi: Sequence[float | None]) -> list[str | None]
def price_features(daily: pl.DataFrame) -> pl.DataFrame
def vq_levels(fund, daily, sectors, quarantined) -> pl.DataFrame
def profit_levels(fund: pl.DataFrame, days: pl.DataFrame) -> pl.DataFrame
def in_pool(daily, sectors, quarantined) -> pl.DataFrame
def situations(fund, daily, sectors, quarantined) -> pl.DataFrame
```

Inputs as task 013: `fund` = `fundamentals_annual`, `daily` = `mubasher_daily`
(`isin, trade_date, high, low, close, turnover, market_cap`), `sectors` isin → sector,
`quarantined` isin → frozenset of sessions. Each stock's sessions are the dates present for
that isin, sorted. **No look-ahead:** a value on session *d* uses only rows dated ≤ *d*.

Exact behaviour:

* `wilder_rsi`: standard Wilder RSI. First value at index `length` (seed = simple mean of the
  first `length` gains and losses), then `avg = (avg × (length−1) + x) / length`. Earlier
  indexes None. All losses zero → 100; all gains and losses zero → 50.
* `ultimate_rsi` (addendum 1 §1): at index i ≥ length−1, U = max(closes[i−length+1 … i]),
  L = min of the same; previous U, L from the window ending at i−1 (none at the first
  index: then Δ = close − previous close, and Δ = 0 at index 0). Δ = U − L if U > previous U;
  else −(U − L) if L < previous L; else close − previous close. RMA = Wilder average as in
  `wilder_rsi` (seed = simple mean of the first `length` Δ values). URSI = 50 + 50 ×
  RMA(Δ) / RMA(|Δ|) (50 when RMA(|Δ|) = 0). Signal = EMA(URSI, `signal`) with
  α = 2 / (signal + 1), seeded with the first URSI value. Values before index
  URSI_MIN_SESSIONS − 1 are None (both lists).
* `swings`: index p is a swing low if closes[p] is the minimum of closes[p−side … p+side]
  and it is the earliest index holding that minimum in the window; swing high the mirror.
  Needs `side` sessions on both sides. Returns (lows, highs), ascending.
* `divergence`: result per index; a swing at p is placed at index **p + SWING_SIDE** (the
  session it becomes known). "bull" when swing low p₂ has a previous swing low p₁ with
  DIV_MIN_GAP ≤ p₂ − p₁ ≤ DIV_MAX_GAP, close[p₂] < close[p₁], and rsi[p₂] > rsi[p₁] (both
  not None). "bear" the mirror with swing highs (close higher, RSI lower). "Previous" = the
  immediately preceding swing of the same kind. If both fall on one index: None.
* `price_features`: one row per (isin, trade_date) with columns `trend` ("above"/"below";
  close vs the mean of the last 200 closes including today; null before 200 sessions),
  `stretch` ("high" if close / mean of last 50 closes − 1 > 0.15, "low" if < −0.15, else
  "normal"; null before 50), `volume` ("spike" if the median turnover of the last 20
  sessions ≥ 3 × median of the last 250; else "normal"; null before 250), `divergence`
  ("bull"/"bear"/null), `ursi` ("up_cross" when URSI[i] > 50, URSI[i−1] ≤ 50 and URSI[i] >
  signal[i]; else null).
* `vq_levels`: for each month-end T (the last session of each calendar month present in
  `daily`), `score(eligible_snapshot(fund, daily, sectors, quarantined, T))`. With n rows
  sorted by composite descending, position k (0-based): "cheap" if k < n/3, "expensive" if
  k ≥ 2n/3, else "middle". Columns `month_end, isin, vq`. A month with no eligible stock adds
  no rows.
* `profit_levels`: `days` has columns `isin, trade_date`. For each row, take the latest
  `fund` row of that isin with `known_date(known_at, known_at_source, fiscal_year_end)` ≤
  trade_date (N₁), and the row of the same isin whose fiscal_year_end is in the calendar year
  before N₁'s (N₀; must also be known by trade_date). Levels exactly cards_prereg §1:
  up = N₁ > N₀ > 0; down = 0 < N₁ < N₀; turned_up = N₀ ≤ 0 < N₁; turned_down = N₀ > 0 ≥ N₁;
  otherwise null (also null when N₀ or N₁ is missing). Columns `isin, trade_date, profit`.
* `in_pool`: per (isin, trade_date): True when the sector is not in FINANCIAL_SECTORS (an
  isin with no sector is out), the last 60 sessions ≤ d exist (fewer → out) with median
  turnover ≥ MIN_VALUE_TRADED and share of sessions with turnover > 0 ≥ MIN_TRADED_SHARE,
  and none of those 60 sessions is quarantined. Columns `isin, trade_date, pool`.
* `situations`: joins `price_features`, `profit_levels`, `in_pool`, and `vq_levels` (each
  session takes the levels of the latest month_end ≤ trade_date; an isin missing from that
  month's rows has vq null). Keeps pool rows only. Adds `types`: a list of the type ids
  whose every feature has an allowed level, in TYPES order. Returns
  `isin, trade_date, close, vq, profit, trend, stretch, volume, divergence, ursi, types`.

`TYPES`, exactly the registered list (insider types I1, I2 are forward-only and **not**
included):

| id | expects | features → allowed levels |
|---|---|---|
| R1 | rise | vq {cheap}, profit {up}, trend {above} |
| R2 | rise | vq {cheap}, profit {turned_up} |
| R3 | rise | vq {cheap}, trend {above}, stretch {low} |
| R4 | rise | volume {spike}, trend {above}, stretch {high} |
| R5 | rise | profit {up}, trend {above}, vq {cheap, middle} |
| F1 | fall | vq {expensive}, profit {down}, trend {below} |
| F2 | fall | profit {turned_down}, trend {below} |
| F3 | fall | vq {expensive}, stretch {high} |
| F4 | fall | vq {cheap}, profit {down}, trend {below} |
| F5 | fall | volume {spike}, stretch {high}, vq {expensive, none} |
| D1 | rise | divergence {bull} |
| D2 | fall | divergence {bear} |
| U1 | rise | ursi {up_cross}, trend {above} |

"none" in F5 means vq is null (outside the B2-VQ universe); a null level matches nothing
else.

## 2. Tests — `packages/trader/tests/test_situations.py` (made-up data only)

1. `wilder_rsi`: rising series → 100; flat → 50; first `length` values None; a hand-checked
   value on a short series.
2. `ultimate_rsi`: a series making new highs every day → URSI 100 after warm-up; values
   before index 59 None; signal follows URSI.
3. `swings`: a V-shaped series has one swing low at the bottom; a low within 5 of either end
   is not a swing.
4. `divergence`: a made-up lower low with a higher RSI → "bull" exactly 5 sessions after the
   second low, and nowhere earlier; the mirror gives "bear"; gap of 61 sessions → none.
5. `price_features`: trend null before 200 sessions; stretch high / low / normal; volume
   spike when the last 20 sessions trade 4× the earlier level.
6. `profit_levels`: each of the four levels; a year not yet known on the day is not used
   (fallback row known at year end + 120 days).
7. `in_pool`: a financial-sector stock, low turnover, too few sessions, a quarantined session
   → out; a liquid industrial → in.
8. `situations`: a made-up stock built to satisfy R1 has "R1" in `types`; a stock out of the
   pool has no rows; F5 matches a stock with null vq.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_situations.py -q
.venv/bin/python -m mypy
```
Touch only `situations.py` and `test_situations.py`.
