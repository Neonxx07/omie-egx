# OMIE

**English** · [العربية](README.ar.md)

**An open research engine for the Egyptian Exchange (EGX).** Every evening
after the close it collects the day's market data, checks it, and asks plain
questions with counted answers: is the market worth being in today, or are
Treasury bills better? Which price situations worked in the past, after costs,
and how often?

> **Not investment advice.** OMIE is a research record. It never places
> orders, and nothing it shows is a forecast or a recommendation to buy or
> sell. Past results do not promise future results.

## What it does every evening

1. **Collects** EGX end-of-day prices, the EGX 30 index, company disclosures
   and dividends.
2. **Checks** the data for bad prints, splits and missing days before anything
   uses it.
3. **Market rule first:** compares the EGX 30 with its 200-day average to
   decide whether stocks or T-bills deserve the money.
4. **Counts the past:** for each price situation it counts how often it
   worked historically, after trading costs and tax. A stock card is shown only
   for situation types that passed a test written *before* the results were
   seen.
5. **Keeps an honest record:** every prediction is written to a hash-chained
   journal before the outcome is known and is scored later, so the record
   cannot be edited after the fact.
6. **Writes a short evening brief** and a scoreboard of how the predictions and
   a paper portfolio have done against T-bills.

## Status (December 2026)

* Runs every evening since November 2026.
* **Not proven profitable yet.** The paper portfolio needs 12 months of
  results; the proof window runs January–March 2027. Until then, nothing
  trades.
* 14 Python packages, 2,136 automated tests, strict type checking, and a
  licence gate that rejects dependencies with restrictive licences.
* 58 recorded design decisions in [`docs/adr/`](docs/adr/).

## Data

EGX market data is collected for private research only and **is not part of
this repository**. It lives in `egx_data/`, which git ignores. The tests run
on synthetic fixtures; the numbers in them are not real prices.

## Getting started

Requires [`uv`](https://docs.astral.sh/uv/) and Python 3.11+. Runs on macOS
and Linux.

```bash
uv sync --all-packages --all-extras   # all packages plus OCR and scraping extras
uv run pytest                         # the test suite
uv run mypy                           # strict type checks
uv run python tools/license_gate.py   # dependency licence check
```

Collecting your own data and running the evening jobs:

```bash
omie-warehouse daily                  # capture today's EGX snapshot
scripts/omie-schedule install         # capture daily via launchd
scripts/omie-eye-schedule install     # evening brief + prediction journal (18:15)
uv run python tools/omie_timemachine.py COMI --stop 8% --target 15% --sessions 60
uv run python tools/omie_demo.py      # one shareable HTML page of tonight's run
```

## Documentation

| read | for |
|---|---|
| [`PRODUCT_VISION.md`](PRODUCT_VISION.md) | what OMIE is and who it serves |
| [`docs/ROADMAP_2027.md`](docs/ROADMAP_2027.md) | the current plan |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | how the pieces fit |
| [`RESEARCH_ETHICS.md`](RESEARCH_ETHICS.md) · [`GOVERNANCE.md`](GOVERNANCE.md) | what OMIE will not do; how decisions are made |
| [`docs/adr/`](docs/adr/) | every design decision and why |
| [`docs/research/`](docs/research/) | pre-registrations, studies and results, including the failures |

## Contributing

Start with [`CONTRIBUTING.md`](CONTRIBUTING.md) (setup, layout, rules) and
[`docs/design/agents.md`](docs/design/agents.md) (how agents are built).
Issues and pull requests are welcome, in English or Arabic. Contributions are
made under the Developer Certificate of Origin ([`GOVERNANCE.md`](GOVERNANCE.md) §3).
Never commit market data, credentials or anyone's holdings.

## License

Apache-2.0 ([`LICENSE`](LICENSE)). Copyright © 2026 Neonxx07.

<div align="center">

## Support This Project

[![USDC (Solana)](https://img.shields.io/badge/USDC-Solana-2775CA?logo=solana&logoColor=white)](#support-this-project)

```
HqGsXodbkTRcMUwaP3fs1LQ9XJneKBGewwJPh4P5QVAH
```

</div>
