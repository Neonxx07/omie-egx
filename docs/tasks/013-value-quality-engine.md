# Task 013 — B2-VQ engine: value + quality scores, group check, banded portfolio, costs

The rule is pre-registered in
`docs/research/atlas/batch2_addendum2_value_quality_2026-11-14.md` — read it; it is the
spec. **Do not edit it.** This task builds the engine as pure functions tested on made-up
data, plus a runner that will be run **once**, later, by the planner. You never read
`egx_data/` and never run the runner.

## 1. `packages/trader/src/trader/value_quality.py` (new)

```python
FINANCIAL_SECTORS = frozenset({"Banks", "Non-bank financial services"})
FALLBACK_KNOWN_DAYS = 120      # fallback rows: fiscal year end + 120 days (addendum 2 §1)
STALE_MONTHS = 18
MIN_VALUE_TRADED = 1_000_000.0 # EGP, 60-session median
MIN_TRADED_SHARE = 0.80
PORTFOLIO_SIZE = 10
BAND = 20
SECTOR_CAP = 3
MIN_ELIGIBLE = 15

def known_date(row_known_at: date, source: str, fiscal_year_end: date) -> date
def corwin_schultz(highs: Sequence[float], lows: Sequence[float]) -> float | None
def eligible_snapshot(fund: pl.DataFrame, daily: pl.DataFrame, sectors: Mapping[str, str],
                      quarantined: Mapping[str, frozenset[date]], t: date, *,
                      financials: bool = False) -> pl.DataFrame
def score(snapshot: pl.DataFrame, *, financials: bool = False) -> pl.DataFrame
def select(ranked: pl.DataFrame, held: Sequence[str], sectors: Mapping[str, str], *,
           size: int = PORTFOLIO_SIZE, band: int | None = BAND, cap: int = SECTOR_CAP) -> list[str]
def group_check(scores: pl.DataFrame, next_returns: Mapping[str, float]) -> dict[str, float]
def backtest(fund, daily, sectors, quarantined, tbill_monthly: Mapping[str, float], *,
             start: date, end: date, variant: str = "B2-VQ",
             portfolio_value: float = 1_000_000.0) -> pl.DataFrame
```

Inputs: `fund` = `fundamentals_annual` (task 012 columns). `daily` = `mubasher_daily`
(`isin, trade_date, high, low, close, turnover, market_cap`). `sectors` isin → sector.
`quarantined` isin → sessions. `tbill_monthly` "YYYY-MM" → that month's T-bill return.

Exact behaviour (addendum 2 §1–§4):
* `known_date`: `"fallback_100d"` → fiscal_year_end + 120 days; otherwise row_known_at.
* `eligible_snapshot` at month-end T: per isin the latest fund row with known_date ≤ T,
  not older than 18 months (fiscal_year_end ≥ T − 18 months); net income > 0, total
  equity > 0, total assets > 0, cfo not null; sector rule (`financials=False` excludes
  FINANCIAL_SECTORS, `True` keeps only them); M = market_cap of the last session ≤ T,
  > 0; over the last 60 sessions ≤ T: median turnover ≥ MIN_VALUE_TRADED and share of
  sessions with turnover > 0 ≥ MIN_TRADED_SHARE (sessions = the dates present for that
  isin; fewer than 60 → ineligible); no quarantined session in those 60.
  Output columns: isin, sector, M, net_income, cfo, total_assets, total_equity.
* `score`: percentile ranks in [0,1] (average ties; rank / count) of E/P, CFO/P →
  value = mean; ROA, CFO/TA, equity/TA → quality = mean; composite = mean(value,
  quality). `financials=True`: value = rank(E/P), quality = rank(ROE = net_income /
  total_equity). Sorted by composite descending, then isin.
* `select`: keep each held isin whose position in `ranked` is < band (band None → keep
  none); fill to `size` from the top of `ranked`, skipping a stock whose sector already
  has `cap` names in the portfolio (cap counts the kept ones too).
* `corwin_schultz`: the Corwin–Schultz (2012) two-day estimator averaged over the pairs
  given, negative two-day estimates set to 0; return the **half**-spread; None if fewer
  than 2 days.
* `group_check`: 5 groups by composite (as equal as possible, best = group 5); return
  `{"g1".."g5": mean next return, "spearman": rank correlation, "n": count}` for isins
  present in `next_returns`.
* `backtest`, month by month from `start` to `end`:
  - T = last session of the month in `daily`; entry/exit at the **first session after T**
    (next close); a stock with no close then is skipped that month.
  - Variants: `"B2-VQ"`, `"B2-VQ-mom"` (also drop the bottom 20% by 12-1 month return:
    close at T−1 month ÷ close at T−12 months, from `daily`), `"B2-VQ-noband"`
    (band None), `"B2-VQ-fin"` (financials=True, size 5).
  - Fewer than MIN_ELIGIBLE eligible → that month earns the T-bill return; holdings sold.
  - Costs on each trade: `trader.costs.order_cost` on the EGP value traded, plus
    half-spread (corwin_schultz over the 20 sessions ≤ T) × value, plus impact
    0.1 × √(value / 20-session mean turnover) × value. Value per stock = portfolio_value
    / size at the start of each month.
  - Output one row per month: `month, variant, n_eligible, held (comma isins), gross,
    costs, net` (net = gross − costs as a fraction of portfolio value), `ew_universe`
    (equal-weighted next-month return of all eligible), `tbill`, and the group-check
    fields `g1..g5, spearman`.

## 2. `tools/omie_b2vq.py` (new; the planner runs it once)

Reads `egx_data/silver/fundamentals_annual/`, `silver/mubasher_daily/`,
`silver/securities/securities.parquet` (isin → sector_en),
`gold/corporate_action_quarantine/quarantine.parquet` (isin, session), and a T-bill
monthly series via an argument `--tbills PATH` (CSV `month,return`). Runs the four
variants from 2019-01 to the last full month; writes
`egx_data/research/b2vq_<date>.parquet`; prints per variant and per period
(2019–2021, 2022–2023, 2024→) mean net, mean net − ew_universe, mean spearman,
g5 − g1, and months in T-bills. No statistics beyond these (bootstrap/SPA come next task).
No network.

## 3. Tests — `packages/trader/tests/test_value_quality.py` (made-up data only)

1. `known_date` fallback +120.
2. `eligible_snapshot`: stale row, negative equity, low turnover, too few sessions, a
   quarantined session, financial sector → each excluded; a future known_at not used.
3. `score`: hand-checkable ranks for 3 stocks; financials variant.
4. `select`: band keeps a held stock ranked 15th, drops one ranked 25th; sector cap 3.
5. `corwin_schultz`: identical high = low → 0; fewer than 2 days → None.
6. `group_check`: perfectly sorted returns → spearman 1 and g5 > g1.
7. `backtest` on a tiny made-up market (20 stocks, 3 months): entry at next close,
   costs > 0 when trading, a month with < 15 eligible earns the T-bill, noband trades
   more than band.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_value_quality.py -q
.venv/bin/python -m mypy
```
Never run the tool.
