"""Page arithmetic, because EGX's own pagination metadata is wrong.

The EGX BFF returns `totalCount`, `totalPages` and `hasNextPage`. Only the
first is trustworthy.

Measured on `index-since-inception` for CASE30, page size 100:

    totalCount      6997      correct
    totalPages        69      wrong -- 6997/100 needs 70 pages
    hasNextPage    False      wrong on page 1

69 pages at 100 rows is 6900 rows. A collector trusting `totalPages` stops 97
rows short, and — because the missing rows are the *tail* — loses the most
recent month. Worse, it stops with no error: the run looks complete.

So the rule is to derive the page count from `totalCount`, which is what
`page_count` does, and to treat `totalPages` and `hasNextPage` as untrusted
inputs worth *comparing against* rather than following.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil


def page_count(total_count: int, page_size: int) -> int:
    """Pages needed to retrieve ``total_count`` rows.

    ``ceil(total/size)``. The whole point is the final partial page: 6997 rows
    at 100 per page is 70 pages, the last holding 97 rows, and integer
    division silently gives 69.
    """
    if page_size <= 0:
        raise ValueError(f"page_size must be positive, got {page_size!r}")
    if total_count < 0:
        raise ValueError(f"total_count cannot be negative, got {total_count!r}")
    return ceil(total_count / page_size)


def last_page_size(total_count: int, page_size: int) -> int:
    """Rows on the final page; equals ``page_size`` when it divides evenly."""
    if total_count == 0:
        return 0
    remainder = total_count % page_size
    return remainder or page_size


@dataclass(frozen=True)
class PaginationPlan:
    """What to request, and how far the provider's own metadata was off."""

    total_count: int
    page_size: int
    reported_total_pages: int | None = None
    reported_has_next_page: bool | None = None

    @property
    def pages(self) -> int:
        return page_count(self.total_count, self.page_size)

    @property
    def page_numbers(self) -> tuple[int, ...]:
        """1-based, as the BFF expects in the POST body."""
        return tuple(range(1, self.pages + 1))

    @property
    def final_page_rows(self) -> int:
        return last_page_size(self.total_count, self.page_size)

    @property
    def reported_is_wrong(self) -> bool:
        return (
            self.reported_total_pages is not None
            and self.reported_total_pages != self.pages
        )

    @property
    def rows_that_would_be_lost(self) -> int:
        """How many rows a collector trusting ``totalPages`` would miss."""
        if not self.reported_is_wrong or self.reported_total_pages is None:
            return 0
        return max(0, self.total_count - self.reported_total_pages * self.page_size)

    def summary(self) -> dict[str, object]:
        return {
            "total_count": self.total_count,
            "page_size": self.page_size,
            "pages_required": self.pages,
            "final_page_rows": self.final_page_rows,
            "reported_total_pages": self.reported_total_pages,
            "reported_has_next_page": self.reported_has_next_page,
            "reported_is_wrong": self.reported_is_wrong,
            "rows_that_would_be_lost": self.rows_that_would_be_lost,
        }
