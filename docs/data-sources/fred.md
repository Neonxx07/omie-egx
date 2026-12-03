# FRED (Federal Reserve Economic Data)

**Used for:** real yields (e.g. `DFII10`), USD index (e.g. `DTWEXBGS`), CPI
(`CPIAUCSL`) — `docs/BRIEF.md` §3.

**Confidence in this integration: high.** FRED's public API is
well-documented, stable, and long-standing.

## Endpoint

`https://api.stlouisfed.org/fred/series/observations` — documented at
https://fred.stlouisfed.org/docs/api/fred/series_observations.html (public
documentation page; not fetched or embedded here).

## Auth

Requires a free API key. Register at
https://fredaccount.stlouisfed.org/apikeys. `FredAdapter` reads it from the
`api_key` constructor argument or the `FRED_API_KEY` environment variable —
never hardcoded, never committed (`docs/BRIEF.md` §3: "Users supply their
own credentials and run acquisition locally").

## What it returns

Each observation includes `date` (the effective/reporting date), `value`,
and `realtime_start`/`realtime_end` (the vintage window that value was
first published under — FRED revises series like CPI and GDP). This
project uses `realtime_start` as `MacroObservation.knowledge_date` — see
ADR 0018 — specifically so a revision is captured as a new row rather than
silently overwriting the originally-published figure, and so historical
`asof` queries can't see a value before it was actually public.

A missing value is marked `"."` in the JSON payload; `FredAdapter` drops
these rather than coercing to `0.0`.

## License / redistribution

FRED data is a public good published by the Federal Reserve Bank of St.
Louis; no known restriction on redistributing derived statistics computed
from it (consistent with this project's general policy — `docs/BRIEF.md`
§3 — of never redistributing raw vendor data, only original analysis). The
raw observations themselves are not committed to this repository; only code
that fetches them is.
