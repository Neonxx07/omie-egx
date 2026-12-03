# Design record — Strategy universe

**Status: research map only. Not a build list.** No code, directories,
stubs or indicators corresponding to this document exist, and none may be
created from it. `docs/BRIEF.md` §1 excludes backtesting, factor models and
technical indicator libraries from v0.1 and instructs: *"If you believe
something not on the list is needed: STOP AND ASK."*

> **Missing input.** This document was to be written from a survey of ~250
> techniques supplied separately. **That survey is not in hand**, so the
> technique inventory below is a labelled placeholder rather than a
> summary. Everything else here — the four caveats, the re-ranked priority
> table, and the five hypotheses — is complete and stands on its own. The
> inventory must be pasted into §5 before this document is used to plan
> anything.

---

## The four caveats

These come first because they change what the rest of the document *is*. A
list of techniques read without them is a to-do list; read with them, it is
a map of a minefield.

### 1. Multiple testing is the binding constraint

The survey lists roughly 250 techniques. Across parameter settings,
horizons and asset classes that is **tens of thousands of tests**. At
conventional thresholds, thousands will appear significant by chance alone.

This is the factor zoo (Harvey, Liu & Zhu 2016). Their finding is that most
published factors do not survive an honest correction for how many were
tried, and that a newly proposed one needs roughly **t > 3.0** rather than
the conventional 2.0.

> **The list is not an asset. The correction is.**

The correction exists and is wired in as of Phase 4c
([ADR 0028](../adr/0028-multiple-testing-correction.md)): Deflated Sharpe,
PBO via CSCV, and the t > 3.0 hurdle, with the **trial count read from the
experiment log rather than supplied by whoever is reporting the result.**
Any work arising from this document runs through it. A technique tested
outside it produces a number nobody should act on.

### 2. Rank by what EGX data can test — not by literature support

Published factors are published partly *because* they worked in-sample.
Ranking by citation count therefore ranks by survivorship among
researchers, which is the same selection problem one level up.

The ordering that matters here is what this project can actually test, with
the blocker stated against each family:

| Family | Status | Blocker |
|---|---|---|
| Momentum (time-series), trend, breakout | **Testable now**, prices only | — but see the corporate-actions row below |
| Abnormal volume | **Testable now**, prices + volume | — |
| Realised volatility, volatility clustering | **Testable now**, prices only | — |
| Seasonality (day-of-week, month, Ramadan effects) | **Testable now**, prices only | — |
| *Anything using returns across a dividend, bonus issue or split* | **Blocked** | **MCDR corporate actions.** This is most of the above in practice: a single unadjusted 10% bonus issue already puts a spurious double-digit one-day "return" in the one real EGX window pulled so far ([`eodhd.md`](../data-sources/eodhd.md) §4a) |
| Value, quality, growth, profitability | **Blocked** | Financial statement ingestion from EGX/FRA filings — does not exist |
| Factor portfolios, cross-sectional ranking | **Blocked** | All of the above **plus** a survivorship-free universe |
| Any long-short or portfolio construction | **Blocked** | Survivorship-free universe with point-in-time membership; EGX listings went 595 → 435 in one enforcement cycle |

Two consequences worth stating plainly:

- **The "testable now" column is smaller than it looks.** Every price-based
  family in it becomes unreliable the moment its window spans a corporate
  action, which over any multi-year sample is most windows. Corporate
  actions are not a refinement to add later; they gate the price-only
  families too.
- **There is currently no multi-year EGX price history at all.** The EODHD
  free tier serves a rolling year — 242 trading days, below the 250 an
  event study's estimation window alone requires
  ([`eodhd.md`](../data-sources/eodhd.md) §6).

### 3. Costs may matter more than statistics

Muravyev, Pearson & Pollet, *"Anomalies and Their Short-Sale Costs"*,
Journal of Finance (2025), find that short-sale costs alone eliminate the
abnormal returns of many long-short anomalies. The anomaly is real in the
data and unavailable in practice.

On EGX the problem is worse in every direction: wide spreads, thin depth,
price limits that halt trading precisely when a signal fires, and short
selling that is restricted where it exists at all. **Costs will kill more
strategies here than significance testing does.**

> **Rule: every result reports a capacity estimate beside its Sharpe, or
> the Sharpe is not reportable.**

Capacity means: at what position size does the estimated edge fall below
estimated transaction costs, given observed spread and depth? A Sharpe
without it is a statement about a frictionless market that does not exist.
`THINCO` in the fixtures — 42% of sessions with no trade at all — is the
reminder of what "thin" means on this exchange.

### 4. Conditioning multiplies the hypothesis space

*"Under what conditions does RSI work?"* is the most interesting question
in the survey and the most dangerous one in the document.

Eight conditioning variables is not one test. It is at minimum 2⁸ = 256
subsets, and with thresholds on each it is far more. Conditioning is how a
technique that fails outright is rediscovered as one that "works in
high-volatility regimes after a gap down on above-average volume" — a
description of six observations.

> **Rule: any conditional analysis pre-registers its full condition set
> before looking at results.** The pre-registration names every variable,
> every threshold, and every subset to be examined. Conditions added after
> seeing the data are a new hypothesis with a new trial count, and the log
> will show them as such.

---

## 5. Technique inventory

> **NOT YET SUPPLIED.** The ~250-technique survey referenced in the task
> was to be provided separately and is not in hand. Paste it here,
> organised by family, with each entry carrying:
>
> - the family it belongs to (so the blocker table in caveat 2 applies);
> - the data it requires (prices / volume / corporate actions /
>   fundamentals / universe);
> - its parameter count, since parameters multiply the trial count.
>
> Until then this document supports the caveats and the five hypotheses
> below, and nothing else.

---

## 6. First five hypotheses

Chosen for **testability on data this project can actually obtain**, not
for strength of literature support — caveat 2. Each states its mechanism,
predicted sign, exact test, sample, and falsifier.

These become pre-registration files under `research/preregistrations/`
**when they are actually run.** That directory does not exist and must not
be created now.

Every one of them is gated behind the same two blockers — multi-year EGX
history and MCDR corporate actions — so none can be run today. They are
ordered so that the first is runnable the moment those clear.

### H1 — 12-1 momentum (leading candidate: prices alone)

- **Mechanism.** Under-reaction to information plus delayed investor
  response. If information diffuses slowly through a market with few
  analysts and concentrated retail ownership, past winners continue to
  outperform for a period. EGX's thin coverage is a plausible setting for
  slower diffusion than developed markets.
- **Predicted sign.** Positive: the top-ranked portfolio by return over
  months t−12 to t−2 outperforms the bottom over the following month. The
  most recent month is skipped because short-horizon reversal contaminates
  it.
- **Exact test.** Rank the eligible universe monthly by cumulative return
  over t−12..t−2. Form equal-weighted top and bottom quintiles. Measure the
  next month's return. Test the long-short mean against **t > 3.0**, with
  the trial count read from the log, plus Deflated Sharpe on the monthly
  series.
- **Sample.** All EGX names listed at formation date with a price on the
  formation date and at least 12 months of prior history, using
  **point-in-time universe membership** so delisted names are present when
  they were. Returns computed on a **corporate-action-adjusted** series.
- **Falsifiers.** The long-short mean does not clear t > 3.0; or it clears
  but the Deflated Sharpe falls below 0.95 given the trial count; or the
  effect disappears once estimated spread and price-limit days are charged
  as costs; or it exists only in one currency regime (pre- versus
  post-devaluation), which would indicate a numeraire artefact rather than
  a return effect.

### H2 — Time-series trend (absolute momentum), single-name

- **Mechanism.** The same slow-diffusion argument without cross-sectional
  ranking. Avoids needing a survivorship-free *universe* — each name is
  tested against its own history — which removes one blocker entirely.
- **Predicted sign.** Positive: a name whose trailing 12-month return is
  positive earns a higher subsequent return than one whose trailing return
  is negative.
- **Exact test.** Per name, per month: sign of trailing 12-month return
  predicts next-month return. Pooled with name fixed effects and standard
  errors clustered by date (because names move together, a point caveat 1
  makes generally). Judge at t > 3.0.
- **Sample.** Every EGX name with ≥24 months of adjusted prices. Names
  excluded for insufficient history are counted and reported, since that
  exclusion is itself a survivorship channel.
- **Falsifiers.** The pooled coefficient does not clear the hurdle; or it
  is driven by fewer than five names (reported as a concentration check);
  or it vanishes when limit-hit and halted days are excluded, which would
  mean the "return" was a censored observation rather than a trade.

### H3 — Post-earnings-announcement drift, EGX disclosures

- **Mechanism.** The most robust anomaly in the international literature,
  and the one this project is best equipped to test, because the event
  study engine already exists (Phase 4b) and needs no new machinery.
  Prices adjust incompletely to earnings news, so drift continues in the
  direction of the surprise.
- **Predicted sign.** Positive drift after positive surprises, negative
  after negative, over t+1..t+30 trading days.
- **Exact test.** The existing engine, with events partitioned by the sign
  of the surprise. Non-parametric tests primary (rank and generalized
  sign), CAAR with bootstrap bands, and the trial count on every output.
- **Sample.** EGX earnings disclosures with a benchmark index available,
  an estimable market model over t−250..t−31 using Dimson beta, and a
  complete t−10..t+30 window. Events failing any of these are excluded with
  reasons, as the engine already does.
- **Falsifiers.** The non-parametric tests do not reject even though the
  t-test does — which the engine reports side by side and which would
  indicate the result rests on a normality assumption thin trading breaks;
  or drift is confined to the first day, which is an announcement reaction
  rather than drift; or a surprise measure cannot be constructed at all,
  which is the likeliest outcome given no analyst-forecast data exists for
  EGX.

### H4 — Abnormal volume as a pre-announcement information-flow measure

- **Mechanism.** Information reaches some participants before public
  disclosure, through legitimate and illegitimate channels alike. Unusual
  trading volume before a scheduled announcement measures information
  *flow*, not misconduct.
- **Predicted sign.** Positive: volume in the days before scheduled
  disclosures exceeds each security's own baseline by more than chance.
- **Exact test.** Per security, standardise daily volume against its own
  trailing 60-session distribution. Aggregate the standardised measure over
  t−5..t−1 across scheduled events. Non-parametric tests against the same
  security's non-event periods.
- **Sample.** Scheduled disclosures only — `docs/BRIEF.md` §4's separation
  of scheduled from unscheduled events exists precisely for this, since
  only scheduled events have a well-defined pre-announcement window.
- **Falsifiers.** No excess over the security's own baseline; or the excess
  is explained by index rebalancing or an unrelated market-wide volume
  event on the same dates.
- **Binding constraint.** [`RESEARCH_ETHICS.md`](../../RESEARCH_ETHICS.md)
  §1 governs this hypothesis entirely. The output is named
  `information_flow_anomaly_score`, never an insider-trading score. No
  individual is ever named, no intent is ever attributed, and the finding
  is framed as "unusual relative to this security's own history". A high
  score is a research lead, not a finding.

### H5 — Day-of-week and Ramadan seasonality

- **Mechanism.** EGX trades Sunday–Thursday, so its week has a different
  shape from the Monday–Friday markets nearly all seasonality research is
  built on. Ramadan additionally shifts trading hours, volumes and
  participation, and moves through the Gregorian calendar — which
  distinguishes it from a fixed-month effect and makes it separable from
  ordinary calendar seasonality.
- **Predicted sign.** **None specified, deliberately.** This is the one
  hypothesis here with no prior worth committing to; a directional
  prediction would be reverse-engineered from whatever the data shows.
  Stated as a two-sided test of whether returns differ by session-of-week
  and by Ramadan status.
- **Exact test.** Regress daily returns on session-of-week dummies and a
  Ramadan indicator, jointly, with the **full set of terms pre-registered**
  — caveat 4 applies directly, since testing five weekdays separately is
  five tests, not one. Joint F-test first; individual coefficients only if
  the joint test clears.
- **Sample.** All EGX index history available, using actual trading days
  from observed data rather than a weekday rule — 18 Sunday–Thursday dates
  in a single real year were holidays
  ([`eodhd.md`](../data-sources/eodhd.md) §4a).
- **Falsifiers.** The joint test does not clear t > 3.0; or an apparent
  effect is confined to one Ramadan period (n = 1 disguised as n = 30 days);
  or it disappears when the 2011 closure and the devaluation breaks are
  excluded, which would make it a structural-break artefact.

### What these five have in common

Four of the five (H1, H2, H3, H5) need **corporate-action-adjusted
returns**, and therefore MCDR. H4 is the only one that runs on volume
alone and could in principle be tested first — which is worth noting,
because it is also the one carrying the heaviest ethical constraints.

None of the five is runnable today. That is the accurate state of the
project, and the reason this document is a map rather than a plan.
