"""The Atlas/AIFI filing, as a reference set of observations.

Source: ``344385_1.pdf`` — Atlas for Investment & Food Industries, separate
financial statements for the six months ended 2026-06-30, with a limited
review report dated 2026-09-19. sha256
``7ee008bab6d2418e3f7210f614a73332a5abe50fd013f6d3b954ef6c7e57ec8c``.

**SYNTHETIC — not company data; mirrors the EGX filing layout observed
2026-09-21.** The values in ``_FIGURES`` are deterministic stand-ins, not the
company's reported figures (EGX's terms forbid reproducing them). They keep
what the tests rely on: the same six fields and statements, the same printed
pages, whole-pound units (``unit_scale`` 1), the standalone basis, the sign
convention (cost of sales negative), the 2026-H1 period, and the cross-foot
Revenue + Cost of sales = Gross Profit. The other synthetic figures in
``docs/EGX_FINANCIAL_PDF_TEST.md`` are the same set.

The original figures were read by eye from a scan. The document is a Canon
iR-ADV photocopy with no text layer; OCR recovered the Arabic labels and none
of the Arabic-Indic numerals (0 of 12 figures). They were corroborated by five
internal cross-foots and by matching the net-profit figure in EGX's own
disclosure feed, but their extraction method was ``visual`` and their
confidence therefore not 1.0. The originals stay in the operator's gitignored
evidence store.

**They live in a fixture, not in the provider.** A reference value hard-coded
into production code becomes an assertion about every company. This set
describes exactly one filing.

Unlike Mubasher, this source *does* state its units: whole Egyptian pounds,
printed on every column header, so ``unit_scale`` is 1 rather than null. It
also states its consolidation basis — ``القوائم المالية المستقلة``, standalone.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from egxdata.providers.financials import (
    ConsolidationBasis,
    FinancialObservation,
    PeriodType,
    ValuePresence,
)

FILING_SHA256 = "7ee008bab6d2418e3f7210f614a73332a5abe50fd013f6d3b954ef6c7e57ec8c"
FILING_REFERENCE = "egx_data/raw/financial_statements/344385_1.pdf"
SOURCE_NAME = "egx_filing"

#: 2026-06-30, the six months then ended.
PERIOD_END = date(2026, 6, 30)
PERIOD_START = date(2026, 1, 1)
PERIOD_YEAR = "2026"
PERIOD_LABEL = "Six months ended 30 June 2026"

_READ_AT = datetime(2026, 9, 21, 23, 15, tzinfo=timezone.utc)

#: (field label, statement, value, printed page of the PDF)
#: SYNTHETIC values — not company data; see the module docstring.
_FIGURES: tuple[tuple[str, str, float, int], ...] = (
    ("Revenue", "Income Statement", 4_812_450.0, 5),
    ("Cost of sales", "Income Statement", -3_027_450.0, 5),
    ("Gross Profit", "Income Statement", 1_785_000.0, 5),
    ("Net Income or Loss", "Income Statement", 134_555.0, 5),
    ("EPS", "Income Statement", 0.0001, 5),
    ("Total Assets", "Balance Sheet", 195_920_188.0, 4),
)


def observations() -> list[FinancialObservation]:
    """The filing's figures as reference observations."""
    return [
        FinancialObservation(
            canonical_symbol="AIFI",
            isin="EGS071L1C018",
            provider=SOURCE_NAME,
            provider_symbol="AIFI",
            provider_security_id=FILING_SHA256[:16],
            period_label=PERIOD_LABEL,
            period_year=PERIOD_YEAR,
            period_type=PeriodType.QUARTER_END,
            period_end=PERIOD_END,
            period_start=PERIOD_START,
            period_bounds_note="stated on the statement header, not derived",
            statement_type=statement,
            field_label=label,
            value=value,
            presence=ValuePresence.REPORTED,
            consolidation=ConsolidationBasis.STANDALONE,
            currency="EGP",
            unit_scale=1,
            unit_scale_reason="the filing prints 'جنيه مصري' per column; whole pounds, no scaling",
            source_url="https://www.egx.com.eg/downloads/Bulletins/344385_1.pdf",
            source_reference=f"printed page {page}",
            retrieved_at=_READ_AT,
            ingestion_run_id="fixture",
            raw_record_reference=FILING_REFERENCE,
        )
        for label, statement, value, page in _FIGURES
    ]


def by_label() -> dict[str, FinancialObservation]:
    return {o.field_label: o for o in observations()}
