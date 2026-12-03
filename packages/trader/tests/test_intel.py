"""The intelligence agent's deterministic core (trader.intel) — SYNTHETIC panels (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from trader.intel import explain, movers, precursors, themes

D = [date(2026, 11, 1) + timedelta(days=k) for k in range(25)]
DAY = D[-1]
SECTORS = {"A": "Banks", "B": "Banks", "C": "Banks", "D": "Banks", "E": "Food"}
TICKERS = {k: f"T{k}" for k in SECTORS}


def panel(last: dict[str, float], volume: float = 100.0, spike: dict[str, float] | None = None) -> dict:
    """Every stock flat at 10 until the last session, which closes at ``last`` (default 10)."""
    out: dict = {}
    for isin in SECTORS:
        s = {d: (10.0, volume) for d in D[:-1]}
        s[DAY] = (last.get(isin, 10.0), (spike or {}).get(isin, volume))
        out[isin] = s
    return out


def flat_market(final: float = 100.0) -> dict[date, float]:
    return {**{d: 100.0 for d in D[:-1]}, DAY: final}


def test_the_largest_moves_come_first() -> None:
    p = panel({"A": 11.0, "E": 8.0, "B": 10.2})
    assert [i for i, _ in movers(p, DAY, n=2)] == ["E", "A"]


def test_a_market_wide_move_is_called_market_wide() -> None:
    e = explain("E", DAY, panel({"E": 10.6}), tickers=TICKERS, sectors=SECTORS, market=flat_market(105.0))
    assert e.kind == "market-wide" and e.strongest == "indirect"


def test_a_sector_move_is_called_sector_wide() -> None:
    p = panel({"A": 10.8, "B": 10.7, "C": 10.9, "D": 10.8})
    e = explain("A", DAY, p, tickers=TICKERS, sectors=SECTORS, market=flat_market())
    assert e.kind == "sector-wide" and e.sector_median == pytest.approx(0.08) and e.peers == 3


def test_a_disclosure_before_the_close_is_direct_and_one_after_is_not_a_cause() -> None:
    news = [{"isin": "A", "published": f"{DAY}T11:05:00+02:00", "title": "board approves a buyback"},
            {"isin": "A", "published": f"{DAY}T16:40:00+02:00", "title": "results for the year"},
            {"isin": "B", "published": f"{DAY}T10:00:00+02:00", "title": "another company"}]
    e = explain("A", DAY, panel({"A": 11.5}), tickers=TICKERS, sectors=SECTORS, market=flat_market(),
                disclosures=news)
    tiers = {x.text: x.tier for x in e.evidence}
    assert e.kind == "company-specific" and e.strongest == "direct"
    assert tiers["board approves a buyback"] == "direct" and tiers["results for the year"] == "after"
    assert "another company" not in tiers


def test_nothing_found_is_said_plainly() -> None:
    e = explain("A", DAY, panel({"A": 11.5}), tickers=TICKERS, sectors=SECTORS, market=flat_market())
    assert e.strongest == "none" and any("nothing OMIE holds explains" in x.text for x in e.evidence)


def test_a_corporate_action_is_mechanical_not_a_move() -> None:
    shares = {"A": {D[-2]: 1e6, DAY: 2e6}}
    e = explain("A", DAY, panel({"A": 5.0}), tickers=TICKERS, sectors=SECTORS, market=flat_market(),
                listed_shares=shares)
    assert e.kind == "mechanical" and e.strongest == "mechanical"
    q = explain("A", DAY, panel({"A": 5.0}), tickers=TICKERS, sectors=SECTORS, market=flat_market(),
                quarantined={"A": {DAY}})
    assert q.kind == "mechanical"
    x = explain("A", DAY, panel({"A": 5.0}), tickers=TICKERS, sectors=SECTORS, market=flat_market(),
                actions={"A": {DAY: "2-for-1 split"}})
    assert x.kind == "mechanical" and "2-for-1 split" in x.evidence[0].text
    limit = explain("A", DAY, panel({"A": 1.0}), tickers=TICKERS, sectors=SECTORS, market=flat_market())
    assert limit.kind == "mechanical" and "beyond EGX's 20% daily limit" in limit.evidence[0].text
    capped = explain("A", DAY, panel({"A": 12.0}), tickers=TICKERS, sectors=SECTORS, market=flat_market())
    assert capped.kind == "company-specific", "a +20% limit-up day is ordinary trading"


def test_volume_ratio_and_too_few_peers() -> None:
    e = explain("E", DAY, panel({"E": 11.0}, spike={"E": 500.0}), tickers=TICKERS, sectors=SECTORS,
                market=flat_market())
    assert e.volume_ratio == pytest.approx(5.0) and e.sector_median is None and e.peers == 0


def test_no_return_held_is_refused() -> None:
    with pytest.raises(ValueError):
        explain("Z", DAY, panel({}), tickers=TICKERS, sectors=SECTORS, market=flat_market())


def test_history_describes_similar_past_moves_without_using_the_future() -> None:
    days = [date(2020, 1, 1) + timedelta(days=k) for k in range(400)]
    close = [10.0] * 400
    close[100] = 11.0                      # a +10% day, then flat at 11
    for k in range(101, 400):
        close[k] = 11.0
    hist = list(zip(days, close))
    e = explain("A", DAY, panel({"A": 11.0}), tickers=TICKERS, sectors=SECTORS, market=flat_market(),
                history=hist)
    assert e.history["similar"] == 1 and e.history["after_median"] == pytest.approx(0.0)


def test_precursors_measure_lift_against_every_session() -> None:
    days = [date(2020, 1, 1) + timedelta(days=k) for k in range(300)]
    close = [10.0 + 0.01 * (k % 2) for k in range(300)]
    volume = [100.0] * 300
    for k in (150, 250):                   # a volume spike three sessions before each large jump
        volume[k - 3] = 1000.0
        close[k] = close[k - 1] * 1.2
        for j in range(k + 1, 300):
            close[j] = close[k] + 0.01 * (j % 2)
    [vol, *_] = precursors([("A", days, close, volume)])
    assert vol.moves >= 2 and vol.with_feature >= 2 and vol.lift is not None and vol.lift > 5


def test_a_topic_shared_by_several_movers_is_a_theme() -> None:
    news = [{"isin": i, "published": f"{D[-3]}T15:00:00+02:00",
             "title": f"Release from {TICKERS[i]} Co. Regarding the Company's Natural Gas Supplies"} for i in "ABE"]
    news.append({"isin": "C", "published": f"{D[-3]}T15:00:00+02:00", "title": "TC reports 6 months results"})
    p = panel({"A": 12.0, "B": 11.8, "E": 12.0, "C": 11.0})
    ex = [explain(i, DAY, p, tickers=TICKERS, sectors=SECTORS, market=flat_market(), disclosures=news) for i in "ABEC"]
    [(phrase, tickers)] = themes(ex)
    assert phrase == "natural gas supplies" and tickers == ["TA", "TB", "TE"]
