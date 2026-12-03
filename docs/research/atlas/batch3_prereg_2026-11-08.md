# Batch 3: earnings drift and the cash switch (pre-registered 2026-11-08)

**Written before any outcome is seen.** Neither test below has been run on
any EGX data. Both need data that is arriving: the results archive back to
2010 (at 2022Q3 on 2026-11-08, about three quarters a night) and prices for
the whole market (the EODHD trial). Rules, costs, periods and statistics
are those of `protocol.md` and the Batch 2 addendum unless stated.

## B3-1. Post-earnings drift on EGX's own results forms (`pead`)

**Why it may work in Egypt:** the market is retail-led and slow to read
filings; the Egypt factors that hold include *improving quarterly
profitability* (`niq_be_chg1` t 3.37, `niq_at_chg1` t 3.30, JKP 1997–2025),
which is earnings surprise measured monthly; post-earnings drift is among
the most replicated anomalies, stronger in emerging markets. It is an event
signal beside value, not a price pattern.

* **Event:** an EGX results form for a year-to-date period, for a company in
  B2-V's eligible universe at the announcement date; group figure first
  (`trader.filed_earnings` basis rules). Forms dated before their period
  ends are never events.
* **Surprise:** (YTD net profit − the form's own comparative) / market cap at
  the close before the announcement day. No analyst forecasts exist for most
  EGX stocks; this is the seasonal random-walk surprise.
* **Portfolio:** events ranked within each calendar quarter by surprise; the
  top fifth is bought at the close of the first session after the
  announcement day (never a close already known), held 60 sessions.
* **Measure:** cumulative return over the equal-weighted eligible universe,
  net of the round-trip cost model; secondary: the bottom fifth (an avoid
  signal for v2 holdings).
* **Expected sign:** positive for the top fifth, negative for the bottom.
* **Verdict:** as Batch 2 (both later periods positive, BH q ≤ 0.10 over the
  ledger, calendar-month bootstrap); one ledger row per side.

## B3-2. Cash or value, by the yield gap (`yield_gap_switch`)

**Why:** the plan's own fact: since 2008 the EGX 30 beat T-bills in only 41%
of 12-month windows. The allocation between cash and stocks is the largest
lever OMIE has. The negative-real-rate regime (Batch 1 pilot) went with
stocks beating cash in EGP but not in USD; this asks a different question,
about price, not inflation: is the value portfolio's earnings yield above
what a bank deposit pays?

* **Rule, applied to B2-V at each monthly formation:** gap = mean filed
  earnings yield of the ten selected − the CBE overnight deposit rate in
  force at T. Gap ≥ 0: hold B2-V. Gap < 0: hold T-bills to the next formation.
* **Measure:** the switched portfolio against B2-V always invested and
  against T-bills, in EGP and USD; worst 12-month window, max drawdown,
  months in cash.
* **Pass:** the Batch 2 regime-overlay bar (ROADMAP_2027 Phase 1): improves
  the worst 12-month window without losing more than a third of the excess.
* **A reading today, not a result:** the v2 selection of 2026-11-04 has a
  mean filed earnings yield of about 25% against a 20% deposit rate (gap
  about +5 points). No return was looked at.
