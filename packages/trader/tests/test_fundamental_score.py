"""Fundamental scores on made-up companies: missing data never helps, exclusions, groups, reasons."""

from __future__ import annotations

from dataclasses import replace

from trader.fundamental_score import Company, Scored, score_companies

BASE = Company(isin="A", ticker="AAA", sector="Industrials", months_old=6, market_cap=1000.0, total_assets=2000.0,
               median_value_traded=5e6, net_income=100.0, equity=500.0, revenue=1000.0, cfo=120.0, capex=-20.0,
               cash=50.0, debt=100.0, ebit=150.0, ebitda=180.0, gross_profit=300.0, finance_cost=-10.0,
               current_assets=400.0, current_liabilities=200.0, prior_net_income=90.0, prior_revenue=900.0,
               prior_shares=10.0, shares=10.0, profitable_years=5, years_held=5)


def _by(rows: list[Scored], isin: str) -> Scored:
    return next(r for r in rows if r.isin == isin)


def test_a_missing_figure_never_scores_better_than_the_worst_present_one() -> None:
    worse = replace(BASE, isin="B", ticker="BBB", cfo=10.0)                 # weakest free cash flow
    gone = replace(BASE, isin="C", ticker="CCC", cfo=None)                  # no cash-flow figure at all
    rows = score_companies([BASE, worse, gone])
    assert _by(rows, "C").metrics["fcf_yield"] is None
    c, b = _by(rows, "C"), _by(rows, "B")
    assert c.value is not None and b.value is not None and c.value <= b.value
    assert c.confidence is not None and b.confidence is not None and c.confidence < b.confidence


def test_losses_illiquidity_and_heavy_debt_are_excluded_with_the_reason() -> None:
    rows = score_companies([BASE,
                            replace(BASE, isin="L", ticker="LOS", net_income=-5.0),
                            replace(BASE, isin="T", ticker="THN", median_value_traded=2e5),
                            replace(BASE, isin="D", ticker="DBT", debt=1000.0, finance_cost=-120.0)])
    assert _by(rows, "A").status == "ranked" and _by(rows, "A").rank == 1
    assert "loss" in _by(rows, "L").reasons[0]
    assert any("EGP 1m" in r for r in _by(rows, "T").reasons)
    assert any("interest cover" in r for r in _by(rows, "D").reasons) and any("net debt" in r for r in _by(rows, "D").reasons)


def test_banks_are_ranked_among_banks_without_debt_or_cash_flow_metrics() -> None:
    bank = replace(BASE, isin="K", ticker="BNK", sector="Banks", debt=None, cash=None, cfo=None, capex=None,
                   ebit=None, ebitda=None, gross_profit=None, finance_cost=None, current_assets=None,
                   current_liabilities=None)
    rows = score_companies([BASE, bank, replace(bank, isin="K2", ticker="BN2", net_income=50.0)])
    k = _by(rows, "K")
    assert k.group == "bank" and "fcf_yield" not in k.metrics and "interest_cover" not in k.metrics
    assert k.safety is not None  # equity/assets
    k2 = _by(rows, "K2").overall
    assert k.status == "ranked" and k.overall is not None and k2 is not None and k.overall > k2
    assert any(r.startswith("strong:") for r in k.reasons)


def test_figures_that_disagree_with_egx_or_cannot_be_real_are_excluded_as_data_checks() -> None:
    rows = score_companies([BASE,
                            replace(BASE, isin="P", ticker="PEX", exchange_pe=40.0),     # ours 10% vs EGX 2.5%
                            replace(BASE, isin="M", ticker="MRG", ebit=3000.0, ebitda=3100.0)])
    assert _by(rows, "A").status == "ranked"
    assert any("disagrees with EGX's P/E" in r for r in _by(rows, "P").reasons)
    assert any("operating margin" in r and "not plausible" in r for r in _by(rows, "M").reasons)
