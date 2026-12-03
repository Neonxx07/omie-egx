# Task 005 — TradingView daily history (via tvDatafeed), quarantined until it passes the trial

**Owner decision 2026-11-14:** use TradingView's free EGX history through the
unofficial `tvDatafeed` package (the data behind EGXPy), as an exception to ADR 0046.
Safeguards (do not weaken): bars are stored apart (`external/tv_bars/`), never mixed
into OMIE's warehouse until the trial passes; one request at a time, ≥ 3 s apart;
stop after 3 consecutive failures (a refusal is a stop, never a retry loop).

**You never run anything that touches the network or `egx_data`.** `tvDatafeed` may
not even be installed: import it **only inside** `tv_loader()`. Tests use fakes.

## 1. `packages/egx/src/egxdata/adapters/tradingview.py`

```python
TV_SOURCE = "TradingView via tvDatafeed (unofficial, no login; owner decision 2026-11-14)"
PACE_SECONDS = 3.0
MAX_BARS = 5000
MAX_CONSECUTIVE_FAILURES = 3
TV_DIR = Path("external") / "tv_bars"
Bar = tuple[date, float, float, float, float, float]   # day, open, high, low, close, volume
BarLoader = Callable[[str], list[Bar]]

def tv_loader() -> BarLoader:
    """Lazy-imports tvDatafeed; returns ticker -> daily bars from exchange "EGX",
    interval daily, n_bars=MAX_BARS. None/empty frame -> []. Index is a datetime: use .date()."""

def collect_bars(root: Path, securities: Sequence[tuple[str, str]], *, load: BarLoader,
                 sleep: Callable[[float], None] = time.sleep, pace: float = PACE_SECONDS
                 ) -> dict[str, Any]:
```
`collect_bars`: for each `(isin, ticker)` in order: call `sleep(pace)` before every
call except the first; `bars = load(ticker)`.
- bars non-empty → write `root / TV_DIR / f"{isin}.parquet"` with columns
  `isin, trade_date (Date), open, high, low, close, volume (Float64), source (TV_SOURCE)`,
  sorted by date, duplicate dates dropped (keep last); write to `*.parquet.tmp` then
  `replace` (atomic). Reset the consecutive-failure count.
- bars empty → add isin to `empty`; no file; counts as a success for the failure count.
- exception → `failed[isin] = type(exc).__name__`; after `MAX_CONSECUTIVE_FAILURES`
  in a row, stop and set `stopped = True`.
Return `{"fetched": [...], "empty": [...], "failed": {...}, "stopped": bool}`.

## 2. `tools/tv_trial.py` — is TradingView's history good enough? (mirror `tools/eodhd_trial.py`)

Read `tools/eodhd_trial.py` and `packages/egx/src/egxdata/vendor_check.py` first and
reuse `compare`, `verdict`, the thresholds and the report format.

- **Reference = OMIE's adjusted closes**, not raw: TradingView adjusts for splits,
  as `gold/adjusted_prices` does. Function `adjusted_reference(root) -> list[tuple[str, str, dict[date, float]]]`
  = (ticker, isin, {trade_date: close}) for every isin with `actions_checked` true in
  `root/"gold"/"adjusted_prices"/"adjusted_prices.parquet"`, tickers from the
  securities table the same way `reference_stocks` in eodhd_trial finds them.
- `run_trial(root, *, load, limit, sleep=time.sleep) -> tuple[list[SeriesCheck], dict[str, Any]]`:
  take the first `limit` reference stocks (sorted by isin), `collect_bars` them, then
  `compare(name, tv_closes, reference)` per stock that was fetched; the dict is the
  `collect_bars` summary.
- CLI: `--plan` (print how many stocks and requests; no request), `--limit N`
  (default 20). Writes `root/"research"/f"tv_trial_{date}.md"` and `.json` like the
  EODHD trial, with a line stating the reference is OMIE's adjusted closes and that
  the source is unofficial. `main()` uses `tv_loader()`.

## 3. Tests (fakes only)

`packages/egx/tests/test_tradingview.py`:
1. Writes one parquet per fetched stock with the exact columns, sorted, deduplicated.
2. `sleep` called `n - 1` times with `pace` for `n` stocks.
3. Empty bars → listed in `empty`, no file.
4. Three exceptions in a row → `stopped` True and later stocks never loaded;
   two failures then a success → not stopped.
5. No `.tmp` file left behind.

`tests/test_tv_trial.py`: build a tmp root with a tiny `gold/adjusted_prices` parquet
and the securities file `adjusted_reference` reads (copy the column layout from the code,
made-up values); fake loader returning identical closes for one stock and 10% off for
another; assert `run_trial` gives one passing and one failing `SeriesCheck`, and that
`adjusted_reference` skips a stock with `actions_checked` false.

## Acceptance

```
.venv/bin/python -m pytest packages/egx/tests/test_tradingview.py tests/test_tv_trial.py -q
.venv/bin/python -m mypy
```
Never run `tools/tv_trial.py` itself.

## Out of scope

Wiring into the nightly run, `trader.data`, any warehouse table, installing packages.
