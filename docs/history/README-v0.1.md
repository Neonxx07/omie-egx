> **Historical.** The README as it stood until 2026-10-19 (v0.1 status). The current introduction is [`README.md`](../../README.md).

# OMIE — Open Market Intelligence Engine

An open-source, modular market **research** platform. **Not a trading bot.**

OMIE measures divergence between four independently estimated quantities —
market price, fundamental value, market expectation, and observed behaviour.
The system's output is **evidence and divergence**, never "BUY" / "SELL".
No profitability claim is made or implied — this is a research instrument.

First markets: the Egyptian Exchange (EGX) and gold.

Full specification: [`docs/BRIEF.md`](../BRIEF.md).

## Status — v0.1 closed

**v0.1 ships correct-but-unexercised-on-real-data.** Every engine the brief
scopes is built and tested. None has produced a research result on real
market data, and that is a data problem rather than a code problem.

Why, in one line each:

- **EGX prohibits scraping.** Its terms permit viewing and printing one
  copy; storing in an electronic retrieval system, creating derivative
  works and distributing are forbidden — the last "whether for commercial
  or monetary gain or otherwise", which closes the non-commercial reading
  too ([`egx.md`](../data-sources/egx.md)). **The owner has decided to
  collect from the EGX BFF anyway, for private research only**, on
  conditions: nothing committed or displayed, honest identity, and a block
  ends collection
  ([ADR 0046](../adr/0046-owner-supersedes-0026-private-egx-collection.md)).
- **So prices come from a licensed vendor**, whose free tier serves a
  rolling year: **242 trading days**, against the **250** an event study's
  estimation window alone requires ([`eodhd.md`](../data-sources/eodhd.md) §6).
- **Corporate actions — resolved 2026-10-09.** The spurious **double-digit one-day fall** is an
  11:10 bonus issue, ex-date 2025-12-17, declared in an EGX filing on
  2025-12-03. Applying the factor reproduces it to **0.0000 pp** and the
  reconstructed ten-year series has no artificial steps. **7 of 7** actions
  since 2010 trace to an EGX filing. Ratios are still corroborated rather
  than primary, because `www.egx.com.eg` resets the connection and the filing
  PDFs are unreachable from this network
  ([evidence](../CORPORATE_ACTIONS_EVIDENCE.md),
  [ADR 0045](../adr/0045-corporate-actions-dates-are-primary-ratios-are-corroborated.md)).
- **The EGX market index exists, and is too short.** `EGX30.INDX` is
  ingested — earlier work concluded no EGX index was available, which was
  wrong: EODHD files indices under a virtual exchange, and its own search
  endpoint returns `[]` for the symbol it serves. Our tier holds **243
  sessions against the 250** minimum, and the free-tier limit is not worked
  around. Neither substitute is usable: an index built from today's *active*
  listings carries survivorship bias, and mean-adjusted returns were measured
  producing **CAAR up to +26% with intervals excluding zero on zero-effect
  worlds** ([ADR 0031](../adr/0031-mean-adjusted-clustering-limitation.md),
  [ADR 0033](../adr/0033-benchmark-resolved-and-a-fail-closed-licence-gate.md)).
- **Corporate-action adjustment does not pass its own audit.** Across 603
  split events on 155 tickers, only 73% are clean; Yahoo adjusted one
  observed split over a bounded seven-session block and left earlier sessions
  alone ([ADR 0032](../adr/0032-stored-provenance-and-the-split-boundary-audit.md)).

The COMI page states all of this on the page itself, section by section,
rather than leaving it in reports.

What that leaves is a system whose correctness is demonstrated on synthetic
data with known planted answers, whose honesty constraints are enforced by
tests, and which refuses to show a number it cannot support. That is a
defensible place to stop.

### Definition of Done (`docs/BRIEF.md` §9)

| | Criterion | Status |
|---|---|---|
| ✅ | `uv run pytest` green, including `tests/leakage/` | **Met** — 306 tests |
| ✅ | One command, open the UI, search GOLD or COMI, see a research page with sourced evidence and explicit invalidation conditions | **Met** — COMI's page is mostly honest empty states, which is the correct output |
| ✅ | Every displayed number traces to a source | **Met** — per-field provenance on both pages |
| ⚠️ | The event study reproduces a known result on fixture data | **Partially met.** It reproduces a *planted* +5% abnormal return on purpose-built synthetic data, and reports nothing where nothing was planted. It cannot run on the committed EGX fixture: no market index, 84 trading days against 250 |
| ✅ | `n_observations` visible on every statistical output | **Met** — required on `Evidence`, and significance claims now carry their trial count beside it |
| ❌ | Returns reported in both EGP and USD | **Not met.** No CBE FX series is wired up in any phase, so an EGP figure for gold would be invented. Stated on every result rather than silently omitted (ADR 0007) |
| ✅ | `docs/adr/` has an entry per significant decision | **Met** — 28 ADRs, including two that correct earlier ones |
| ✅ | `docs/data-sources/` has an entry per source | **Met** — EGX, EODHD, FRED, LBMA, WGC, including sources found unusable |
| ✅ | README states scope honestly and makes no profitability claim | **Met** |

**7 met, 1 partial, 1 not met.** The two shortfalls are both data
dependencies, and both are named above rather than deferred quietly.

### What is built

Bitemporal point-in-time store · property-based leakage suite · gold
adapters (FRED, LBMA, WGC) · gold macro-state valuation model · EGX price
adapter (EODHD, keyring credentials) · event study engine with Dimson and
Scholes-Williams thin-trading corrections · multiple-testing correction
(Deflated Sharpe, PBO/CSCV, Harvey-Liu-Zhu t > 3.0) reading trial counts
from the experiment log · unified research UI.

### What would unblock the rest

1. ~~A vendor tier with multi-year EGX history~~ — **closed.** EGX's own
   `price-volume-points` serves 2,405 daily sessions per security back to
   2016, public and unadjusted.
2. ~~MCDR corporate actions~~ — **closed for dates**, 7/7 traced to EGX
   filings since 2010. **Ratios remain corroborated**, pending a route to the
   filing documents ([ADR 0045](../adr/0045-corporate-actions-dates-are-primary-ratios-are-corroborated.md)).
3. ~~An EGX index series~~ — **closed.** 13,988 rows, 1998→2026, validated
   5/5 against an independent source on 2026-10-09.
4. **The official CBE EGP/USD rate.** USD returns already exist: a 10-year
   daily USD/EGP series (Yahoo, 2016–2026) drives them (ADR 0036). What is
   open is the central bank's own rate as the reference, so the numeraire
   rests on an official source rather than a vendor.

See [`docs/adr/`](../adr/) for every decision,
[`docs/design/`](../design/) for scoped-but-unbuilt work,
[`RESEARCH_ETHICS.md`](../../RESEARCH_ETHICS.md) for what this system will and
will not say, and [`GOVERNANCE.md`](../../GOVERNANCE.md) for who decides what.

## Collecting data

Much of EGX's most interesting data is **perishable**: the investor
buy-sell split, market breadth and the intraday price fields take no date
parameter and serve only *now*. A day not captured is gone permanently.

```bash
omie-warehouse daily                 # capture today (public, no credentials)
scripts/omie-schedule install        # run it every day at 17:30 via launchd
omie-warehouse daily --gaps          # which days have no capture
```

**The scheduled job is built to be negligible**, because a job that stresses
the machine gets killed and a killed job loses data that cannot be re-fetched:
**33.9 MB of memory, 0.16 s of CPU, zero resident processes**, with the
browser removed (it cost 15× the memory to do less) and the analytical stack
imported only by the commands that use it (155.8 MB → 21.6 MB). Every figure
is measured with `/usr/bin/time -l`, the budget is enforced by tests, and
nothing is optimised away from the deliberate politeness delay between
requests — that resource is not ours to spend.

[`docs/RESOURCE_BUDGET.md`](../RESOURCE_BUDGET.md) ·
[how-to](../how-to/run-the-daily-capture.md) ·
[ADR 0044](../adr/0044-the-unattended-job-must-be-lighter-than-idle-noise.md)

## Development

Requires [`uv`](https://docs.astral.sh/uv/) and Python 3.11+.

```bash
uv sync --all-packages      # plain `uv sync` does not install workspace members
uv run pytest
uv run mypy
```

## Seeing it

```bash
uv run streamlit run apps/ui/app.py
```

Pick GOLD or COMI. This runs entirely against the committed synthetic
fixtures — no credentials, no network. The numbers it shows are therefore
**not real**: the fixtures are seeded random walks (see
[`fixtures/README.md`](../../fixtures/README.md)), so the page demonstrates the
machinery and the honesty constraints, not a finding about any market.

## License

Apache-2.0. See [`LICENSE`](../../LICENSE). All dependencies under `packages/` must
be permissively licensed — CI fails the build on any GPL/AGPL dependency.
