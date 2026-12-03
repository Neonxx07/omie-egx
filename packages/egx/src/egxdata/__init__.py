"""OMIE EGX market data acquisition (Phase 4a).

Scraping ``egx.com.eg`` is prohibited by its terms; EGX prices come from a
licensed vendor. See ``docs/data-sources/egx.md`` and
``docs/data-sources/eodhd.md``.
"""

from egxdata.calendar import EGX_TRADING_WEEKDAYS, is_trading_day, non_trading_days

__version__ = "0.1.0"

__all__ = ["__version__", "EGX_TRADING_WEEKDAYS", "is_trading_day", "non_trading_days"]
