# World Gold Council (WGC) — central-bank gold purchases

**Used for:** central-bank net gold purchases, a driver in the gold
macro-state valuation model — `docs/BRIEF.md` §2, §3.

**Confidence: no public REST API assumed to exist.** Unlike FRED, WGC's
Gold Hub (goldhub.gold.org) distributes this data as registered-user
Excel/CSV downloads, not a documented open endpoint. `WgcAdapter`
deliberately does not guess a live URL — it only parses a CSV the user has
already obtained and supplies as a local file path
(`WgcAdapter.fetch_from_csv(path)` / `.run(store, path)`).

## To use this adapter

1. Register at https://www.gold.org/goldhub and download the central-bank
   purchases dataset (or an equivalent from a data vendor with
   redistribution rights).
2. Reshape/export it to CSV with columns: `month` (`YYYY-MM`, the reporting
   period), `tonnes` (net purchases; negative for net sales),
   `report_published` (`YYYY-MM-DD`, when the report itself became public).
3. Pass the file path to `WgcAdapter`.

## Why `report_published` matters

WGC publishes monthly central-bank purchase figures with a lag of several
weeks (e.g. August's figure isn't public until a report in late October).
Using the reporting month as `knowledge_date` instead would leak the figure
to any `asof` query in August, long before anyone could have known it —
exactly the kind of bug `tests/leakage/` exists to catch. `WgcAdapter` uses
`report_published`, not `month`, as `MacroObservation.knowledge_date` (ADR
0018).

## License / redistribution

**Unconfirmed — likely requires WGC's own terms to be checked before any
redistribution of the raw figures.** Given no verified public endpoint at
all, this adapter cannot yet be used without a user-obtained file, which
already keeps this project on the right side of `docs/BRIEF.md` §3's "ship
code that acquires data, never data itself" rule by construction — there's
no default data to accidentally ship.
