"""The history check: made-up frames only, no file outside ``tmp_path`` is read."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_mubasher_check_daily import compare  # noqa: E402

ISIN = "EG0000000001"
SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "close": pl.Float64,
}


def _frame(closes: list[float], implied: list[float | None] | None = None) -> pl.DataFrame:
    dates = [date(2024, 1, 2) + timedelta(days=index) for index in range(len(closes))]
    frame = pl.DataFrame(
        {"isin": [ISIN] * len(closes), "trade_date": dates, "close": closes},
        schema=SCHEMA,
    )
    if implied is None:
        return frame
    return frame.with_columns(pl.Series("implied_shares", implied, dtype=pl.Float64))


def test_equal_closes_agree_on_every_overlapping_day() -> None:
    closes = [10.0, 11.0, 12.0]
    mub = _frame(closes, [100.0, 100.0, 100.0])

    table = compare(mub, _frame(closes))

    assert table.height == 1
    row = table.row(0, named=True)
    assert row["isin"] == ISIN
    assert row["overlap_days"] == 3
    assert row["same_days"] == 3
    assert row["first_overlap"] == date(2024, 1, 2)
    assert row["last_overlap"] == date(2024, 1, 4)
    assert row["factor_steps"] == 0
    assert row["last_factor"] == 1.0
    assert row["implied_shares_steps"] == 0


def test_one_step_in_the_factor_is_counted_and_the_last_one_is_kept() -> None:
    mub = _frame([10.0, 10.0, 10.0, 10.0], [100.0, 100.0, 120.0, 120.0])
    raw = _frame([10.0, 10.0, 11.0, 11.0])

    table = compare(mub, raw)

    row = table.row(0, named=True)
    assert row["factor_steps"] == 1
    assert row["last_factor"] == 1.1
    assert row["same_days"] == 2
    assert row["implied_shares_steps"] == 1


def _mub(values: list[float]) -> pl.DataFrame:
    from datetime import timedelta
    start = date(2024, 1, 1)
    return pl.DataFrame({"isin": ["A"] * len(values),
                         "trade_date": [start + timedelta(days=i) for i in range(len(values))],
                         "implied_shares": values})


def test_share_steps_finds_one_jump_and_ignores_noise() -> None:
    from omie_mubasher_check_daily import share_steps
    steps = share_steps(_mub([100.0, 100.4, 100.0, 110.0, 110.0]))
    assert steps.height == 1 and abs(steps["ratio"][0] - 1.1) < 1e-9


def test_match_steps_within_three_sessions_and_via_next_session() -> None:
    from datetime import timedelta
    from omie_mubasher_check_daily import match_steps
    mub = _mub([100.0] * 10)
    days = sorted(mub["trade_date"].to_list())
    steps = pl.DataFrame({"isin": ["A", "A"], "trade_date": [days[5], days[1]], "ratio": [1.1, 1.1]})
    actions = pl.DataFrame({"isin": ["A"], "ex_date": [days[7]], "kind": ["split_or_bonus"]})
    out = match_steps(steps, actions, {"A": days})
    assert out["explained"].to_list() == [True, False]
    assert out["matched_kind"].to_list() == ["split_or_bonus", None]
    # an ex_date that is not a session matches through the next session
    gapped = [d for d in days if d != days[6]]
    out2 = match_steps(steps.head(1), pl.DataFrame({"isin": ["A"], "ex_date": [days[6]], "kind": ["bonus"]}),
                       {"A": gapped})
    assert out2["explained"].to_list() == [True]
    assert days[6] - days[5] == timedelta(days=1)


def test_lasting_steps_keep_a_lasting_change_once_and_ignore_a_one_day_glitch() -> None:
    from omie_mubasher_check_daily import lasting_steps
    glitch = [100.0] * 15 + [180.0] + [100.0] * 15
    assert lasting_steps(_mub(glitch)).height == 0
    lasting = [100.0] * 15 + [120.0] * 15
    steps = lasting_steps(_mub(lasting))
    assert steps.height == 1 and abs(steps["ratio"][0] - 1.2) < 1e-9
    assert steps["trade_date"][0] == date(2024, 1, 16)
