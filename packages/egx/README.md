# omie-egx

EGX market data acquisition — Phase 4a.

Scraping `egx.com.eg` is **prohibited** by its own terms
([`docs/data-sources/egx.md`](../../docs/data-sources/egx.md)). Prices come
from EODHD, a licensed vendor, using **your own** subscription:
credentials resolve from the OS keyring, then `EODHD_API_KEY`, then an
interactive prompt. No key is stored in this repository.

EODHD permits subscribers to store and analyse data locally but forbids
redistributing or displaying it — so this package ships code that acquires
data, never data. See
[`docs/data-sources/eodhd.md`](../../docs/data-sources/eodhd.md).

The importable module is `egxdata`, not `egx`: an unrelated `egx` package
exists on PyPI and claiming that name would collide with it.
