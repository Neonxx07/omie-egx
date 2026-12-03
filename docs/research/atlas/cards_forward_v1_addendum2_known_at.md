# Forward journal: addendum 2, when a company-year is known (registered 2026-11-25)

Owner decision 2026-11-25 ("yes" to registering addendum 2). Registered **before any outcome**:
the forward journal has 0 signals, 0 entries and 0 marks on this date. This file and
`trader/known_at_d7.py` are rule files from today.

## Why

D7 (`docs/research/d7_statement_dates_2026-11-25.md`): the fundamentals table dates a year
without an EGX announcement at fiscal-year end + 100 days. 12.6% of real announcements came
later than that, and 415 such rows belong to companies whose fiscal year does not end in
December, where the row most often holds the following year's figures (24 of 28 traceable).

## The rule

On registration:

1. `tools/omie_combine.py` rebuilds `fundamentals_annual` on the current EGX archive and adds
   `trader.known_at_d7`.
2. Every reader of `known_at` (feature levels, value screen, the forward journal) uses
   `known_at_d7`; a row with no `known_at_d7` (`unknown_fiscal_year`) is never used. Done in
   the table itself: `known_at` / `known_at_source` hold the D7 values (the 100-day values
   are kept as `known_at_v1` / `known_at_source_v1`), and undated rows are moved to
   `fundamentals_annual_excluded.parquet`, so no reader can see them.
3. Sources, first match wins:
   * EGX's results announcement for the period;
   * an EGX full-year announcement whose profit equals the row's net income (2%), within 190
     days, after the label;
   * a December fiscal-year company: label + the larger of its longest earlier lag and the
     market's 97th-percentile lag;
   * otherwise: no date.

## Versioning

Signal events carry `version: cards_forward_v1.2`; `rules_sha256` changes on that date. The
100-day rule stays in `trader.combine` for history. Past entries and marks are never edited.
