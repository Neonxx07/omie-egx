from __future__ import annotations

import pytest

from trader.cash_switch import (
    annualised,
    lagged,
    max_drawdown,
    months_between,
    run_switch,
    signal_fx,
    signal_realrate,
    signal_reserves,
    signal_trend,
    to_usd,
    worst_window,
)


def test_months_between_across_year_end() -> None:
    assert months_between("2020-11", "2021-02") == [
        "2020-11",
        "2020-12",
        "2021-01",
        "2021-02",
    ]
    assert months_between("2020-03", "2020-03") == ["2020-03"]
    assert months_between("2020-04", "2020-03") == []


def test_lagged_hits_and_misses() -> None:
    series = {"2020-01": 1.0, "2020-03": 3.0}
    assert lagged(series, "2020-03", 2) == 1.0
    assert lagged(series, "2020-03", 0) == 3.0
    assert lagged(series, "2020-03", 1) is None
    assert lagged(series, "2021-01", 0) is None


def test_signal_trend() -> None:
    assert signal_trend({"2020-01": 100.0, "2020-02": 100.0, "2020-03": 80.0}, "2020-03", 3) is True
    assert signal_trend({"2020-01": 100.0, "2020-02": 100.0, "2020-03": 120.0}, "2020-03", 3) is False
    assert signal_trend({"2020-01": 100.0, "2020-03": 80.0}, "2020-03", 3) is None


def test_signal_reserves() -> None:
    assert signal_reserves({"2019-12": 100.0, "2020-06": 80.0}, "2020-08") is True
    assert signal_reserves({"2019-12": 80.0, "2020-06": 100.0}, "2020-08") is False
    assert signal_reserves({"2019-12": 100.0}, "2020-08") is None


def test_signal_realrate() -> None:
    cpi = {"2019-06": 100.0, "2020-06": 110.0}
    assert signal_realrate({"2020-08": 16.0}, cpi, "2020-08") is True
    assert signal_realrate({"2020-08": 14.0}, cpi, "2020-08") is False
    assert signal_realrate({"2020-08": 16.0}, {"2020-06": 110.0}, "2020-08") is None
    assert signal_realrate({"2020-08": 16.0}, cpi, "2020-09") is None


def test_signal_fx() -> None:
    assert signal_fx({"2020-03": 18.0, "2020-06": 20.0}, "2020-06") is True
    assert signal_fx({"2020-03": 18.0, "2020-06": 18.0}, "2020-06") is False
    assert signal_fx({"2020-06": 20.0}, "2020-06") is None


def test_signals_ignore_data_after_the_decision_month() -> None:
    # Each signal is evaluated at its base month, then a value dated after that
    # month is changed.  The look-ahead guard says the answer cannot move.
    trend_base = {"2020-01": 100.0, "2020-02": 100.0, "2020-03": 80.0}
    assert signal_trend(trend_base, "2020-03", 3) == signal_trend(
        {**trend_base, "2020-04": 999.0}, "2020-03", 3
    )

    reserves_base = {"2019-12": 100.0, "2020-06": 80.0}
    assert signal_reserves(reserves_base, "2020-08") == signal_reserves(
        {**reserves_base, "2020-09": 999.0}, "2020-08"
    )

    cpi_base = {"2019-06": 100.0, "2020-06": 110.0}
    tbill_base = {"2020-08": 16.0}
    assert signal_realrate(tbill_base, cpi_base, "2020-08") == signal_realrate(
        {**tbill_base, "2020-09": 99.0}, {**cpi_base, "2020-09": 999.0}, "2020-08"
    )

    fx_base = {"2020-03": 18.0, "2020-06": 20.0}
    assert signal_fx(fx_base, "2020-06") == signal_fx(
        {**fx_base, "2020-07": 999.0}, "2020-06"
    )


def test_lagged_signals_ignore_the_decision_month_and_its_previous_month() -> None:
    reserves_base = {"2019-12": 100.0, "2020-06": 80.0}
    expected = signal_reserves(reserves_base, "2020-08")
    for month in ("2020-08", "2020-07"):
        assert signal_reserves({**reserves_base, month: 999.0}, "2020-08") == expected
        assert signal_reserves({**reserves_base, month: 0.0}, "2020-08") == expected

    cpi_base = {"2019-06": 100.0, "2020-06": 110.0}
    tbill = {"2020-08": 16.0}
    expected = signal_realrate(tbill, cpi_base, "2020-08")
    for month in ("2020-08", "2020-07"):
        assert signal_realrate(tbill, {**cpi_base, month: 999.0}, "2020-08") == expected
        assert signal_realrate(tbill, {**cpi_base, month: 0.0}, "2020-08") == expected


INDEX = {"2020-01": 100.0, "2020-02": 110.0, "2020-03": 121.0, "2020-04": 133.1}
TBILL = {"2020-01": 12.0, "2020-02": 12.0, "2020-03": 12.0}


def test_run_switch_always_false_follows_the_index() -> None:
    result = run_switch(INDEX, TBILL, lambda month: False, "2020-01", "2020-04")
    assert result.months == ("2020-02", "2020-03", "2020-04")
    assert result.in_cash == (False, False, False)
    assert result.monthly == pytest.approx(result.always_index)
    assert result.always_index == pytest.approx((0.1, 0.1, 0.1))
    assert result.switches == 0


def test_run_switch_always_true_holds_cash_after_one_switch() -> None:
    result = run_switch(INDEX, TBILL, lambda month: True, "2020-01", "2020-04")
    assert result.in_cash == (True, True, True)
    assert result.always_cash == pytest.approx((0.01, 0.01, 0.01))
    # The first held month is the change away from the starting invested position.
    assert result.monthly == pytest.approx((0.005, 0.01, 0.01))
    assert result.switches == 1


def test_run_switch_alternating_signal_charges_every_change() -> None:
    def alternate(month: str) -> bool:
        return month in ("2020-01", "2020-03")

    result = run_switch(INDEX, TBILL, alternate, "2020-01", "2020-04")
    assert result.in_cash == (True, False, True)
    assert result.monthly == pytest.approx((0.01 - 0.005, 0.1 - 0.005, 0.01 - 0.005))
    assert result.switches == 3


def test_decision_in_one_month_is_applied_to_the_next_month_only() -> None:
    index = {
        "2020-01": 100.0,
        "2020-02": 110.0,
        "2020-03": 121.0,
        "2020-04": 133.1,
        "2020-05": 146.41,
    }
    tbill = {"2020-01": 12.0, "2020-02": 12.0, "2020-03": 12.0, "2020-04": 12.0}

    def signal(month: str) -> bool | None:
        if month == "2020-02":
            return True
        if month == "2020-03":
            return False
        if month == "2020-04":
            return None
        return False

    result = run_switch(index, tbill, signal, "2020-01", "2020-05")
    assert result.months == ("2020-02", "2020-03", "2020-04", "2020-05")
    assert result.in_cash == (False, True, False, False)
    assert result.monthly == pytest.approx((0.1, 0.01 - 0.005, 0.1 - 0.005, 0.1))
    assert result.switches == 2


def test_annualised() -> None:
    assert annualised([0.01] * 12) == pytest.approx(0.12682503013196977)
    assert annualised([0.1, 0.1]) == pytest.approx(2.138428376721)
    assert annualised([]) == 0.0


def test_worst_window() -> None:
    assert worst_window([0.1, -0.2, 0.1, 0.1], 2) == pytest.approx(-0.12)
    assert worst_window([0.1, -0.2, 0.1, 0.1], 5) is None


def test_max_drawdown() -> None:
    assert max_drawdown([0.1, -0.5, 0.1]) == pytest.approx(-0.5)
    assert max_drawdown([0.1, 0.1]) == 0.0
    assert max_drawdown([]) == 0.0


def test_to_usd() -> None:
    rates = {"2020-01": 10.0, "2020-02": 12.0, "2020-03": 15.0}
    converted = to_usd([0.1, 0.0], ["2020-02", "2020-03"], rates)
    assert converted == pytest.approx((1.1 * 10 / 12 - 1, 1.0 * 12 / 15 - 1))


def test_to_usd_missing_rate_raises() -> None:
    with pytest.raises(ValueError):
        to_usd([0.1], ["2020-02"], {"2020-02": 12.0})
