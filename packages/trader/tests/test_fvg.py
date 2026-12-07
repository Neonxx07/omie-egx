from __future__ import annotations

from datetime import date, timedelta

import pytest

from trader.fvg import bullish_fvgs

D = [date(2024, 1, 1) + timedelta(days=i) for i in range(30)]


def _run(highs: list[float], lows: list[float], **kw: object) -> list[tuple[date, float]]:
    n = len(highs)
    closes = [(h + lo) / 2 for h, lo in zip(highs, lows, strict=True)]
    return bullish_fvgs(D[:n], highs, lows, closes, kw.pop("turnover", [1e6] * n),  # type: ignore[arg-type]
                        kw.pop("bad", [False] * n), **kw)  # type: ignore[arg-type]


def test_a_gap_between_day_one_high_and_day_three_low_is_found() -> None:
    #           day 0 high 10, day 1 jumps (mid close 10.75), day 2 low 10.5 > 10
    ((day, gap),) = _run([10.0, 11.0, 11.5], [9.5, 10.5, 10.5])
    assert day == D[2] and gap == pytest.approx(0.5 / 10.75)


def test_touching_or_small_gaps_are_not_gaps() -> None:
    assert _run([10.0, 11.0, 11.5], [9.5, 10.5, 10.0]) == []          # low equals the old high
    assert _run([10.0, 10.1, 10.2], [9.5, 10.0, 10.05]) == []         # 0.5% < 1%


def test_thin_trading_bad_prints_and_repeats_are_skipped() -> None:
    h, lo = [10.0, 11.0, 11.5], [9.5, 10.5, 10.5]
    assert _run(h, lo, turnover=[1e6, 1e6, 50_000.0]) == []
    assert _run(h, lo, bad=[False, True, False]) == []
    # a rising staircase gaps every day; only one event per 10 sessions
    stairs_h = [10.0 * 1.05 ** i for i in range(15)]
    stairs_lo = [x * 0.99 for x in stairs_h]
    assert [d for d, _ in _run(stairs_h, stairs_lo)] == [D[2], D[13]]
