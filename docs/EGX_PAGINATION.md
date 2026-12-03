# EGX pagination: `totalCount` is trustworthy, `totalPages` is not

## The paging contract

For paged BFF endpoints — `index-since-inception` is the verified case —
paging parameters go in the **POST body**, not the query string:

```json
{ "pageNumber": 2, "pageSize": 25 }
```

The query string carries the selector (`?indexName=CASE30`); the body carries
the page.

## The defect

Collecting CASE30 at page size 100, EGX returned:

| field | value | correct? |
|---|---|---|
| `totalCount` | 6997 | **yes** |
| `totalPages` | 69 | **no** — 6997/100 needs 70 |
| `hasNextPage` | false | **no** — returned on page 1 |

69 pages × 100 rows = 6,900. A collector trusting `totalPages` stops **97
rows short**, and because the shortfall is the *tail*, it silently loses the
most recent month of data. Nothing errors. The run looks complete.

`hasNextPage` is worse: it was `false` while 6,900 rows remained.

## The rule

Derive the page count from `totalCount`:

```python
pages = ceil(total_count / page_size)
```

Implemented in `warehouse.pagination.page_count`, with
`PaginationPlan` reporting how far the provider's own metadata was off and
how many rows trusting it would have cost.

A regression test pins the exact case:

```python
def test_egx_pagination_bug_6997_rows_needs_70_pages_not_69():
    assert page_count(6997, 100) == 70
```

Treat `totalPages` and `hasNextPage` as untrusted inputs worth *comparing
against* — a mismatch is recorded in the dataset manifest — never as
instructions.

## Validated collections

| index | `totalCount` | rows collected | first | last | duplicates | sorted |
|---|---|---|---|---|---|---|
| CASE30 | 6997 | **6997** | 1998-01-01 | 2026-09-20 | 0 | yes |
| CASE30USD | 6991 | **6991** | 1998-01-01 | 2026-09-20 | 0 | yes |

Re-verified from the raw JSON on 2026-09-20. **Row coverage is complete** and
the index-history reverse-engineering is closed.

## One caveat on "complete"

Complete in *rows*, not in *fields*. Measured:

- **CASE30**: 1,823 of 6,997 rows (26%) carry `high = low = 0`, every one
  before 2005-05-12.
- **CASE30USD**: **all 6,991 rows** carry `high = low = 0`.

EGX writes `0` for an extreme it never published. That is an absence at
source, not a collection failure, and it does not reopen the collection work.
OMIE stores those as **null**, because stored as zero they are false prices
that fail `high >= close` on 8,818 rows.

Separately, 5 CASE30 rows have a *non-zero* high that still contradicts the
close — two are one-cent rounding (2005-09-21, 2005-10-31), two are real
(2007-05-17 at 0.006%, 2005-08-25 at 0.19%). These are flagged
`ohlc_inconsistent` and retained: a hole in an index series distorts every
return computed across it, which is worse than a marked row.
