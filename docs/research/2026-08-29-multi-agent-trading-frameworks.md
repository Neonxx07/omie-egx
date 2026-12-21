# Multi-agent LLM trading frameworks — a standing position

**Date:** 2026-08-29. Nothing adopted. Prompted by a specific proposal
(`TauricResearch/TradingAgents`), answered as a category, because this is the
third time an external project has been evaluated and the category will come
up again.

---

## 1. The specific proposal

| | |
|---|---|
| repo | `TauricResearch/TradingAgents` |
| licence | **Apache-2.0** — verified from `api.github.com`, 2026-08-29 |
| stars | 101,653 |
| last push | 2026-07-18 |
| our licence gate | **PASS** (`allowed: apache-2.0`) |
| **verdict** | **Declined — on scope, not licence** |

This is the first well-known project evaluated here that the licence gate
does *not* stop. It is a real, active, competently built framework. It is
still the wrong thing for this repository, and the reasons are already
written down in `docs/BRIEF.md`.

## 2. It is on the out-of-scope list six times

`docs/BRIEF.md` lines 35–38 enumerate what this project must not build.
TradingAgents is, component for component:

| TradingAgents component | brief |
|---|---|
| Bull vs bear researchers in "structured debates" | `multi-agent debate` — excluded by name |
| Trader Agent "determining the timing and magnitude of trades" | `risk / position sizing` |
| Orders "sent to the simulated exchange and executed" | `live or paper trading` |
| Portfolio Manager approving/rejecting proposals | `portfolio optimization` |
| Sentiment Analyst over Reddit and StockTwits | `sentiment scoring` |
| Realized-return tracking over decision logs | `backtesting` |

And line 40, immediately after the list:

> **If you believe something not on the list is needed: STOP AND ASK.**
> Do not add it. Do not create a placeholder. Do not "leave room for it."

## 3. Two objections that outlive the scope question

Scope alone would settle it. These two matter because they would apply even
if the brief were rewritten.

### The debate architecture is rejected with an argument, not a preference

`docs/BRIEF.md` line 326:

> **One adversarial analyst.** Given the evidence bundle, it states what
> evidence is missing and **what observation would falsify the thesis**. […]
> **No multi-agent debate** — five LLMs reading the same numbers produce
> consensus theatre, and a user reads five agreements as corroboration when
> it is one prior counted five times.

TradingAgents' bull/bear pair is not a lighter version of that. It is the
thing the brief examined and refused. The specified alternative is singular
and adversarial by construction: one analyst whose job is to state what would
*falsify* the thesis, not to argue the other side of it.

### Its backtesting is contaminated by construction, and nothing detects it

The framework runs LLMs over historical data and tracks realized returns.
`docs/BRIEF.md` line 332:

> **LLM look-ahead contamination.** An LLM with a 2026 cutoff already knows
> how 2019 turned out. […] Constrain to extraction, never judgement, on
> historical documents.

An LLM asked in 2026 whether to buy a stock in 2019 is not forecasting. The
framework has no mechanism that could detect this, because detecting it is
not a property of the agent — it is a property of the data pipeline, which is
what this repository is.

Compounding it: the README describes backtesting and realized-return tracking
but **no statistical-significance machinery**. `packages/inference` exists
because of exactly that gap — Deflated Sharpe Ratio, PBO via CSCV, and a
Harvey–Liu–Zhu t > 3.0 hurdle, with the trial count derived from the
experiment log so a researcher *cannot* understate it (ADR 0028). A framework
that emits trading decisions and tracks their returns, with no correction for
how many strategies were searched, is the failure mode that ADR was written
to prevent.

## 4. Practical fit, separately

Its data layer is Alpha Vantage, Reddit, StockTwits and US news. None covers
EGX. It touches none of the four blockers this project actually has —
benchmark depth, corporate-action artifacts, survivorship, FX — and it emits
BUY/SELL with position sizing, which the standing core rules forbid outright.

## 5. The standing position

**Multi-agent LLM trading frameworks are out of scope for this repository,
regardless of licence or quality.** Future proposals in this category can be
declined by reference to this section rather than re-evaluated, unless the
brief's out-of-scope list changes.

What is *not* excluded, and already specified: a single adversarial analyst
that states what would falsify a thesis, populating required schema fields on
the research page (`docs/BRIEF.md` line 326). That remains unbuilt and is the
legitimate version of the idea.

## 6. One separable lead

TradingAgents uses **Alpha Vantage**. The 2026-08-25 survey independently
found that `borsa` proxies Alpha Vantage and Finnhub *for EGX*. That makes
Alpha Vantage a candidate **third** EGX price source — useful, because
reconciliation currently has exactly two, and 138 of 604 audited split events
carry artifacts that a third opinion might help classify.

**Status: unverified, blocked on a free registration.** Checked 2026-08-29:
`SYMBOL_SEARCH` for `COMI` and for "Commercial International Bank" both
return

> *"The **demo** API key is for demo purposes only. Please claim your free
> API key…"*

so EGX coverage cannot be established without a key. Their published
documentation states global equity coverage but publishes no exchange list
that confirms or excludes EGX.

This is the second finding blocked on a free registration; `FRED_API_KEY` is
the other, and it blocks the gold model's first real output. Both are
minutes of work and neither has been done.

## 7. Addendum 2026-12-21: `HKUDS/Vibe-Trading` ("Your Personal Trading Agent")

| | |
|---|---|
| repo | `HKUDS/Vibe-Trading` (PyPI `vibe-trading-ai`, latest v0.1.21, 2026-12-19) |
| licence | **MIT**, verified from `api.github.com` 2026-12-21 |
| stars / last push | 41,230 / 2026-12-20 |
| licence gate | PASS |
| EGX coverage | **none**: 25 price sources for A-shares, Hong Kong, US, crypto, futures, India, Taiwan, Europe/Japan listings; the README never mentions Egypt or EGX |
| **verdict** | **Not adopted as a dependency or agent** (section 5 still applies: it backtests and emits trades, and can place live broker orders within a "mandate") |

Read from the README (not run). Four design ideas match problems OMIE already
has and are worth borrowing as ideas, built in OMIE's own code if wanted:

1. **Shadow account**: import the owner's broker trade journal and replay the
   same period under a fixed rule, showing what the habits cost. Fits the
   owner's broker holdings (`egx_data/reference/holdings.json`) without any
   broker connection.
2. **Theses reviewed at 1, 3 and 6 months using only prices up to each review
   date**: the same discipline as the prediction journal (ADR 0049); a check
   that our journal scoring never reads a later price.
3. **Data source printed on every result card**: OMIE cards should name the
   source of each figure (EGX market-watch, EODHD, ESTHMR, statements).
4. **Walk-forward folds exported with their parameters**: comparable to
   `packages/inference`, which goes further (Deflated Sharpe, PBO, t > 3.0).

Not borrowed: its multi-agent "Desk teams", live broker trading, LLM-written
strategy code and its alpha zoo (478 alphas; its README says the NIFTY 100
benchmark uses current members, which introduces survivorship bias).
