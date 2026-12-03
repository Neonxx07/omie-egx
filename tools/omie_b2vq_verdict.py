"""The registered verdict for a B2-VQ run (Batch 2 addendum 2, addendum 1 §2, 2026-10-30 file).

    .venv/bin/python tools/omie_b2vq_verdict.py egx_data/research/b2vq_<date>.parquet

Reads the monthly table ``tools/omie_b2vq.py`` wrote and the T-bill file, and applies the
rules exactly as registered; it computes nothing new about the strategy and runs no
backtest. Writes ``egx_data/research/b2vq_verdict_<date>.md`` and prints it. No network.

Multiple testing: the ledger records how many tests were run, not their p-values, so the
"BH over the ledger" q-value cannot be computed exactly. It is bounded from above by
Bonferroni over the ledger total (q ≤ p × M), which is stricter than BH; BH within the four
variants is also shown. The verdict uses the strict bound.
"""

from __future__ import annotations

import csv
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
from scipy import stats

PERIODS = {"direction": ("2019-01", "2021-12"), "validation": ("2022-01", "2023-12"),
           "holdout": ("2024-01", "9999-12")}
LATER = ("validation", "holdout")
VARIANTS = ("B2-VQ", "B2-VQ-mom", "B2-VQ-noband", "B2-VQ-fin")
PRIMARY = "B2-VQ"
NW_LAGS = 3
BLOCK = 3.0
REPS = 10_000
SEED = 20261108
Q_MAX = 0.10
SPA_MAX = 0.10
LEDGER = Path("docs/research/atlas/trial_ledger.csv")
TBILLS = Path("egx_data/reference/tbill_monthly.csv")


def ledger_total(path: Path = LEDGER) -> int:
    """Tests already in the ledger (the 'tests' column), before this batch's four."""
    with path.open(encoding="utf-8") as f:
        return sum(int(row["tests"]) for row in csv.DictReader(f) if row.get("tests"))


def newey_west_t(x: np.ndarray, lags: int = NW_LAGS) -> float:
    """t of the mean with Newey–West (Bartlett) standard errors."""
    n = len(x)
    if n < 3:
        return float("nan")
    e = x - x.mean()
    var = float(e @ e) / n
    for k in range(1, min(lags, n - 1) + 1):
        var += 2 * (1 - k / (lags + 1)) * float(e[k:] @ e[:-k]) / n
    return float(x.mean() / math.sqrt(var / n)) if var > 0 else float("nan")


def one_sided_p(t: float, n: int) -> float:
    return float(stats.t.sf(t, df=max(n - 1, 1))) if t == t else 1.0


def stationary_bootstrap(x: np.ndarray, *, reps: int = REPS, block: float = BLOCK,
                         seed: int = SEED) -> tuple[float, float, float]:
    """90% interval of the mean and P(a 12-month sum > 0), stationary bootstrap (Politis–Romano)."""
    from arch.bootstrap import StationaryBootstrap

    bs = StationaryBootstrap(block, x, seed=seed)
    means = np.array([float(data[0][0].mean()) for data in bs.bootstrap(reps)])
    bs12 = StationaryBootstrap(block, x, seed=seed + 1)
    twelve = np.array([float(data[0][0][:12].sum()) for data in bs12.bootstrap(reps)])
    return float(np.quantile(means, 0.05)), float(np.quantile(means, 0.95)), float((twelve > 0).mean())


def spa_pvalue(excess: dict[str, np.ndarray], seed: int = SEED) -> float:
    """Hansen's SPA (consistent p): does any variant beat the equal-weighted universe?"""
    from arch.bootstrap import SPA

    n = min(len(v) for v in excess.values())
    losses = np.column_stack([-v[:n] for v in excess.values()])
    spa = SPA(np.zeros(n), losses, block_size=int(BLOCK), reps=REPS, seed=seed)
    spa.compute()
    return float(spa.pvalues["consistent"])


def deflated_sharpe(x: np.ndarray, trials: int) -> float:
    """Bailey & López de Prado (2014): P(true Sharpe > the best of ``trials`` lucky ones)."""
    n = len(x)
    sd = float(x.std(ddof=1))
    if n < 3 or sd == 0:
        return float("nan")
    sr = float(x.mean()) / sd
    skew, kurt = float(stats.skew(x, bias=False)), float(stats.kurtosis(x, fisher=False, bias=False))
    trial_sd = math.sqrt((1 + 0.5 * sr**2) / n)
    g = 0.5772156649
    sr0 = trial_sd * ((1 - g) * stats.norm.ppf(1 - 1 / trials) + g * stats.norm.ppf(1 - 1 / (trials * math.e)))
    denom = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr**2, 1e-12))
    return float(stats.norm.cdf((sr - sr0) * math.sqrt(n - 1) / denom))


@dataclass
class Row:
    variant: str
    period: str
    months: int
    mean_net: float
    mean_excess: float
    nw_t: float
    spearman: float
    g5_minus_g1: float
    cost: float
    gross_excess: float
    in_tbills: int


def _slice(frame: pl.DataFrame, variant: str, period: str) -> pl.DataFrame:
    a, b = PERIODS[period]
    return frame.filter((pl.col("variant") == variant) & (pl.col("month") >= a) & (pl.col("month") <= b))


def summarize(frame: pl.DataFrame) -> list[Row]:
    out = []
    for v in VARIANTS:
        for p in PERIODS:
            part = _slice(frame, v, p)
            if part.height == 0:
                continue
            ex = (part["net"] - part["ew_universe"]).to_numpy()
            out.append(Row(v, p, part.height, float(part["net"].mean()), float(ex.mean()),  # type: ignore[arg-type]
                           newey_west_t(ex), float(part["spearman"].drop_nans().mean() or 0.0),  # type: ignore[arg-type]
                           float((part["g5"] - part["g1"]).drop_nans().mean() or 0.0),  # type: ignore[arg-type]
                           float(part["costs"].mean()),  # type: ignore[arg-type]
                           float((part["gross"] - part["ew_universe"]).mean()),  # type: ignore[arg-type]
                           int((part["held"] == "").sum())))
    return out


def verdict(frame: pl.DataFrame, tbills_net: dict[str, float], ledger: int) -> str:
    rows = summarize(frame)
    by = {(r.variant, r.period): r for r in rows}
    later = frame.filter(pl.col("month") >= PERIODS["validation"][0])
    lines = ["# B2-VQ verdict", "", f"Ledger tests before this batch: {ledger}; with this batch: {ledger + 4}.", "",
             "| variant | period | months | net/mo | excess vs EW/mo | NW t | spearman | g5−g1 | cost/mo | months in T-bills |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r.variant} | {r.period} | {r.months} | {r.mean_net:+.2%} | {r.mean_excess:+.2%} | "
                     f"{r.nw_t:.2f} | {r.spearman:+.3f} | {r.g5_minus_g1:+.2%} | {r.cost:.2%} | {r.in_tbills} |")

    # Gate (§2): primary, both later periods.
    gate = all((PRIMARY, p) in by and by[(PRIMARY, p)].spearman > 0 and by[(PRIMARY, p)].g5_minus_g1 > 0
               for p in LATER)
    # Premium: positive in both later periods; p over validation+holdout pooled.
    ps: dict[str, float] = {}
    excess: dict[str, np.ndarray] = {}
    for v in VARIANTS:
        part = later.filter(pl.col("variant") == v)
        if part.height >= 3:
            ex = (part["net"] - part["ew_universe"]).to_numpy()
            excess[v] = ex
            ps[v] = one_sided_p(newey_west_t(ex), len(ex))
    positive = all((PRIMARY, p) in by and by[(PRIMARY, p)].mean_excess > 0 for p in LATER)
    p_primary = ps.get(PRIMARY, 1.0)
    q_bound = min(1.0, p_primary * (ledger + 4))
    ranked = sorted(ps.items(), key=lambda kv: kv[1])
    bh = {k: min(1.0, p * len(ranked) / (i + 1)) for i, (k, p) in enumerate(ranked)}
    spa = spa_pvalue({v: excess[v] for v in VARIANTS if v in excess and v != "B2-VQ-fin"}) \
        if len(excess) >= 2 else float("nan")
    prim_later = later.filter(pl.col("variant") == PRIMARY)
    cost_ok = bool(prim_later.height) and float(prim_later["costs"].mean()) <= 0.5 * float(  # type: ignore[arg-type]
        (prim_later["gross"] - prim_later["ew_universe"]).mean())  # type: ignore[arg-type]
    premium = gate and positive and q_bound <= Q_MAX and spa <= SPA_MAX and cost_ok

    lines += ["", "## Registered checks (primary B2-VQ)", "",
              f"* Gate (score sorts returns, validation and holdout): **{'pass' if gate else 'FAIL'}**",
              f"* Excess over the equal-weighted universe positive in both later periods: **{positive}**",
              f"* p (validation+holdout, one-sided, Newey–West): {p_primary:.4f}; "
              f"q bound over the ledger (Bonferroni, ≤ 0.10 needed): {q_bound:.4f}; "
              f"BH within the four: {bh.get(PRIMARY, float('nan')):.3f}",
              f"* SPA consistent p across B2-VQ, -mom, -noband (≤ 0.10 needed): {spa:.3f}",
              f"* Turnover cost ≤ half the gross excess: **{cost_ok}**",
              f"* Deflated Sharpe of the excess (trials = {ledger + 4}): "
              f"{deflated_sharpe(excess[PRIMARY], ledger + 4) if PRIMARY in excess else float('nan'):.3f}",
              "", f"**Premium verdict: {'Promising → implementable' if premium else 'not shown'}** "
              "(never Proven without the live journal).", ""]

    # Against T-bills (addendum 1 §2): estimates, not a pass rule.
    lines += ["## Against T-bills (net of the 20% tax), estimates", ""]
    for p in LATER:
        part = _slice(frame, PRIMARY, p)
        if part.height < 3:
            continue
        ex = np.array([n - tbills_net.get(m, 0.0) for m, n in zip(part["month"], part["net"])])
        lo, hi, p12 = stationary_bootstrap(ex)
        lines.append(f"* {p}: mean {ex.mean():+.2%}/mo, 90% interval {lo:+.2%} to {hi:+.2%}, "
                     f"P(12-month excess > 0) = {p12:.0%}")
    hold = by.get((PRIMARY, "holdout"))
    if hold:
        lines += ["", f"For the owner (halved, roadmap §11 rule 12): expected excess over the equal-weighted "
                      f"universe ≈ {hold.mean_excess / 2:+.2%} a month, after costs."]
    lines += ["", "Caveats: price returns (Mubasher does not adjust for cash dividends), listed companies only "
              "(survivorship), about 94 months (low power: 'not shown' is not 'disproved')."]
    return "\n".join(lines)


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        return
    frame = pl.read_parquet(sys.argv[1])
    with TBILLS.open(encoding="utf-8") as f:
        tb = {row["month"]: float(row["return_net"]) for row in csv.DictReader(f)}
    text = verdict(frame, tb, ledger_total())
    out = Path("egx_data/research") / f"b2vq_verdict_{date.today()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
