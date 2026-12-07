"""S21 support touches on made-up sessions: heavy trading at 100, a rise to 120, then a dip back."""

from __future__ import annotations

from datetime import date, timedelta

from trader.volume_profile import BIN, support_touches

D = [date(2024, 1, 1) + timedelta(days=i) for i in range(200)]


def _run(path: list[tuple[float, float, float, float]], **kw: object) -> list[tuple[date, float]]:
    """path: (high, low, close, volume) per session."""
    n = len(path)
    hs, ls, cs, vs = (list(x) for x in zip(*path, strict=True))
    return support_touches(D[:n], hs, ls, cs, vs, [1e6] * n, kw.pop("bad", [False] * n),  # type: ignore[arg-type]
                           warm_up=5, **kw)  # type: ignore[arg-type]


BASE = [(100.5, 99.5, 100.0, 1e6)] * 10 + [(120.5, 119.5, 120.0, 1e4)] * 5


def test_a_dip_into_the_heaviest_zone_below_is_a_touch() -> None:
    ((day, bottom),) = _run(BASE + [(118.0, 100.5, 101.0, 1e4)])
    assert day == D[15] and bottom <= 100.0 < bottom * BIN ** 2


def test_breaking_through_the_zone_or_not_reaching_it_is_no_touch() -> None:
    assert _run(BASE + [(118.0, 90.0, 92.0, 1e4)]) == []     # closed below the zone
    assert _run(BASE + [(121.0, 110.0, 112.0, 1e4)]) == []    # stayed above it


def test_a_bad_print_on_the_day_or_too_little_history_gives_nothing() -> None:
    path = BASE + [(118.0, 100.5, 101.0, 1e4)]
    assert _run(path, bad=[False] * 15 + [True]) == []
    hs, ls, cs, vs = (list(x) for x in zip(*path, strict=True))
    assert support_touches(D[:16], hs, ls, cs, vs, [1e6] * 16, [False] * 16) == []   # default warm-up 80
