# EODHD subscription tiers — what would unblock the event study

**Reported 2026-08-24. Nothing has been purchased.** This is the answer to
"which tier, and what does it cost", verified as far as it can be verified
without subscribing, with the unverifiable parts labelled.

## 1. What is actually needed

| requirement | why | current state |
|---|---|---|
| `EGX30.INDX` history **well beyond** 250 sessions | 250 is the estimation window for **one** event. A research sample needs many non-overlapping windows, so 250 is a floor, not a target. | 244 sessions |
| EGX equity history, same depth | abnormal returns need the security and the benchmark on the same calendar | 243 sessions (COMI) |
| EGX corporate actions | without them the adjusted series is wrong and every event study on it is invalid (`docs/BRIEF.md` §3) | **available now** — see §4 |

## 2. Published plans

From <https://eodhd.com/pricing>, read 2026-08-24. Prices as written; the
lower monthly figure is the annual-billing equivalent.

| plan | monthly | annual | calls/day | indices | splits & dividends | fundamentals | stated depth |
|---|---|---|---|---|---|---|---|
| Free | $0 | $0 | 20 | no | no | no | past year |
| **EOD Historical Data — All World** | **$19.99** | **$199.00** ($16.58/mo) | 100,000 | **yes** | **yes** | no | "30+ years" |
| EOD+Intraday — All World Extended | $29.99 | $299.90 ($24.99/mo) | 100,000 | yes | yes | no | "30+ years" |
| Fundamentals Data Feed | $59.99 | $599.90 ($49.99/mo) | 100,000 | — | yes | yes | "Major US Companies from 1985" |
| ALL-IN-ONE | $99.99 | $999.90 ($83.33/mo) | 100,000 | yes | yes | yes | all data types |

## 3. The answer

**The cheapest plan that satisfies both (a) and (b) is "EOD Historical Data —
All World" at $19.99/month, or $199.00/year.** It is the lowest tier that
lists indices, and it lists splits and dividends and "30+ years" of end-of-day
history.

Intraday data is not needed — this project studies daily abnormal returns — so
the $29.99 tier buys nothing relevant.

Fundamentals are **not** included at $19.99. They are not needed for the event
study, but they are the prerequisite for the fundamental-quality engine
recorded in `docs/design/fundamental-quality-engine.md`, whose PREREQUISITES
section states that none of its inputs exist. If that engine is ever built,
the relevant comparison is $59.99 (fundamentals alone) against $99.99
(ALL-IN-ONE) — not $19.99.

## 4. What is verified, and what is not

This distinction is the point of the section. The published feature matrix is
**demonstrably inaccurate for the tier we are actually on**, so its claims
about tiers we are not on cannot be taken at face value.

### Verified against the live API on this free key

- **`EGX30.INDX` serves data.** 244 sessions, 2025-08-24 → 2026-08-23. The
  pricing page says the Free plan does **not** include indices. It does.
- **`/api/splits` serves the full EGX corporate-action history.** COMI: 10
  splits from 2003-12-30. HRHO: 10 from 2003-11-13. The pricing page says the
  Free plan does **not** include splits and dividends. It does, and without
  the one-year cap that applies to prices.
- **EGX is a supported exchange.** `/api/exchanges-list/` returns it: *Egyptian
  Exchange, code `EGX`, OperatingMIC `NILX`, currency EGP*.
- **The one-year cap is a subscription limit, not a data limit — stated by the
  vendor.** Requesting `EGX30.INDX` for 2010-01-01 → 2012-01-01 returns HTTP
  200 carrying the 2025–26 window and the message *"Data is limited by one
  year as you have free subscription."* The data beyond one year exists; we
  are not entitled to it.
- **EODHD holds EGX data back to at least 2003**, on the evidence of the
  corporate-action calendar. That is 23 years, comfortably beyond 250
  sessions — for *equities*.

### Not verified, and not assumable

- **The depth of `EGX30.INDX` specifically.** "30+ years" is a global claim on
  a pricing page. It is not a per-exchange guarantee, and no free-tier
  endpoint discloses per-symbol coverage: `/api/exchange-details/EGX` returns
  **HTTP 403 — "Only EOD data allowed for free users."** The evidence above
  establishes deep EGX *equity* coverage; it establishes nothing about how far
  back the *index* series goes. The EGX 30 was rebased in 2003, so a
  best-case series is ~23 years — but that is inference about the market, not
  a statement about the vendor's holdings.
- **Whether index history is subject to a different entitlement than equity
  history.** Nothing available on this tier answers it.

## 5. Recommendation

Do not subscribe on the strength of the pricing page. Its feature matrix is
wrong about the tier we can actually test, in the generous direction — which
is exactly the kind of error that does not reliably generalise.

Before paying, get one thing in writing from support: **how far back does
`EGX30.INDX` daily history go?** It is a single question with a checkable
answer, and it is the only thing standing between $199 and a benchmark.

If the answer is a decade or more, $199.00/year is the right purchase and it
unblocks the benchmark, the equity history and the corporate actions together.

**Two gates are independent of this purchase and remain shut regardless:**

1. **Corporate-action adjustment.** 138 of 604 audited split events carry an
   artifact (`docs/audits/2026-08-24-split-artifacts.md`). A longer EODHD
   history would help — it supplies the independent raw prices that make
   reconstruction testable — but it does not by itself make the adjusted
   series trustworthy.
2. **Survivorship.** A point-in-time EGX universe still does not exist. The
   index series solves the benchmark; it does not solve which companies were
   listed when (ADR 0030).

   **Amended 2026-08-25 — and this is now a settled negative, not an open
   question.** EODHD does sell historical index constituents, so it was worth
   checking whether a higher tier would supply them for EGX 30. It would not.
   The product covers **S&P and Dow Jones indices only** — around 100 indices,
   2–12 years of additions and exclusions, sold as a separate marketplace
   add-on rather than as part of any plan listed in §2. EGX 30 is not among
   them.

   Verified against the live API: `/api/fundamentals/EGX30.INDX` returns
   **HTTP 403 — "Only EOD data allowed for free users"**, so the endpoint is
   gated rather than absent. But what is behind the gate, per the product
   description, is not EGX coverage.

   > **No EODHD tier, including ALL-IN-ONE at $99.99/month, supplies a
   > survivorship-free EGX universe.** The $199/year purchase should be
   > evaluated on the benchmark and corporate actions alone. Anyone expecting
   > it to also fix survivorship would be disappointed after paying.

   See `docs/research/2026-08-25-ecosystem-survey.md` §2 for the wider search:
   no open-source project surveyed supplies point-in-time EGX membership
   either.

## 6. A hazard worth recording

A request for a window outside the entitlement does **not** error. It returns
HTTP 200 with data for a *different* period and a warning attached to the last
price row. A caller asking for 2010 receives 2025 prices that look entirely
plausible.

This is the same design that caused the dropped-session bug in ADR 0033, seen
from the other side. The adapter now records the vendor message as a note on
every affected pull, so the condition reaches the experiment log — but any
future code that requests a historical window must check the dates it got
back rather than the dates it asked for.
