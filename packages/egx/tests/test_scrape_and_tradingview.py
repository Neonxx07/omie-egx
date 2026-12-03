"""egxdata.scrape and egxdata.tradingview on made-up data: no network, no browser."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import polars as pl
import pytest

from egxdata import scrape, tradingview

HTML = "<html><head><title>EGX</title></head><body><p class='p'>12.5</p><p class='p'>13</p></body></html>"


def test_a_page_is_fetched_and_parsed() -> None:
    page = scrape.fetch("https://x.test/a", fetcher=lambda url, mode: (200, url, HTML))
    assert page.ok and page.mode == "http"
    assert page.css("p.p::text") == ["12.5", "13"]


def test_a_failure_is_recorded_not_raised() -> None:
    def boom(url: str, mode: str) -> tuple[int | None, str, str]:
        raise TimeoutError("slow")
    page = scrape.fetch("https://x.test/a", fetcher=boom)
    assert not page.ok and page.error == "TimeoutError: slow"


def test_an_unknown_mode_is_refused() -> None:
    with pytest.raises(ValueError):
        scrape.fetch("https://x.test", mode="turbo")


def test_pages_are_paced_capped_and_a_refusal_does_not_stop_the_run() -> None:
    slept: list[float] = []
    answers = {"https://x.test/1": 403, "https://x.test/2": 200, "https://x.test/3": 200}
    pages = scrape.fetch_many(list(answers), fetcher=lambda u, m: (answers[u], u, HTML),
                              sleep=slept.append, pace=2.0, limit=2)
    assert [p.status for p in pages] == [403, 200], "capped at 2; the 403 did not stop it"
    assert slept == [2.0]


def frame(closes: list[float], first_day: int = 1) -> pd.DataFrame:
    index = pd.DatetimeIndex([datetime(2026, 11, first_day + i, 10) for i in range(len(closes))],
                             name="datetime")
    return pd.DataFrame({"symbol": "EGX:X", "open": closes, "high": closes, "low": closes,
                         "close": closes, "volume": [1.0] * len(closes)}, index=index)


def test_bars_have_the_fixed_columns_oldest_first() -> None:
    got = tradingview.bars("COMI", n_bars=99_999,
                           download=lambda s, e, i, n: frame([1.0, 2.0]) if n == 5000 else None)
    assert got.columns == list(tradingview.BAR_COLUMNS)
    assert got["symbol"].to_list() == ["COMI", "COMI"] and got["close"].to_list() == [1.0, 2.0]


def test_no_bars_is_an_error() -> None:
    with pytest.raises(tradingview.TradingViewError):
        tradingview.bars("NOPE", download=lambda s, e, i, n: None)
    with pytest.raises(ValueError):
        tradingview.bars("COMI", interval="2 Days")


def test_closes_skip_a_failing_stock_and_name_it() -> None:
    data = {"AAA": frame([10.0, 11.0, 12.0]), "BBB": frame([5.0, 6.0], first_day=2)}
    wide, failed = tradingview.closes(
        ["AAA", "BAD", "BBB"], "Daily", date(2026, 11, 2), date(2026, 11, 3),
        download=lambda s, e, i, n: data.get(s), sleep=lambda _: None)
    assert failed == ["BAD"]
    assert wide.columns == ["time", "AAA", "BBB"]
    assert wide["time"].to_list() == [date(2026, 11, 2), date(2026, 11, 3)]
    assert wide.select("AAA", "BBB").rows() == [(11.0, 5.0), (12.0, 6.0)]
    assert isinstance(wide, pl.DataFrame)


def test_a_stuck_download_ends_at_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import types

    release = threading.Event()

    class Socket:
        def close(self) -> None:
            release.set()

    class Client:
        def __init__(self) -> None:
            self.ws = Socket()

        def get_hist(self, **_: object) -> None:
            release.wait(10)            # stuck until the socket is closed

    fake = types.SimpleNamespace(TvDatafeed=Client,
                                 Interval=types.SimpleNamespace(in_daily="1D"))
    monkeypatch.setitem(__import__("sys").modules, "tvDatafeed", fake)
    monkeypatch.setattr(tradingview, "DEADLINE_SECONDS", 0.2)
    with pytest.raises(tradingview.TradingViewError, match="no answer"):
        tradingview._download("COMI", "EGX", "Daily", 5)
    assert release.is_set(), "the socket is closed, so the worker ends"
