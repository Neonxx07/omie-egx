"""The card writer (trader.card) — SYNTHETIC data (test-only)."""

from __future__ import annotations

from datetime import date
from typing import Any

import polars as pl
import pytest

from trader.card import (
    BUY_CHANCE,
    MAX_SHARE_OF_VALUE_TRADED,
    NAMES,
    WATCH_CHANCE,
    Card,
    Evidence,
    Stock,
    action,
    calibration_line,
    cost_line,
    evidence_from,
    make_card,
    no_signal,
    not_enough,
    pick,
)

DAY = date(2026, 11, 16)


def _stock(**overrides: Any) -> Stock:
    values: dict[str, Any] = {
        "ticker": "COMI",
        "close": 100.0,
        "day": DAY,
        "held": False,
        "round_trip": 0.0075,
        "median_value_traded": 1_000_000.0,
        "order_egp": 1_000.0,
    }
    values.update(overrides)
    return Stock(**values)


def _evidence(**overrides: Any) -> Evidence:
    values: dict[str, Any] = {
        "type_id": "R1",
        "expects": "rise",
        "window": 20,
        "status": "passes",
        "shown": 0.62,
        "usual": 0.48,
        "hits": 31,
        "episodes": 50,
        "months": 14,
        "median_end": 0.12,
        "q25_end": 0.05,
        "q75_end": 0.20,
        "median_peak_hits": 0.15,
    }
    values.update(overrides)
    return Evidence(**values)


def _count_row(type_id: str, window: int, period: str, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "type": type_id,
        "expects": "rise" if type_id.startswith("R") else "fall",
        "window": window,
        "period": period,
        "episodes": 50,
        "months": 14,
        "stocks": 12,
        "hits": 31,
        "chance": 0.62,
        "usual": 0.48,
        "edge": 0.14,
        "lo90": 0.05,
        "hi90": 0.25,
        "median_end": 0.12,
        "q25_end": 0.05,
        "q75_end": 0.20,
        "median_peak_hits": 0.15,
        "enough": True,
    }
    row.update(overrides)
    return row


def _verdict_row(type_id: str, status: str, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "type": type_id,
        "expects": "rise" if type_id.startswith("R") else "fall",
        "window": 20,
        "status": status,
        "qualifies": status != "not enough evidence",
        "passes": status == "passes",
        "build_chance": 0.62,
        "build_usual": 0.48,
        "check_chance": 0.60,
        "check_usual": 0.48,
        "check_lo90": 0.05,
        "shown": 0.56 if status == "passes" else None,
    }
    row.update(overrides)
    return row


# ---------------------------------------------------------------- test 1


def test_evidence_from_needs_a_type_that_passes() -> None:
    table = pl.DataFrame(
        [_count_row("R1", 20, "check"), _count_row("F1", 20, "check")],
    )
    verdict = pl.DataFrame(
        [
            _verdict_row("R1", "passes", shown=0.62),
            _verdict_row("F1", "fails check"),
        ],
    )
    assert evidence_from(table, verdict, "F1") is None
    assert evidence_from(table, verdict, "R5") is None        # no row at all

    ev = evidence_from(table, verdict, "R1")
    assert ev is not None
    assert ev.shown == pytest.approx(0.62)                    # the verdict's shown chance
    assert (ev.status, ev.window, ev.expects) == ("passes", 20, "rise")
    assert (ev.usual, ev.hits, ev.episodes, ev.months) == (0.48, 31, 50, 14)


def test_evidence_from_prefers_the_final_row_when_present() -> None:
    verdict = pl.DataFrame([_verdict_row("R1", "passes", shown=0.62)])
    check_only = pl.DataFrame([_count_row("R1", 20, "check")])
    ev = evidence_from(check_only, verdict, "R1")
    assert ev is not None and ev.hits == 31

    with_final = pl.DataFrame(
        [
            _count_row("R1", 20, "check"),
            _count_row("R1", 20, "final", hits=41, episodes=60, usual=0.50),
        ],
    )
    ev = evidence_from(with_final, verdict, "R1")
    assert ev is not None
    assert (ev.hits, ev.episodes, ev.usual) == (41, 60, 0.50)


def test_evidence_from_reads_the_verdicts_own_window() -> None:
    verdict = pl.DataFrame([_verdict_row("R1", "passes", window=60, shown=0.62)])
    table = pl.DataFrame(
        [
            _count_row("R1", 20, "check", hits=1),
            _count_row("R1", 60, "check", hits=2),
        ],
    )
    ev = evidence_from(table, verdict, "R1")
    assert ev is not None
    assert (ev.window, ev.hits) == (60, 2)


# ---------------------------------------------------------------- test 2


def test_action_thresholds_are_inclusive_at_60_and_55() -> None:
    assert action("fall", BUY_CHANCE, market="stocks") == "Don't buy. If you hold it, sell half."
    assert action("fall", 0.5999, market="stocks") == "Don't add."
    assert action("fall", WATCH_CHANCE, market="stocks") == "Don't add."
    assert action("fall", 0.5499, market="stocks") is None

    assert action("rise", BUY_CHANCE, market="stocks") == "Can buy: one slot (10% of your money)."
    assert action("rise", 0.5999, market="stocks") == "Watch."
    assert action("rise", WATCH_CHANCE, market="stocks") == "Watch."
    assert action("rise", 0.5499, market="stocks") is None


def test_action_in_tbills_turns_rises_into_watch_only_and_leaves_falls() -> None:
    assert action("rise", 0.62, market="tbills") == "Watch only."
    assert action("rise", 0.57, market="tbills") == "Watch only."
    assert action("rise", 0.50, market="tbills") is None
    assert action("fall", 0.62, market="tbills") == "Don't buy. If you hold it, sell half."
    assert action("fall", 0.57, market="tbills") == "Don't add."


# ---------------------------------------------------------------- test 3


def test_rise_card_lines_match_the_templates_exactly() -> None:
    card = make_card(
        _stock(),
        _evidence(),
        market="stocks",
        live_calls=12,
        live_hits=5,
    )
    assert card is not None
    assert card.target == pytest.approx(112.0)
    assert card.low == pytest.approx(105.0)
    assert card.high == pytest.approx(120.0)
    assert card.sell_target == pytest.approx(115.0)
    assert card.action == "Can buy: one slot (10% of your money)."
    assert card.lines == (
        "COMI — now 100.00",
        "Likely to rise toward 112.00 within 4 weeks "
        "(most past cases ended between 105.00 and 120.00).",
        "Chance: 62% (31 of 50 past cases, in 14 months). Usual for any stock: 48%.",
        "Why: Cheap and improving.",
        "What to do: Can buy: one slot (10% of your money). Sell half at 115.00.",
        "Cost to buy and sell ≈ 0.75% on 1,000 EGP. Easy to trade.",
        "New signal: history only, 12 live calls scored.",
    )


def test_reasons_become_also_lines_after_the_name() -> None:
    card = make_card(
        _stock(),
        _evidence(),
        market="stocks",
        live_calls=31,
        live_hits=19,
        reasons=("profit turned down", "insiders selling"),
    )
    assert card is not None
    assert card.lines[3:6] == (
        "Why: Cheap and improving.",
        "Also: profit turned down",
        "Also: insiders selling",
    )
    assert card.lines[-1] == "Live record: 19 of 31 calls came true."


def test_buy_card_is_hidden_when_the_order_is_two_percent_of_value_traded() -> None:
    assert MAX_SHARE_OF_VALUE_TRADED == 0.01
    hidden = make_card(
        _stock(order_egp=20_000.0),           # 2% of 1,000,000
        _evidence(),
        market="stocks",
        live_calls=12,
        live_hits=5,
    )
    assert hidden is None

    shown = make_card(
        _stock(order_egp=5_000.0),            # 0.5% of 1,000,000
        _evidence(),
        market="stocks",
        live_calls=12,
        live_hits=5,
    )
    assert shown is not None


def test_watch_card_survives_a_large_order() -> None:
    card = make_card(
        _stock(order_egp=50_000.0),
        _evidence(shown=0.57),
        market="stocks",
        live_calls=12,
        live_hits=5,
    )
    assert card is not None
    assert card.sell_target is None
    assert card.lines[4] == "What to do: Watch."
    assert card.lines[5] == (
        "Cost to buy and sell ≈ 0.75% on 50,000 EGP. Hard to trade: "
        "the order is large for this stock."
    )


def test_held_fall_card_starts_its_action_with_you_hold_it() -> None:
    card = make_card(
        _stock(held=True),
        _evidence(type_id="F1", expects="fall", shown=0.62, usual=0.48),
        market="stocks",
        live_calls=12,
        live_hits=5,
    )
    assert card is not None
    assert card.action.startswith("You hold it.")
    assert card.sell_target is None
    assert card.lines[1].startswith("Likely to fall toward 112.00 within 4 weeks")
    assert card.lines[3] == "Why: Expensive and weakening."
    assert card.lines[4] == (
        "What to do: You hold it. Sell half."
    )


def test_tbills_banner_and_no_buy() -> None:
    card = make_card(
        _stock(order_egp=50_000.0),
        _evidence(),
        market="tbills",
        live_calls=12,
        live_hits=5,
    )
    assert card is not None                    # not hidden: the action is not a buy
    assert card.action == "Watch only."
    assert card.sell_target is None
    assert card.lines[4] == "What to do: Watch only."
    assert card.lines[5] == "Market rule: stay in T-bills. No buys."


# ---------------------------------------------------------------- test 4


def test_cost_line_exact_strings() -> None:
    assert cost_line(_stock()) == (
        "Cost to buy and sell ≈ 0.75% on 1,000 EGP. Easy to trade."
    )
    assert cost_line(_stock(order_egp=10_000.0)) == (   # exactly 1% is still easy
        "Cost to buy and sell ≈ 0.75% on 10,000 EGP. Easy to trade."
    )
    assert cost_line(_stock(order_egp=10_001.0)) == (
        "Cost to buy and sell ≈ 0.75% on 10,001 EGP. Hard to trade: "
        "the order is large for this stock."
    )


def test_calibration_line_exact_strings() -> None:
    assert calibration_line(29, 20) == "New signal: history only, 29 live calls scored."
    assert calibration_line(0, 0) == "New signal: history only, 0 live calls scored."
    assert calibration_line(30, 18) == "Live record: 18 of 30 calls came true."


def test_no_signal_and_not_enough_exact_strings() -> None:
    assert no_signal("COMI") == "No clear signal. Nothing unusual in COMI today."
    assert not_enough(12) == "Not enough evidence: only 12 similar past cases (30 needed)."


# ---------------------------------------------------------------- test 5


def test_pick_refuses_a_conflict_and_takes_the_largest_edge() -> None:
    rise = _evidence(shown=0.62, usual=0.48)
    fall = _evidence(type_id="F1", expects="fall", shown=0.64, usual=0.50)
    assert pick(_stock(), [rise, fall]) is None

    weak_rise = _evidence(type_id="R2", shown=0.60, usual=0.48)
    best = pick(_stock(), [weak_rise, rise])
    assert best is not None and best.type_id == "R1"

    quiet = _evidence(type_id="R3", expects="rise", shown=0.50)
    assert pick(_stock(), [quiet, fall]) is fall      # the quiet rise is not a card at all
    assert pick(_stock(), [quiet]) is None


def test_pick_breaks_an_edge_tie_by_names_order() -> None:
    first = _evidence(type_id="R1", shown=0.62, usual=0.48)
    second = _evidence(type_id="R5", shown=0.64, usual=0.50)
    picked = pick(_stock(), [second, first])
    assert picked is not None and picked.type_id == "R1"


def test_names_cover_the_thirteen_registered_types() -> None:
    assert list(NAMES) == [
        "R1", "R2", "R3", "R4", "R5",
        "F1", "F2", "F3", "F4", "F5",
        "D1", "D2", "U1",
    ]
    assert NAMES["F4"] == "Cheap but collapsing"
    assert NAMES["D1"] == "Bullish RSI divergence"


def test_card_is_frozen() -> None:
    card = make_card(_stock(), _evidence(), market="stocks", live_calls=12, live_hits=5)
    assert isinstance(card, Card)
    with pytest.raises(Exception):
        card.shown = 0.99                     # type: ignore[misc]
