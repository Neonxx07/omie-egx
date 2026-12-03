"""C8 groundwork: T-bills vs EGX 30 vs gold, described side by side (no allocation chosen).

    .venv/bin/python tools/omie_c8_compare.py

Monthly, same three periods as the 2026-11-14 cash-switch pilot (1998-2010, 2011-2018,
2019-2025; T-bill yields end 2025-08, so the last period ends there). For each asset, in EGP,
in USD and (from 2011, CPI held from 2010) real EGP: compound annual return, annualised
volatility of monthly returns, maximum drawdown on month-ends, worst 12 months, Sharpe and
Sortino against T-bills (downside = months below the T-bill month, root mean square over all
months), and the correlation of monthly EGP returns with EGX 30.

* T-bills: IMF 91-day yield / 12 a month, gross (before the 20% tax), never losing; and
  ``tbills_net`` after the 20% tax on the yield. Stock returns are before the 10% tax on
  dividends (about 0.3 points a year on EGX30's ~3% dividend yield) and before trading costs.
* EGX 30: CASE30 month-end close, a **price** index (no dividends: understates it); and
  ``egx30_tr``, EGX's own EGX30 total-return index (dividends in), shown only for a period
  it fully covers (it starts 2009-02).
* Gold: World Bank monthly **average** USD/oz times IMF end-of-month EGP/USD; no storage,
  spread or VAT (a 1-3% round trip on bars and coins in Egypt is not included).

A description of the past, not a forecast and not an allocation. Writes
``egx_data/research/c8_compare_<date>.json``. No network.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_pilots import ROOT, _index_monthly, _macro  # noqa: E402
from trader.cash_switch import annualised, worst_window  # noqa: E402

TBILL_TAX = 0.20
PERIODS = (("1998-2010", "1998-01", "2010-12"), ("2011-2018", "2011-01", "2018-12"),
           ("2019-2025", "2019-01", "2025-08"))


def _returns(level: dict[str, float], months: list[str]) -> list[float | None]:
    out: list[float | None] = []
    for a, b in zip(months, months[1:]):
        out.append(level[b] / level[a] - 1 if a in level and b in level else None)
    return out


def _drawdown(monthly: list[float]) -> float:
    value = peak = 1.0
    worst = 0.0
    for r in monthly:
        value *= 1 + r
        peak = max(peak, value)
        worst = min(worst, value / peak - 1)
    return worst


def _stats(r: list[float], cash: list[float], index: list[float]) -> dict[str, Any]:
    n = len(r)
    mean = sum(r) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in r) / (n - 1)) if n > 1 else 0.0
    excess = [x - c for x, c in zip(r, cash)]
    ex_mean = sum(excess) / n
    ex_sd = math.sqrt(sum((x - ex_mean) ** 2 for x in excess) / (n - 1)) if n > 1 else 0.0
    downside = math.sqrt(sum(min(0.0, x) ** 2 for x in excess) / n)
    im = sum(index) / n
    cov = sum((x - mean) * (y - im) for x, y in zip(r, index)) / (n - 1)
    isd = math.sqrt(sum((y - im) ** 2 for y in index) / (n - 1))
    return {"months": n, "annual": annualised(r), "vol": sd * math.sqrt(12),
            "max_drawdown": _drawdown(r), "worst_12m": worst_window(r, 12),
            "sharpe_vs_tbills": ex_mean / ex_sd * math.sqrt(12) if ex_sd else None,
            "sortino_vs_tbills": ex_mean * 12 / (downside * math.sqrt(12)) if downside else None,
            "corr_with_egx30": cov / (sd * isd) if sd and isd else None}


def pct(x: float | None) -> str:
    return "  n/a" if x is None else f"{x:+6.1%}"


def num(x: float | None) -> str:
    return " n/a" if x is None else f"{x:+.2f}"


def main() -> int:
    fx, tb, cpi, gold_usd = (_macro("EGY_FX_EOP"), _macro("EGY_TBILL_YIELD"),
                             _macro("EGY_CPI_ALL_IX"), _macro("WB_GOLD_USD_TOZ"))
    egx = _index_monthly("CASE30")
    egx_tr = _index_monthly("EGX30_TR")        # EGX's total-return EGX30, from 2009-02 (D6)
    gold = {m: v * fx[m] for m, v in gold_usd.items() if m in fx}
    result: dict[str, Any] = {"run": date.today().isoformat(), "periods": {}}
    for name, first, last in PERIODS:
        months = sorted(m for m in fx if first <= m <= last)
        start = f"{int(first[:4]) - 1}-12"
        months = [start] + months
        fx_r = _returns(fx, months)
        cash = [tb[a] / 100 / 12 if a in tb else None for a in months[:-1]]
        series = {"tbills": cash, "egx30": _returns(egx, months), "gold": _returns(gold, months)}
        # T-bills after the 20% withholding tax on their yield (what an individual keeps).
        cash_net = [None if c is None else c * (1 - TBILL_TAX) for c in cash]
        cpi_r = _returns(cpi, months)
        tr_r = _returns(egx_tr, months)
        keep = [i for i in range(len(fx_r))
                if fx_r[i] is not None and all(s[i] is not None for s in series.values())]
        missing = len(fx_r) - len(keep)
        per: dict[str, Any] = {"months_missing": missing}
        cash_k = [float(cash[i]) for i in keep]  # type: ignore[arg-type]
        idx_k = [float(series["egx30"][i]) for i in keep]  # type: ignore[arg-type]
        optional: dict[str, list[float | None]] = {"tbills_net": cash_net}
        if all(tr_r[i] is not None for i in keep):
            optional["egx30_tr"] = tr_r
        for asset, rets in {**series, **optional}.items():
            egp = [float(rets[i]) for i in keep]  # type: ignore[arg-type]
            usd = [(1 + x) / (1 + float(fx_r[i])) - 1 for x, i in zip(egp, keep)]  # type: ignore[arg-type]
            row = _stats(egp, cash_k, idx_k)
            row["annual_usd"] = annualised(usd)
            if asset.startswith("tbills"):          # a ratio of cash against cash means nothing
                row["sharpe_vs_tbills"] = row["sortino_vs_tbills"] = None
            real_i = [i for i in keep if cpi_r[i] is not None]
            if len(real_i) == len(keep):
                real = [(1 + float(rets[i])) / (1 + float(cpi_r[i])) - 1 for i in keep]  # type: ignore[arg-type]
                row["annual_real_egp"] = annualised(real)
            per[asset] = row
        result["periods"][name] = per

    out = ROOT / "research" / f"c8_compare_{date.today().isoformat()}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    for name, per in result["periods"].items():
        print(f"{name} (months missing: {per['months_missing']})")
        print("  asset      EGP/yr  USD/yr  real/yr   vol    maxDD  worst12  Sharpe Sortino corrEGX30")
        for asset in ("tbills", "tbills_net", "egx30", "egx30_tr", "gold"):
            if asset not in per:
                continue
            r = per[asset]
            print(f"  {asset:10s} {pct(r['annual'])} {pct(r['annual_usd'])} {pct(r.get('annual_real_egp'))} "
                  f"{r['vol']:6.1%} {pct(r['max_drawdown'])} {pct(r['worst_12m'])} "
                  f"{num(r['sharpe_vs_tbills']):>6} {num(r['sortino_vs_tbills']):>6} {num(r['corr_with_egx30']):>6}")
    print(f"saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
