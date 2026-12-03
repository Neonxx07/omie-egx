# Open-source ecosystem survey — what can help, what cannot, and why

**Date:** 2026-08-25. **Nothing has been adopted.** This is a survey against
the project's actual open gaps, with every licence and activity figure
verified from the GitHub API rather than from a README or a blog post.

Two things make this survey different from a list of links.

First, **the licence gate is fail-closed and this project is Apache-2.0**
(ADR 0033). "Is it useful" and "may we depend on it" are the same question,
and the answer is no more often than expected — the three most obvious
libraries in this space are all disqualified.

Second, a dependency is only worth taking if it closes a gap we actually have.
The engines are built. The gaps are *data*: a survivorship-free universe,
trustworthy corporate actions, and a trading calendar.

## 1. Verified licence and activity

Queried from `api.github.com` on 2026-08-25.

| repo | SPDX licence | stars | last push | gate verdict |
|---|---|---|---|---|
| `QuantConnect/Lean` | Apache-2.0 | 21,337 | 2026-08-24 | **passes** |
| `ranaroussi/yfinance` | Apache-2.0 | 25,068 | 2026-08-24 | passes (already used) |
| `gerrymanoim/exchange_calendars` | Apache-2.0 | 663 | 2026-08-14 | **passes** |
| `unionai-oss/pandera` | MIT | 4,442 | 2026-08-23 | passes |
| `microsoft/qlib` | MIT | 47,909 | 2026-07-23 | passes |
| `stefan-jansen/zipline-reloaded` | Apache-2.0 | 1,927 | 2026-01-06 | passes |
| `7ashraf/borsa` | MIT | 15 | 2026-05-26 | passes |
| `OpenBB-finance/OpenBB` | **NOASSERTION** | 72,242 | 2026-07-30 | **REJECTED** |
| `esvhd/pypbo` | **AGPL-3.0** | 138 | 2026-07-06 | **REJECTED** |
| `LemaireJean-Baptiste/eventstudy` | **GPL-3.0** | 69 | 2023-12-22 | **REJECTED** |

### The rejections are the most useful part

**OpenBB** is the library anyone would reach for first: 72k stars, an
enormous connector catalogue. It is disqualified twice over. GitHub's licence
detector returns `NOASSERTION` — which is precisely the `UNKNOWN` case
`tools/license_gate.py` fail-closes on, the peewee scenario again. And
OpenBB's own announcement states the platform moved to **AGPL**. Either fact
alone ends it; the AGPL's network-use clause is incompatible with an
Apache-2.0 project that intends to be usable without imposing copyleft.

**pypbo** (AGPL-3.0) implements PBO, PSR, MinTRL, MinBTL and the Deflated
Sharpe Ratio — a near-exact overlap with `packages/inference`. **eventstudy**
(GPL-3.0) implements the event-study methodology in `packages/eventstudy`, and
has not been pushed since 2023-12-22.

**They remain valuable, as oracles rather than dependencies.** Running one in
a throwaway virtualenv, on synthetic data, to check whether our numbers agree,
is not distribution and triggers no copyleft obligation. Nothing is vendored,
imported, or shipped. Given that ADR 0031 found our own mean-adjusted
specification generating false significance, an independent implementation
disagreeing with ours would be worth knowing about.

> This is the one concrete, cheap action this survey supports: cross-check
> `packages/inference` against pypbo and `packages/eventstudy` against a
> reference implementation, **offline**, and record whether they agree.

## 2. Against our actual gaps

### Gap: survivorship-free universe — nothing here solves it

The largest unsolved problem, and the survey's clearest negative.

- **`borsa`** (MIT) is the project ADR 0030's symbol dictionary came from.
  Verified: it does **not** scrape `egx.com.eg` — it proxies Alpha Vantage,
  Finnhub and yfinance, and states plainly that "borsa is software, not a
  market-data license." So it is not a ToS problem. But it serves **live
  quotes and a current symbol catalogue only**: no historical constituents, no
  delisted companies, no point-in-time universe. It confirms the survivorship
  limitation rather than relieving it.
- **`zipline-reloaded` / `qlib`** both *consume* point-in-time universes
  correctly. Neither *supplies* one. They assume you already have the data
  this project cannot obtain.
- **MCDR** publishes no API and has no public repository. The corporate-action
  blocker stands unchanged.

**And a finding that corrects yesterday's tier report:** EODHD's historical
constituents product covers **S&P and Dow Jones indices only** — roughly 100
indices, 2–12 years, sold as a separate marketplace add-on. `EGX30` is not
among them. Verified against the live API: `/api/fundamentals/EGX30.INDX`
returns HTTP 403 *"Only EOD data allowed for free users"*, so the endpoint is
gated rather than absent — but the product description makes clear that what
lies behind the gate does not include EGX.

> **No EODHD tier — including ALL-IN-ONE at $99.99/month — supplies a
> survivorship-free EGX universe.** Buying the $199/year plan unblocks the
> benchmark and the corporate actions. It does not unblock survivorship, and
> nothing found in this survey does.

### Gap: the EGX trading calendar — a framework, not an answer

`exchange_calendars` (Apache-2.0, active) was the most promising lead.
Verified locally: it ships **102 calendars and XCAI is not one of them.**

```
total calendars: 102
Egypt-ish: []
XCAI not available: InvalidCalendarName
```

So there is no drop-in. What it does offer is the machinery for defining one —
a holiday-rule DSL, session/minute arithmetic, and a substantial test harness
that any custom calendar inherits. `eventstudy.returns.trading_grid` currently
derives the grid from observed benchmark bars, which is a defensible choice
(it handled the 18 holidays a real pull revealed) but conflates "the market
was shut" with "our vendor has no row" — exactly the confusion ADR 0034's
completeness invariant exists to prevent elsewhere.

Adopting it would require an authoritative EGX holiday list, which is the same
data problem again. **Worth revisiting only after a paid tier**, when the
index series can be used to derive sessions independently of any one equity.

### Gap: corporate actions — one design worth stealing

**LEAN's factor files** (Apache-2.0) are the most directly applicable idea in
the survey, and the licence permits copying the design outright.

LEAN stores corporate actions as a per-symbol file of dated cumulative price
and split factors, rather than adjusting prices in place. The adjusted series
is derived on read by applying the factor as of a given date. That is
precisely the representation our problem wants: ADR 0032 found Yahoo applying
adjustment over a *bounded block*, and the reason it took so long to
characterise is that the adjustment is baked into the prices with no record of
what was applied where. A factor file makes the adjustment an explicit,
inspectable, bitemporal object — which is what this project already does for
every other fact.

This is a design note, not a dependency: LEAN is C#, and we would implement
the idea, not import it.

### Gap: data validation — genuinely not needed

`pandera` (MIT) and Great Expectations are the standard answers for dataframe
validation. Neither fits. This project deliberately does not pass dataframes
around — the domain is frozen dataclasses validated at construction, and ADR
0034's `CompletenessLedger` already enforces the row-accounting invariant that
is the one thing those libraries would have given us. Adding a schema
validator would add a dependency and a second place for validation rules to
live. **Recommend against.**

## 3. What I recommend

**Do now, cheap, no dependency:**

1. **Cross-check the two statistics engines offline.** `pypbo` for
   `packages/inference`, a reference event-study implementation for
   `packages/eventstudy`, on synthetic data with known answers, in a
   throwaway venv. Record agreement or disagreement in an ADR. This is the
   highest-value item in the survey because it tests work we already rely on.

**Do when a paid tier exists:**

2. **Adopt the LEAN factor-file design** for corporate actions — store the
   adjustment, not the adjusted price.
3. **Define an `XCAI` calendar** on `exchange_calendars`' framework, derived
   from the index series rather than from equity bars.

**Do not:**

4. **Do not adopt OpenBB**, at any layer. It is the obvious choice and it is
   licence-incompatible; the gate is right to reject it.
5. **Do not add a dataframe validation library.** The invariant that matters
   is already enforced closer to the data.
6. **Do not expect any of this to solve survivorship.** It remains the
   project's binding constraint, and it is not purchasable from EODHD at any
   tier.

## 4. Method note

Licences and activity come from `api.github.com`, not from READMEs — a README
saying "MIT" and a repository with no LICENSE file are the peewee case, and
that distinction is the whole point of the gate. `exchange_calendars`' lack of
XCAI was verified by installing it and asking, not by reading its docs, which
is how the claim that it supports "50+ exchanges" resolves into a specific
answer about the one exchange we need.
