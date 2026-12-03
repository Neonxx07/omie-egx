"""The B2-VQ verdict applies the registered rules (tools/omie_b2vq_verdict.py) — made-up monthly tables."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_b2vq_verdict import VARIANTS, deflated_sharpe, newey_west_t, verdict  # noqa: E402


def _months() -> list[str]:
    return [f"{y}-{m:02d}" for y in range(2019, 2027) for m in range(1, 13)][:94]


def _table(edge: float, seed: int = 1) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for v in VARIANTS:
        for i, month in enumerate(_months()):
            ew = rng.normal(0.01, 0.05)
            gross = ew + edge + rng.normal(0, 0.01)
            rows.append({"month": month, "variant": v, "n_eligible": 40, "held": "A,B",
                         "gross": gross, "costs": 0.001, "net": gross - 0.001, "ew_universe": ew,
                         "tbill": 0.015, "g1": 0.0, "g2": 0.0, "g3": 0.0, "g4": 0.0,
                         "g5": edge * 2 + rng.normal(0, 0.001), "spearman": 0.1 if edge > 0 else -0.05})
    return pl.DataFrame(rows)


def test_a_strong_edge_passes_and_no_edge_does_not() -> None:
    tb = {m: 0.012 for m in _months()}
    strong = verdict(_table(0.02), tb, ledger=279)
    assert "Gate (score sorts returns, validation and holdout): **pass**" in strong
    assert "Promising → implementable" in strong
    none = verdict(_table(0.0), tb, ledger=279)
    assert "**FAIL**" in none and "not shown" in none


def test_newey_west_and_deflated_sharpe_behave() -> None:
    x = np.full(50, 0.01) + np.random.default_rng(3).normal(0, 0.01, 50)
    assert newey_west_t(x) > 3
    assert deflated_sharpe(x, 1000) > deflated_sharpe(x * 0.1 + np.random.default_rng(4).normal(0, 0.01, 50), 1000)
