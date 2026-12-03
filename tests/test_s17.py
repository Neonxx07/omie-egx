"""S17 counting on a made-up stock: one spike, news 3 sessions later, a cluster blocked."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_s17_volume_news import events, lift  # noqa: E402


def test_spike_news_and_cluster() -> None:
    n = 60
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(n)]
    volume = [100.0] * n
    volume[30] = volume[33] = 1000.0                     # 33 is inside the 10-session gap: no second event
    close = [10.0] * 30 + [11.0] * (n - 30)              # day 30 closes up 10%
    daily = pl.DataFrame({"isin": ["A"] * n, "trade_date": days, "close": close, "high": close, "low": close,
                          "volume": volume, "turnover": [v * 1000 for v in volume], "bad": [False] * n})
    evs, usual = events(daily, {"A": [days[33]]})
    assert len(evs) == 1
    e = evs[0]
    assert (e["day"], e["direction"], e["news_1"], e["news_5"]) == (days[30], 1, False, True)
    assert e["net_next_5"] == pytest.approx(0.0 - e["cost"])   # flat after the jump: only the cost
    # the usual chance in January counts the non-spike days whose next 5 sessions hold the news
    hits, total = usual[(1, 5)]
    assert hits == 2 and total > 0                         # Jan 29, 30 (index 28, 29); 31, 32 fall in February
    assert usual[(2, 5)][0] == 2
    assert lift(evs, usual, 5) == pytest.approx(total / hits)
