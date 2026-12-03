# omie-gold

Gold data adapters for OMIE — Phase 3a of `docs/BRIEF.md`.

Two things:

**Adapters (Phase 3a)** — fetch from FRED (real yields, DXY, CPI), LBMA
(gold reference price), and WGC (central-bank purchases) and write
`MacroObservation` rows into a `BitemporalStore`.

**The macro-state valuation model (Phase 3b)** — `gold.valuation.value_gold`
estimates a fair value and a divergence with per-driver attribution,
regime by regime. Not a DCF: gold has no cash flows. See
[ADR 0021](../../docs/adr/0021-gold-macro-state-model.md).

```python
from core.store import BitemporalStore
from gold.fixtures import load_gold_fixtures
from gold.valuation import value_gold

store = BitemporalStore()
load_gold_fixtures(store)          # develop against fixtures, no credentials
result, run = value_gold(store, datetime(2022, 10, 31))
```

Every valuation logs an `ExperimentRun`; `value_gold` is the path that
guarantees it. No UI — that is Phase 3c.

Per `docs/BRIEF.md` §3's data-licensing rule: this package ships code that
acquires data, never data itself. Users supply their own credentials (a
free FRED API key; see `docs/data-sources/fred.md`) and run acquisition
locally.

See `docs/data-sources/{fred,lbma,wgc}.md` for what each source permits,
requires, and how confident this repo is in each adapter's default
endpoint (FRED: high; LBMA: unverified; WGC: no public endpoint assumed at
all — see ADR 0019).
