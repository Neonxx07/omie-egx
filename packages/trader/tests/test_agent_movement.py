"""The Movement agent files intel's explanations as findings -- SYNTHETIC explanations."""

from __future__ import annotations

from datetime import date

from trader.agents.movement import CHECK, movement_findings
from trader.findings import finding_id
from trader.intel import Evidence, Explanation

DAY = date(2026, 7, 1)


def _e(kind: str, *evidence: Evidence, ticker: str = "AAAA") -> Explanation:
    return Explanation(ticker, "EGS0" + ticker, DAY, 0.08, 2.0, 0.001, "Banks", None, 2, kind, list(evidence))


def test_mechanical_moves_are_not_filed() -> None:
    assert movement_findings([_e("mechanical", Evidence("mechanical", "split", "OMIE"))]) == []


def test_direct_evidence_is_named_and_known_on_the_session() -> None:
    [f] = movement_findings([_e("company-specific", Evidence("direct", "Board approves a sale", "EGX disclosure"),
                                Evidence("after", "late release", "EGX disclosure"))])
    assert f.evidence_tier == "direct" and f.kind == "movement" and f.check == CHECK
    assert "Board approves a sale" in f.claim and "late release" not in f.claim     # after the close is never a cause
    assert f.period_to == f.known_at == DAY
    assert f.figures == {"return": 0.08, "egx30_return": 0.001, "volume_ratio": 2.0}   # missing figures left out


def test_unexplained_moves_say_so_and_one_finding_per_stock_and_day() -> None:
    a = movement_findings([_e("company-specific", Evidence("none", "nothing", "OMIE"))])
    b = movement_findings([_e("market-wide", Evidence("indirect", "EGX 30 +6% the same session", "EGX index"))])
    assert a[0].evidence_tier == "none" and "nothing OMIE holds explains it" in a[0].claim
    assert b[0].evidence_tier == "indirect" and finding_id(a[0]) == finding_id(b[0])   # a re-run updates


def test_a_filing_found_through_esthmr_is_marked_in_the_source() -> None:
    [f] = movement_findings([_e("company-specific", Evidence("direct", "Results [EGX filing via ESTHMR, date only]",
                                                             "EGX disclosure"))])
    assert "via ESTHMR" in f.source
