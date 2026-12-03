"""OMIE core: the Evidence schema and the bitemporal registry (Phase 1)."""

from core.domain import (
    Bar,
    CorporateAction,
    CorporateActionType,
    ExperimentRun,
    FinancialStatement,
    MacroObservation,
    StructuralBreak,
    UniverseMembership,
)
from core.interpretation import DivergenceReading, read_divergence
from core.store import BitemporalStore
from core.types import Currency, EntityRef, Evidence, Interval, SourceRef, UnitKind
from core.valuation import DriverAttribution, EstimationSample, ValuationModel, ValuationResult

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "Bar",
    "BitemporalStore",
    "CorporateAction",
    "CorporateActionType",
    "Currency",
    "DivergenceReading",
    "DriverAttribution",
    "EntityRef",
    "EstimationSample",
    "Evidence",
    "ExperimentRun",
    "FinancialStatement",
    "Interval",
    "MacroObservation",
    "SourceRef",
    "StructuralBreak",
    "UnitKind",
    "UniverseMembership",
    "ValuationModel",
    "ValuationResult",
    "read_divergence",
]
