"""The TradingView collector's quarantine rules — SYNTHETIC bars (test-only).

No ``tvDatafeed`` and no network: every loader here is a fake, and every bar is
made up. What is under test is the writing, pacing and stop behaviour that keep
the unofficial source from being used before its trial passes.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from egxdata.adapters.tradingview import (
    MAX_CONSECUTIVE_FAILURES,
    PACE_SECONDS,
    TV_DIR,
    TV_SOURCE,
    Bar,
    BarLoader,
    collect_bars,
)

DAY1, DAY2 = date(2026, 1, 4), date(2026, 1, 5)

# SYNTHETIC — not market data.
BARS: dict[str, list[Bar]] = {
    "AAA": [
        (DAY2, 11.0, 12.0, 10.0, 11.5, 1000.0),
        (DAY1, 10.0, 11.0, 9.5, 10.5, 900.0),
        # A repeated session: the last answer is the one kept.
        (DAY2, 11.1, 12.1, 10.1, 11.6, 1100.0),
    ],
    "BBB": [(DAY1, 20.0, 21.0, 19.0, 20.5, 500.0)],
}


def make_loader(bars: dict[str, list[Bar]]) -> BarLoader:
    def load(ticker: str) -> list[Bar]:
        return bars[ticker]

    return load


def test_writes_one_sorted_deduplicated_parquet_per_stock(tmp_path: Path) -> None:
    summary = collect_bars(
        tmp_path,
        [("EG0000000001", "AAA"), ("EG0000000002", "BBB")],
        load=make_loader(BARS),
        sleep=lambda _: None,
    )

    assert summary["fetched"] == ["EG0000000001", "EG0000000002"]
    directory = tmp_path / TV_DIR
    assert sorted(p.name for p in directory.glob("*.parquet")) == [
        "EG0000000001.parquet",
        "EG0000000002.parquet",
    ]

    frame = pl.read_parquet(directory / "EG0000000001.parquet")
    assert list(frame.columns) == [
        "isin", "trade_date", "open", "high", "low", "close", "volume", "source",
    ]
    assert frame.schema == {
        "isin": pl.Utf8,
        "trade_date": pl.Date,
        "open": pl.Float64,
        "high": pl.Float64,
        "low": pl.Float64,
        "close": pl.Float64,
        "volume": pl.Float64,
        "source": pl.Utf8,
    }
    assert frame["trade_date"].to_list() == [DAY1, DAY2]
    assert frame["close"].to_list() == [10.5, 11.6]
    assert frame["volume"].to_list() == [900.0, 1100.0]
    assert set(frame["isin"].to_list()) == {"EG0000000001"}
    assert set(frame["source"].to_list()) == {TV_SOURCE}


def test_paces_every_request_but_the_first(tmp_path: Path) -> None:
    waits: list[float] = []
    securities = [("EG0000000001", "AAA"), ("EG0000000002", "BBB"), ("EG0000000003", "AAA")]

    collect_bars(tmp_path, securities, load=make_loader(BARS), sleep=waits.append)

    assert waits == [PACE_SECONDS] * (len(securities) - 1)


def test_empty_answer_is_listed_and_writes_no_file(tmp_path: Path) -> None:
    summary = collect_bars(
        tmp_path,
        [("EG0000000001", "AAA")],
        load=lambda _: [],
        sleep=lambda _: None,
    )

    assert summary["empty"] == ["EG0000000001"]
    assert summary["fetched"] == [] and summary["failed"] == {} and summary["stopped"] is False
    assert not (tmp_path / TV_DIR / "EG0000000001.parquet").exists()


def test_three_consecutive_failures_stop_and_later_stocks_are_never_loaded(tmp_path: Path) -> None:
    loaded: list[str] = []
    securities = [(f"EG000000000{i}", f"T{i}") for i in range(1, 6)]

    def load(ticker: str) -> list[Bar]:
        loaded.append(ticker)
        raise RuntimeError("refused")

    summary = collect_bars(tmp_path, securities, load=load, sleep=lambda _: None)

    assert summary["stopped"] is True
    assert loaded == [ticker for _, ticker in securities[:MAX_CONSECUTIVE_FAILURES]]
    assert summary["failed"] == {
        isin: "RuntimeError" for isin, _ in securities[:MAX_CONSECUTIVE_FAILURES]
    }
    assert summary["fetched"] == [] and summary["empty"] == []


def test_failures_broken_by_a_success_do_not_stop_the_run(tmp_path: Path) -> None:
    securities = [("EG0000000001", "AAA"), ("EG0000000002", "BBB"), ("EG0000000003", "AAA")]
    calls = {"n": 0}

    def load(ticker: str) -> list[Bar]:
        calls["n"] += 1
        if calls["n"] <= MAX_CONSECUTIVE_FAILURES - 1:
            raise RuntimeError("refused")
        return BARS[ticker]

    summary = collect_bars(tmp_path, securities, load=load, sleep=lambda _: None)

    assert summary["stopped"] is False
    assert summary["fetched"] == ["EG0000000003"]
    assert list(summary["failed"]) == ["EG0000000001", "EG0000000002"]


def test_no_temporary_file_is_left_behind(tmp_path: Path) -> None:
    collect_bars(
        tmp_path,
        [("EG0000000001", "AAA"), ("EG0000000002", "BBB")],
        load=make_loader(BARS),
        sleep=lambda _: None,
    )

    assert list(tmp_path.rglob("*.tmp")) == []
