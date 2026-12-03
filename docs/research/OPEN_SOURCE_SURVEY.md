# Open-source and published work OMIE can use

**2026-10-09.** A survey of GitHub, PyPI, CRAN, regulators and journals for
anything that advances OMIE's aim: measuring what moves **before** an event
(see `LEAKAGE_PILOT_COMI.md`). Every candidate was checked against the
licence gate (`tools/license_gate.py`: permissive allowlist, fail-closed) and
the lightness budget (`RESOURCE_BUDGET.md`).

## The most valuable find is a method, not a library

**The FCA's market cleanliness statistic** — the UK regulator's published
measure of information leakage before announcements, reported annually since
2008, revised in a research note dated **19 November 2024**.

The FCA now reports three indicators: the **Market Cleanliness Statistic**,
**Abnormal Trading Volume**, and the **Potentially Anomalous Trading Ratio**.

**Original test** (Dubow & Monteiro, FSA Occasional Paper 23, 2006): for each
announcement, cumulative abnormal return over the *n* days before it,
compared with the distribution of the same *n*-day CAR over a clean
estimation window. If it exceeds that distribution's **90th percentile**, the
event has an abnormal pre-announcement price movement (APPM). The statistic
is the share of events with an APPM — about 10% by construction if nothing
leaks.

**Revised test — "Market Comparison"** (after Comerton-Forde & Putniņš 2011,
2014): the original confuses market-wide volatility with leakage, producing
false positives and false negatives. The fix is a percentile of percentiles:

1. For every stock in a comparison sample, rank its event-window CAR against
   its **own** estimation-window distribution → percentile *P*.
2. Rank the stock of interest's *P* against **every other stock's** *P* over
   the same window → *S*.
3. An APPM counts only if *S* > 90: the move is unusual for the stock **and**
   unusual relative to the market at the same moment.

FCA windows (intraday): estimation −70..−11 days, event window the 48 hours
before the announcement.

### Why it fits OMIE

* It is the pilot already run, with the false-positive control made rigorous
  and a regulator's precedent behind it.
* It runs on **daily close and volume**, which EGX data provides.
* Step 2 needs **cross-sectional prices for many stocks**, which is exactly
  the 222-security backfill.
* No library exists for it; the method is short and fits
  `packages/eventstudy`, which already has thin-trading corrections.

### Adaptations to declare **before** running it

* The FCA test is **one-sided** (takeovers, price rises). OMIE's question
  includes crashes, so bad-news events need the negative tail. Both sides,
  chosen per event type in advance — not after seeing results.
* Daily windows on EGX: estimation −70..−11 sessions, event −2..−1 (FCA
  original) and −10..−1 (our pilot), both reported.
* Thin trading: a stock that did not trade has no return; apply the existing
  Dimson / Scholes-Williams machinery rather than treating it as zero.

## Prior evidence on EGX itself

Three studies in Egyptian journals (EKB) address insider trading or leakage on
EGX: *Market Efficiency and Insider Trading: Evidence from the Egyptian Stock
Exchange*; a 2018–2021 study of insider transactions with 3/7/20/30-day
windows; and an Arabic-language study of information leakage and the
information gap between investors. Full texts could not be retrieved — the
EKB host reset connections. **Worth obtaining**: they are replication targets
and priors, and one reports results consistent with strong-form efficiency,
which would make a null on large caps unsurprising.

## Libraries

| candidate | licence | verdict |
|---|---|---|
| **PINstimation** (R) — PIN, MPIN, AdjPIN, VPIN | GPL-3.0 | **Not usable.** Fails the licence gate, and PIN needs buyer- and seller-initiated trade counts per stock, which EGX does not publish. |
| **easy-event-study**, **eventstudy**, **event-study-toolkit** (Py); **estudy2** (R) | various | **Cross-check only.** OMIE's engine is tested and has thin-trading corrections; one of these, licence permitting, can independently confirm a CAR. |
| **pypdfium2** | Apache-2.0 / BSD-3 | **Already installed.** First thing to try on the Arabic filing's reading-order problem — zero new dependency. |
| **pdf_oxide** (Rust, PyPI) | MIT or Apache-2.0 | **Candidate** for Arabic logical order — its release notes describe fixing exactly the visual-order reversal OMIE hits. Young (v0.3.x); test before adopting. |
| **CAMeL Tools** (NYU Abu Dhabi) | MIT | **Borrow the rules, not the package.** Its Arabic normalisation (alef variants etc.) is what OMIE needs, but install pulls Rust, CMake/Boost and PyTorch. The few normalisation rules can be reimplemented with attribution. |
| **python-bidi** | LGPL | **Fails the licence gate.** |
| **Docling** (IBM, LF AI) | MIT; weights Apache-2.0 / CDLA-Permissive-2.0 | **Candidate for table-aware extraction** (STATE_OF_PLAY open item 2). Heavy (PyTorch): operator-run only, never on the schedule. |
| **exchange_calendars** | Apache-2.0 | **No Cairo calendar.** Neither does pandas_market_calendars. OMIE can derive EGX sessions from its 6,997 observed CASE30 sessions — evidence rather than a holiday table — and could contribute an XCAI calendar upstream. |
| **`egx`** (PyPI) | MIT | **Rejected** in ADR 0026: spoofed User-Agent, forged Referer. |

No open-source project was found for EGX disclosures or insider trades. That
is open territory.

## Data routes — free only

**Paid feeds are ruled out by the owner (2026-10-09).** EODHD lists 276 active
EGX tickers and its terms permit local storage, but its plans start at
$19.99/month. That leaves:

| route | cost | history | standing |
|---|---|---|---|
| **Written permission from EGX** (`info@egx.com.eg`) | free | full archive (`price-volume-points` reaches 2005) | **The route ADR 0026 names.** Clean if granted; response time unknown. |
| **Yahoo** (`yfinance`, `.CA` tickers) | free | ~25 years | Already in use under documented rules (`data-sources/yahoo.md`): never committed, never displayed. Terms not satisfied, and it publishes no raw price; adjusted levels carry defects (ADR 0032, ADR 0045). |
| **EODHD free tier** | free | rolling 1 year | Too short for an estimation window (242 sessions vs 250). |
| **EGX BFF automated collection** | free | full archive | **Prohibited by ADR 0026** unless the owner supersedes it. |

## Sources

* FCA, *A revision of our market cleanliness statistic methodology*,
  Research Note, 19 Nov 2024 —
  https://fca.org.uk/publication/research-notes/revision-market-cleanliness-statistic-methodology.pdf
* Dubow & Monteiro, *Measuring market cleanliness*, FSA Occasional Paper 23,
  2006 — https://www.sechistorical.org/collection/papers/2000/2006_op23.pdf
* FCA Occasional Paper 4 —
  https://www.fca.org.uk/publications/occasional-papers/occasional-paper-no-4-why-has-fcas-market-cleanliness-statistic
* https://journals.ekb.eg/article_39050.html ·
  https://jces.journals.ekb.eg/article_204647.html ·
  https://abj.journals.ekb.eg/article_340159_f36e65f56778cba24f97743b410bd5b8.pdf
* https://github.com/monty-se/PINstimation
* https://github.com/Darenar/easy-event-study ·
  https://pypi.org/project/event-study-toolkit ·
  https://github.com/irudnyts/estudy2
* https://github.com/yfedoseev/pdf_oxide
* https://pypi.org/project/camel-tools/
* https://huggingface.co/ds4sd/docling-models
* https://github.com/gerrymanoim/exchange_calendars ·
  https://pandas-market-calendars.readthedocs.io/en/latest/calendars.html
* https://pypi.org/project/egx/
* https://eodhd.com/exchange/EGX
