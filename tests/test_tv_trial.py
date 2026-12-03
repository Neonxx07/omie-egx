"""The TradingView trial's wiring — SYNTHETIC prices (test-only).

Builds a miniature warehouse root and a fake loader, so the test covers the
reference selection and the comparison without ``tvDatafeed`` and without a
request. Every price here is made up.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from tv_trial import adjusted_reference, run_trial  # noqa: E402

DAYS = [date(2026, 1, 4) + timedelta(days=i) for i in range(10)]

AAA_ISIN, BBB_ISIN, UNCHECKED_ISIN = "EG0000000001", "EG0000000002", "EG0000000003"


def _write_inputs(root: Path) -> None:
    """A tiny ``gold/adjusted_prices`` and the securities table it is joined to."""
    gold = root / "gold" / "adjusted_prices"
    gold.mkdir(parents=True)
    pl.DataFrame(
        {
            "isin": [AAA_ISIN] * 10 + [BBB_ISIN] * 10 + [UNCHECKED_ISIN] * 10,
            "trade_date": DAYS * 3,
            "close": [100.0] * 30,
            "volume": [1000.0] * 30,
            "price_basis": ["adjusted"] * 30,
            # The third security has no action set, so its "adjusted" series is
            # still raw and must not be used as a reference.
            "actions_checked": [True] * 20 + [False] * 10,
        }
    ).write_parquet(gold / "adjusted_prices.parquet")

    securities = root / "silver" / "securities"
    securities.mkdir(parents=True)
    pl.DataFrame(
        {
            "isin": [AAA_ISIN, BBB_ISIN, UNCHECKED_ISIN],
            "ticker": ["AAA", "BBB", "CCC"],
            "security_type": ["equity", "equity", "equity"],
        }
    ).write_parquet(securities / "securities.parquet")


def test_adjusted_reference_skips_an_unchecked_security(tmp_path: Path) -> None:
    _write_inputs(tmp_path)

    references = adjusted_reference(tmp_path)

    assert [(ticker, isin) for ticker, isin, _ in references] == [
        ("AAA", AAA_ISIN),
        ("BBB", BBB_ISIN),
    ]
    assert references[0][2] == {day: 100.0 for day in DAYS}


def test_run_trial_passes_the_matching_series_and_fails_the_disagreeing_one(tmp_path: Path) -> None:
    _write_inputs(tmp_path)
    loaded: list[str] = []

    def load(ticker: str) -> list[tuple[date, float, float, float, float, float]]:
        loaded.append(ticker)
        close = {"AAA": 100.0, "BBB": 90.0}[ticker]   # BBB is 10% off the reference
        return [(day, close, close, close, close, 1000.0) for day in DAYS]

    checks, summary = run_trial(tmp_path, load=load, limit=20, sleep=lambda _: None)

    assert [c.name for c in checks] == [f"AAA ({AAA_ISIN})", f"BBB ({BBB_ISIN})"]
    assert [c.passed for c in checks] == [True, False]
    assert summary["fetched"] == [AAA_ISIN, BBB_ISIN]
    assert loaded == ["AAA", "BBB"]   # the unchecked security was never asked for
