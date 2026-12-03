"""OMIE asset catalogue and research-view composition (Phase 5).

No engines, no research logic — only the mapping from an asset to the page
that describes it, including the honest empty state for assets whose engines
do not exist yet.
"""

from research.catalog import (
    open_store,
    AssetDescriptor,
    build_asset_view,
    find_asset,
    list_assets,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AssetDescriptor",
    "build_asset_view",
    "find_asset",
    "list_assets",
]
