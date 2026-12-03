"""Dataset invariants, enforced loudly.

Validation here **fails the run**. A dataset that violates an invariant is
not written, and the error names the rows. Silently dropping bad rows would
make a shrinking dataset look like a healthy one, which is the failure mode
`core.ingestion.CompletenessLedger` was built to catch elsewhere in this
project.
"""

from warehouse.validation.index_schemas import (
    INDEX_DAILY_SCHEMA,
    validate_index_daily,
)
from warehouse.validation.price_schemas import (
    DAILY_PRICES_SCHEMA,
    validate_daily_prices,
)

__all__ = [
    "INDEX_DAILY_SCHEMA",
    "validate_index_daily",
    "DAILY_PRICES_SCHEMA",
    "validate_daily_prices",
]
