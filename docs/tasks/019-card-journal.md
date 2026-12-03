# Task 019 — C5: the forward card journal (watch-only, hash-chained)

Spec: `docs/research/atlas/cards_forward_v1_prereg.md` (read all of it; **do not edit**),
ADR 0054, roadmap §11a rules 5, 13, 22. Reuse `trader.journal` (`GENESIS`, `_digest`, the
chain format of `Journal._append` / `Journal.verify`), `trader.case_count.round_trip_cost`
and `trader.situations.TYPES`. Pure functions; the only file access is the journal path the
caller passes. Tests use made-up data and `tmp_path`. You never read `egx_data/`.

## 1. `packages/trader/src/trader/card_journal.py` (new)

```python
VERSION = "cards_forward_v1"
TRACKED = ("R3", "F5")
HORIZONS = (5, 20, 40, 60)          # market sessions after entry
QUIET_SESSIONS = 20
GAP_SESSIONS = 60
BAD_PRINT_MOVE = 0.10
BAD_PRINT_BACK = 0.03
NO_TRADE_SESSIONS = 60

def clean_closes(days: Sequence[date], closes: Sequence[float]) -> list[float]
def new_signals(frame: pl.DataFrame, stock_days: Mapping[str, Sequence[date]],
                tickers: Mapping[str, str], market_days: Sequence[date],
                open_lines: Sequence[dict]) -> list[dict[str, object]]
def entries(open_signals: Sequence[dict], prices: Mapping[str, tuple[list[date], list[float]]],
            costs: Mapping[str, float], market_days: Sequence[date]) -> list[dict[str, object]]
def marks(open_entries: Sequence[dict], prices: Mapping[str, tuple[list[date], list[float]]],
          market_days: Sequence[date], pool_at: Mapping[date, Sequence[str]],
          tbill_yield: Callable[[date], float | None],
          index: tuple[list[date], list[float]] | None) -> list[dict[str, object]]

class CardJournal:
    def __init__(self, path: Path, *, clock: Callable[[], datetime] = ...) -> None
    def lines(self) -> list[dict[str, object]]
    def verify(self) -> list[str]                      # same messages as trader.journal
    def append(self, events: Sequence[dict[str, object]]) -> int   # returns lines written
    def open_signals(self) -> list[dict]               # signals without an entry
    def open_entries(self) -> list[dict]               # entries missing at least one horizon mark
    def status(self) -> dict[str, dict[str, int]]      # type -> {"open": n, "matured": m, "late": k}
    def status_line(self) -> str
```

Exact behaviour:

* `clean_closes` (prereg §4): close *i* is a bad print when |c_i / c_{i−1} − 1| ≥ 0.10 and
  |c_{i+1} / c_{i−1} − 1| ≤ 0.03; it is replaced by c_{i−1}. The last close (no next one) is
  never replaced. Returns a new list.
* `new_signals`: `frame` has the columns of `trader.situations.SITUATION_SCHEMA`
  (`isin`, `trade_date`, `close`, the feature columns, `types`; only pool rows are in it).
  `stock_days[isin]` is the stock's own sessions from the daily table, `tickers[isin]` its
  ticker. For each tracked type and ISIN, a signal on session *t* when the type is in
  `types` at *t*, *t* is at least the 21st of `stock_days`, the type was not in `types` on
  any of the 20 previous `stock_days` (a session missing from the frame counts as outside,
  exactly as `case_count._marked`), and the stock has no
  signal of the same type in `open_lines` (all journal lines) whose session is within 60
  `market_days` before *t*. Only sessions after the latest signal session already in
  `open_lines` for that type are considered (never re-signal history).
  `on_time` = (t == market_days[-1]). Each event: `{"event": "signal", "version",
  "type", "expects", "isin", "ticker", "session", "close", "features", "on_time"}`;
  `features` holds the feature columns of that row as strings. Sorted by (session, type,
  isin).
* `entries`: for each open signal, the first `market_days` session after its session. If the
  stock traded that day, the entry close is that close; if not, no entry yet (try again
  tomorrow) unless 60 market sessions have passed, then an entry with `"status":
  "no_trade"` and close null. `cost` from `costs[isin]` (the caller computes it with
  `round_trip_cost` over the 20 sessions ending at the signal). Event: `{"event": "entry",
  "signal_seq", "isin", "session", "close", "cost", "status": "ok" | "no_trade"}`.
* `marks`: for each open entry and each horizon h not yet marked, when
  `market_days` holds the session h after entry **and** session h + 1: prices are
  `clean_closes` of the stock; the horizon close is the last close on or before market
  session h (`stale_sessions` = market sessions in (entry, h] without a stock row).
  `gross = close_h / entry − 1`; `net = (1 + gross) / (1 + cost) − 1`; `low`/`high` = min/max
  clean close in (entry, h]; `rise_hit` / `fall_hit` exactly as prereg §2. Benchmarks
  (prereg §3): `tbill` = yield × calendar days / 365 (null if yield is None); `egx30` =
  index close ratio over the same two sessions (null if `index` is None or either day is
  missing); `pool_ew` = mean gross of the stocks in `pool_at[signal session]` (ISINs in the frame that day) with closes on
  both days; `usual_rise` / `usual_fall` = their share of rise/fall hits with each stock's
  own cost taken as the entry's cost. Event: `{"event": "mark", "entry_seq", "isin",
  "horizon", "session", "close", "gross", "net", "low", "high", "rise_hit", "fall_hit",
  "stale_sessions", "tbill", "egx30", "pool_ew", "usual_rise", "usual_fall"}`.
* `CardJournal.append`: adds `written_at` (clock, UTC, seconds), `seq`, `prev` and `hash`
  exactly as `Journal._append`; file mode 0600. Refuses (raises `ValueError`) to append a
  `signal` whose session is after the clock's date, or any event while `verify()` reports a
  problem.
* `status_line` → `"Forward journal: R3 {open} open, {matured} matured; F5 {open} open,
  {matured} matured. Nothing to act on."` (matured = 60-session mark written; open = signal
  or entry without it; late signals counted in neither).

## 2. Tests — `packages/trader/tests/test_card_journal.py`

1. `clean_closes`: a 10% spike that reverses within 3% is replaced; a 10% move that holds is
   kept; the last close is never replaced.
2. `new_signals`: a type held 25 sessions gives one signal at its first session; a return
   after 10 quiet rows gives none; after 20 quiet rows but within 60 market sessions of the
   last signal gives none; already-journalled history is not re-signalled; `on_time` false
   for a session before the last market day.
3. `entries`: next-session close; a suspended stock waits, then `no_trade` after 60 sessions.
4. `marks`: a hand-made path with close 100, cost 0.01: the 5-session mark waits for session
   6; a reversing spike to 120 does not make a `rise_hit`; a held rise to 112 does; `net`,
   `stale_sessions`, `tbill` (20% for 73 days → 0.04), `pool_ew` and `usual_rise` exact.
5. `CardJournal`: chain verifies; editing a line or deleting one is reported; a future
   signal is refused; appending to a broken journal is refused; `status_line` exact.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_card_journal.py -q
.venv/bin/python -m mypy
```
Touch only `card_journal.py` and `test_card_journal.py`.
