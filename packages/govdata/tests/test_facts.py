"""Converting a parsed report into stored, citable facts.

Fixture data: SYNTHETIC — not market data; mirrors the layout of the EGX
Daily Report of 2026-08-24. Names, dates, page numbers and the issue
timestamp are identifiers and provenance, kept as printed; every price,
volume, value, trade count, share count, capitalisation, index level and
yield is invented (market cap = close x listed shares, as in the report).
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

import pytest

from core.store import BitemporalStore

from govdata.facts import STOCK_FIELDS, coverage, facts_from_report, index_facts, stock_facts
from govdata.parsers.egx_daily import (
    DailyReport,
    IndexQuote,
    ReportProvenance,
    StockRow,
    TurnoverCheck,
)


def provenance() -> ReportProvenance:
    return ReportProvenance(
        source_path="/tmp/report.pdf",
        sha256="d" * 64,
        trading_date=date(2026, 8, 24),
        issued_at=datetime(2026, 8, 24, 15, 6, 22),
        pdf_pages=57,
    )


def stock(**overrides: object) -> StockRow:
    base: dict[str, object] = dict(
        page=16, page_label="Page 13", market="MAIN", rank=3, name="CIB", currency="EGP",
        open=101.25, high=102.4, low=100.9, high_52w=118.73, low_52w=77.6,
        close=101.87, change_pct=0.61, value_traded=250_762_516.0,
        volume_traded=2_468_135.0, trades=2_744.0, listed_shares=2_617_450_300.0,
        market_cap=266_639_662_061.0, paid_capital=None, trailing_pe=6.12,
        sector_pe=5.48, dividend_yield=4.42, net_profit=None, net_profit_date=None,
    )
    base.update(overrides)
    return StockRow(**base)  # type: ignore[arg-type]


def report(passed: bool = True, stocks: list[StockRow] | None = None) -> DailyReport:
    return DailyReport(
        provenance=provenance(),
        indices=[
            IndexQuote(page=2, page_label="Page 1", name="EGX30 (EGP)",
                       open=41_872.15, high=42_018.40, low=41_705.92,
                       close=41_733.58, change_pct=-0.27)
        ],
        stocks=stocks if stocks is not None else [stock()],
        turnover_check=TurnoverCheck(
            parsed_total=1.0, stated_total=1.0, relative_error=0.0,
            passed=passed, note="ok" if passed else "mismatch",
        ),
    )


# ---- provenance --------------------------------------------------------


def test_every_fact_carries_the_page_it_was_read_from() -> None:
    facts = facts_from_report(report())

    assert all(f.page > 0 for f in facts)
    index = next(f for f in facts if f.label.startswith("EGX30"))
    assert (index.page, index.page_label) == (2, "Page 1")
    close = next(f for f in facts if f.label == "CIB close")
    assert (close.page, close.page_label) == (16, "Page 13")


def test_the_three_dates_are_distinct_and_correctly_assigned() -> None:
    """effective = the day described; knowledge = when the report was issued,
    not when we downloaded it; retrieval = ours."""
    from datetime import timezone

    fact = facts_from_report(report())[0]

    assert fact.effective_date == date(2026, 8, 24)
    assert fact.knowledge_date == datetime(2026, 8, 24, 12, 6, 22, tzinfo=timezone.utc)
    assert fact.retrieval_date > fact.knowledge_date


def test_the_reports_printed_time_is_read_as_cairo_local_not_utc() -> None:
    """The report prints "Issued at ... 15:06:22" with no timezone. Egypt was
    on UTC+3 that August. Reading it as UTC would place every fact three hours
    before it existed -- the direction that manufactures look-ahead."""
    from datetime import timezone

    from govdata.facts import to_utc

    assert to_utc(datetime(2026, 8, 24, 15, 6, 22)) == datetime(
        2026, 8, 24, 12, 6, 22, tzinfo=timezone.utc
    )
    # January: Egypt is on UTC+2, so the same clock time is a different instant.
    assert to_utc(datetime(2026, 1, 15, 15, 0, 0)) == datetime(
        2026, 1, 15, 13, 0, 0, tzinfo=timezone.utc
    )


def test_an_already_aware_timestamp_is_not_shifted_twice() -> None:
    from datetime import timezone

    from govdata.facts import to_utc

    aware = datetime(2026, 8, 24, 12, 6, 22, tzinfo=timezone.utc)

    assert to_utc(aware) == aware


def test_a_fact_is_citable_back_to_document_and_page() -> None:
    fact = next(f for f in facts_from_report(report()) if f.label == "CIB close")
    citation = fact.citation()

    assert "p.16" in citation and "printed Page 13" in citation
    assert "sha256:dddddddddddd" in citation
    assert "101.87" in citation


# ---- what becomes a fact, and what does not ---------------------------


def test_a_missing_value_produces_no_fact_rather_than_a_zero() -> None:
    """"The report stated no dividend yield" and "we recorded zero" are
    different claims, and only one of them is true."""
    with_dy = stock_facts(report())
    without = stock_facts(report(stocks=[stock(dividend_yield=None)]))

    assert any(f.label == "CIB dividend yield" for f in with_dy)
    assert not any(f.label == "CIB dividend yield" for f in without)
    assert len(without) == len(with_dy) - 1


def test_index_levels_are_points_not_a_currency() -> None:
    """Labelling an index level EGP invites somebody to sum it with a market
    capitalisation."""
    fact = index_facts(report())[0]

    assert fact.unit == "points"
    assert fact.value == 41_733.58


def test_a_usd_quoted_security_keeps_its_own_currency() -> None:
    facts = stock_facts(report(stocks=[stock(currency="USD")]))
    close = next(f for f in facts if f.label == "CIB close")

    assert close.unit == "USD"
    assert "currency=USD" in (close.note or "")


def test_share_counts_are_not_labelled_as_money() -> None:
    facts = {f.label: f.unit for f in stock_facts(report())}

    assert facts["CIB volume traded"] == "shares"
    assert facts["CIB listed shares"] == "shares"
    assert facts["CIB market capitalisation"] == "EGP"
    assert facts["CIB trailing P/E"] == "ratio"


def test_presentational_columns_are_not_stored_as_facts() -> None:
    """Rank and "% of total" are artifacts of the report's layout, not
    findings a research engine would cite."""
    stored = {field for field, _label, _unit in STOCK_FIELDS}

    assert "rank" not in stored
    assert "change_pct" not in stored


# ---- the refusal -------------------------------------------------------


def test_a_report_that_failed_its_own_reconciliation_is_not_converted() -> None:
    """A parse that fails its own check is not evidence. Letting it through
    would put numbers in the store the parser does not stand behind."""
    with pytest.raises(ValueError, match="did not\\s+pass"):
        facts_from_report(report(passed=False))


def test_a_report_with_no_turnover_check_is_also_refused() -> None:
    unchecked = report()
    unchecked.turnover_check = None

    with pytest.raises(ValueError, match="no turnover check"):
        facts_from_report(unchecked)


# ---- confidence --------------------------------------------------------


def test_table_extraction_is_full_confidence_and_says_how_it_was_read() -> None:
    fact = facts_from_report(report())[0]

    assert fact.confidence == 1.0
    assert fact.extraction_method == "table"


# ---- store round trip --------------------------------------------------


def test_facts_reach_the_store_and_obey_asof() -> None:
    store = BitemporalStore()
    store.seed_facts(facts_from_report(report()))

    assert store.facts_asof(asof=datetime(2026, 8, 24, 15, 0)) == []
    stored = store.facts_asof(asof=datetime(2026, 8, 24, 15, 30))
    assert len(stored) == 1 + len([f for f in stock_facts(report())])
    assert all(f.page > 0 for f in stored)


def test_coverage_reports_what_a_batch_actually_contains() -> None:
    summary = coverage(facts_from_report(report()))

    assert summary.documents == 1
    assert summary.first_effective_date == date(2026, 8, 24)
    assert summary.min_confidence == 1.0
    assert summary.to_json()["first_effective_date"] == "2026-08-24"


# ---- the operator's own copy of the document ---------------------------
#
# Neither the PDF nor figures read from it are committed (EGX's terms
# prohibit redistribution). Exact values come from a local, git-ignored JSON
# file under egx_data/; see test_egx_daily_parser.py for its keys.

REAL_PDF = os.environ.get(
    "EGX_DAILY_PDF", str(Path.home() / "Downloads" / "DiscDoc_ID1022_24-Aug-2026_ENG.pdf")
)
REAL_EXPECTED = os.environ.get(
    "EGX_DAILY_EXPECTED",
    str(
        Path(__file__).resolve().parents[3]
        / "egx_data" / "expected" / "egx_daily_2026-08-24.json"
    ),
)


@pytest.mark.skipif(not Path(REAL_PDF).exists(), reason="EGX daily report PDF not present")
def test_the_real_report_yields_facts_that_all_trace_to_a_page() -> None:
    from govdata.parsers.egx_daily import parse_daily_report

    parsed = parse_daily_report(REAL_PDF)
    facts = facts_from_report(parsed)

    assert len(facts) > 1_000
    assert all(f.page > 0 and f.document_sha256 for f in facts)
    assert all(f.unit for f in facts), "a number without its unit is not a fact"
    egx30 = next(f for f in facts if f.label == "EGX30 (EGP) close")
    quote = next(q for q in parsed.indices if q.name == "EGX30 (EGP)")
    assert egx30.value == quote.close, "the fact carries the parsed level unchanged"
    assert egx30.unit == "points"
    assert egx30.page_label == "Page 1"


@pytest.mark.skipif(
    not (Path(REAL_PDF).exists() and Path(REAL_EXPECTED).exists()),
    reason="EGX daily report PDF or the operator's local expected values not present",
)
def test_the_real_report_index_fact_matches_the_operators_recorded_value() -> None:
    from govdata.parsers.egx_daily import parse_daily_report

    expected = json.loads(Path(REAL_EXPECTED).read_text(encoding="utf-8"))
    facts = facts_from_report(parse_daily_report(REAL_PDF))

    egx30 = next(f for f in facts if f.label == "EGX30 (EGP) close")
    assert egx30.value == expected["egx30_close"]
    assert egx30.page_label == "Page 1"
