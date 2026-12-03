"""Multiple-testing correction (Phase 4c).

Not a research engine: it produces no estimate of its own. It reads the
experiment log and reports how much of an apparent result is explained by
how hard someone looked.
"""

from inference.assessment import (
    CONVENTIONAL_T_HURDLE,
    HLZ_T_HURDLE,
    HurdleResult,
    SignificanceAssessment,
    apply_hlz_hurdle,
    assess_significance,
)
from inference.deflated_sharpe import (
    DeflatedSharpeResult,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    sharpe_ratio,
)
from inference.pbo import PBOResult, probability_of_backtest_overfitting

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "CONVENTIONAL_T_HURDLE",
    "DeflatedSharpeResult",
    "HLZ_T_HURDLE",
    "HurdleResult",
    "PBOResult",
    "SignificanceAssessment",
    "apply_hlz_hurdle",
    "assess_significance",
    "deflated_sharpe_ratio",
    "expected_max_sharpe",
    "probability_of_backtest_overfitting",
    "sharpe_ratio",
]
