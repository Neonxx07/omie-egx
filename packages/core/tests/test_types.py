import dataclasses
from datetime import date

import pytest

from core.types import Currency, EntityRef, Evidence, Interval, SourceRef, UnitKind


def test_evidence_is_frozen() -> None:
    evidence = Evidence(
        asof=date(2025, 6, 1),
        entity=EntityRef(ticker="COMI", venue="EGX"),
        engine="event_study",
        model_id="market_model_v0",
        value=0.031,
        uncertainty=Interval(lower=0.01, upper=0.05),
        unit_kind=UnitKind.RETURN,
        numeraire=Currency.EGP,
        provenance=[SourceRef(description="fixture bar data")],
        assumptions={"estimation_window": "t-250..t-31"},
        n_observations=42,
    )

    with pytest.raises(dataclasses.FrozenInstanceError):
        evidence.value = 0.5  # type: ignore[misc]


def test_evidence_n_observations_is_explicit_not_hidden() -> None:
    thin = Evidence(
        asof=date(2025, 6, 1),
        entity=EntityRef(ticker="EAST", venue="EGX"),
        engine="event_study",
        model_id="market_model_v0",
        value=0.031,
        uncertainty=Interval(lower=-0.02, upper=0.09),
        unit_kind=UnitKind.RETURN,
        numeraire=Currency.EGP,
        provenance=[],
        assumptions={},
        n_observations=12,
    )
    robust = dataclasses.replace(thin, n_observations=400)

    assert thin.n_observations == 12
    assert robust.n_observations == 400


def test_interval_rejects_inverted_bounds() -> None:
    with pytest.raises(ValueError):
        Interval(lower=0.5, upper=0.1)


@pytest.mark.parametrize("unit_kind", [UnitKind.MONETARY, UnitKind.RETURN])
def test_evidence_requires_numeraire_for_monetary_and_return_kinds(unit_kind: UnitKind) -> None:
    with pytest.raises(ValueError):
        Evidence(
            asof=date(2025, 6, 1),
            entity=EntityRef(ticker="COMI", venue="EGX"),
            engine="event_study",
            model_id="market_model_v0",
            value=1.0,
            uncertainty=Interval(lower=0.0, upper=2.0),
            unit_kind=unit_kind,
            numeraire=None,
            provenance=[],
            assumptions={},
            n_observations=10,
        )


def test_evidence_dimensionless_may_omit_numeraire() -> None:
    divergence_score = Evidence(
        asof=date(2025, 6, 1),
        entity=EntityRef(ticker="COMI", venue="EGX"),
        engine="divergence",
        model_id="divergence_v0",
        value=1.8,
        uncertainty=Interval(lower=1.2, upper=2.4),
        unit_kind=UnitKind.DIMENSIONLESS,
        numeraire=None,
        provenance=[],
        assumptions={},
        n_observations=None,
    )

    assert divergence_score.numeraire is None
