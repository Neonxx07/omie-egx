# OMIE roadmap — the one authoritative plan

**2026-10-19.** This is the only roadmap. Earlier plans are history and point
here: [`docs/ROADMAP.md`](docs/ROADMAP.md) (data-platform phases 0–8),
[`docs/relationship-map/09_ROADMAP.md`](docs/relationship-map/09_ROADMAP.md)
(research phases A–H, with a dated progress log). Vision:
[`PRODUCT_VISION.md`](PRODUCT_VISION.md). Verified state:
[`STATE_OF_PLAY.md`](STATE_OF_PLAY.md). Design:
[`ARCHITECTURE.md`](ARCHITECTURE.md). Community rules:
[`COMMUNITY_TRUST.md`](COMMUNITY_TRUST.md).

Status marks: ✅ done and verified · 🟡 partial · ⛔ blocked · ⚪ not started.

## Sequence, and two changes from the brief

```
Phase 1 Foundation ──► Phase 2 MVP (local) ──► Phase 3 Cloud alpha (invite-only)
                                                        │
                                                        ▼
                                      Phase 4 Community & trust ──► Phase 6 Public release
Phase 5 Research intelligence — a parallel track, each item gated on data rights
Phase 7 Advanced research — only on permitted data, EGX first
```

1. **Cloud alpha comes before community and trust.** Contributors cannot
   reach a site that runs on the owner's Mac, and the trust machinery needs
   real reviewers to calibrate. Open sign-up still waits for Phase 4: until
   then the cloud alpha is invite-only.
2. **Research intelligence is a parallel track, not a phase.** The MVP needs
   only what already exists (reader v1, the event bridge). Each research item
   ships behind the display-rights gate (F2) and joins the website when its
   data may be shown.
3. **Licensing moves to the front.** What OMIE may *display* decides what the
   MVP can show, so it is a Foundation item (F2), not a release chore.

## The 2027 plan — 2026-11-07

**[`docs/ROADMAP_2027.md`](docs/ROADMAP_2027.md) is now the operative plan**: the
measured hurdle (T-bills beat the EGX 30 in 59% of 12-month windows since
2008), the thesis in evidence order (value with quality switched to cash,
dividends, pre-registered events, loss avoidance, Younit execution), four
phases with numeric gates and kill criteria, the monthly scoreboard, the
open owner decisions and the handoff for the next session. The sections
below record how the project got here.

## Direction change — accepted 2026-11-04 (ADR 0052): AI agents as the owner's advisor

OMIE heads towards AI agents that read the filings and the news and advise
the owner like a right hand: buy, avoid or hold, with reasons. **They never
trade**, and every call is scored by the prediction journal
([ADR 0052](docs/adr/0052-the-ai-advisor.md)).

| order | step | state |
|---|---|---|
| AI-1 | **Advisor on demand**: stock dossier, advice, every buy/avoid recorded and scored against cash after 20 sessions (`/omie-advisor`, `trader.advisor`) | ✅ 2026-11-04 |
| AI-2 | **Nightly advisor**: advice on every holding and the top of the value screen, written into the morning brief | ⚪ owner to choose how it runs (scheduled Claude Code run, or the Claude API) |
| AI-3 | **News agent**: reads every EGX disclosure the daily capture holds, types the event, calls its effect, each call journal-scored | ⚪ after AI-2 |
| AI-3b | **ESTHMR acquisition** (ADR 0053): OMIE-planned MCP calls, events with original links, yield per call (`/omie-acquire`, `news.mcp_intel`); pilot 2026-11-07 | ✅ built; daily runs need a Claude session (owner to choose how it is scheduled) |
| AI-4 | **Research agent**: explains why each cheap stock is cheap from statements and filings | ⚪ grows with R-B (financial statements) |

The research-first order below still governs the data and evidence work; the
advisor is built on it, and its advice gains weight only through its record.

## Direction change — accepted 2026-10-30 (ADR 0050): research first, trading second

**This section governs the order of work; the phases below keep their
content but follow it.** OMIE is a market and company intelligence engine
first ([ADR 0050](docs/adr/0050-research-first-trading-second.md)). It was
prompted by [`RESULTS_MARKET_DRIVERS_2026.md`](docs/research/RESULTS_MARKET_DRIVERS_2026.md):
most movement is company-specific, and only one signal of 48 survived, provisionally.

| order | track | output | state |
|---|---|---|---|
| R-A | **Global Research Atlas**: methodologies, replication evidence, repositories, datasets, signal catalogues, testing protocol | a fixed catalogue of candidate hypotheses, each with source, rule, data needed and evidence class | ✅ first edition 2026-10-30: [`docs/research/atlas/`](docs/research/atlas/README.md), 91 hypotheses. JKP Egypt factors show fundamentals hold and price-only factors are weak, so **R-B financials is now the top data priority** |
| R-B | **Company Intelligence**: historical disclosures, financials, corporate actions, business facts | a dated timeline for every EGX company | ⚪ gated on data access (disclosure history; D7) |
| R-C | **Signal Discovery**: fundamental, technical, macro, event-driven, cross-sectional, in pre-registered batches | signals ranked by evidence, not popularity | 🟡 first batch done (48 tests, `RESULTS_MARKET_DRIVERS_2026.md`) |
| R-D | **Predictive Research**: lead time, horizon, probability, failure conditions | a forecasting report card (calibrated ranges, journal-scored) | ⚪ |
| R-E | **Portfolio and protective tools**: sizing, costs, risk, regime, allocation | — | 🟡 Eye, pre-trade check, journal exist |
| R-F | **Trading interface**: only for strategies that passed historical and out-of-sample validation | — | paused |
| R-G | **Public intelligence platform**: website, mobile, community, API | — | gated on D1/D2/D14 (Phases 2–6 below) |

**Paused:** new trading features (track X below). The existing Eye, scanner,
pre-trade check and journal are maintained.

**Standing rules:**
* AI agents may research and explain; only the deterministic statistics can
  declare a signal valid.
* Worldwide evidence is not proof for Egypt.

## Direction change — accepted 2026-10-27 (ADR 0048), now ordered by ADR 0050

OMIE gains a **trading module** as part of the platform — feature-benchmarked
against Jake Schincariol's Day Trader (an AI-skills pack; OMIE copies its
capabilities, not its format), adapted to EGX and built on OMIE's data layer: design in
[`docs/design/egx-trader.md`](docs/design/egx-trader.md). Daily-data features
(news, insiders, scanner, exit, risk, budget, daily Time Machine, alerts,
paper journal) are feasible now; minute-bar features are not (no permitted
intraday stock data); nothing executes orders.

**Application layer — first vertical slice built 2026-10-27** (`apps/web`:
FastAPI + Jinja2 over a separate local PostgreSQL 16 application database,
Alembic migrations, scanner → signal evidence → plan builder → paper journal,
Arabic/English; owner-only on 127.0.0.1, no public mode; 10 tests on a
throwaway PostgreSQL). **Backfill** now resumes across days and shares a lock
and a 40-request daily budget with the daily collector; the first batch was
refused by EGX at request 3 and stopped as designed.

**X3 scanner — first increment built 2026-10-27** (`packages/trader`, 15 tests;
first real scan: 0 of 124 pairs survive false-discovery control). It slots in as a new track **X** after F1, ahead of the website: X1 data
(backfill, OHLC, tiers) → X2 news + insiders → X3 scanner → X4 exit/risk/budget
→ X5 Time Machine (pre-registered validation first) → X6 alerts → X7 journal.
The community website (Phases 2–4) continues afterwards and shows only the
research parts.

| id | decision | recommended default |
|---|---|---|
| D12 | Allow recommendations and signals | **decided 2026-10-27: yes** ([ADR 0048](docs/adr/0048-recommendations-and-signals-are-in-scope.md)); every signal carries its evidence; research stays neutral |
| D13 | Order execution | none; paper journal only |
| D14 | Publishing trade calls to others | not without Egyptian legal advice and, likely, an FRA licence |

Evidence that shapes this: standard warning signals did **not** anticipate the
Sep–Oct 2026 fall ([`RESULTS_WARNING_SIGNALS_2026.md`](docs/research/RESULTS_WARNING_SIGNALS_2026.md)).

## Phase 1 — Foundation 🟡

Goal: the true state is known, existing work is protected, and the data and
licensing risks that would block a website are resolved or explicitly scoped.

| id | work | status | acceptance |
|---|---|---|---|
| F1 | **Protect work.** Commit the 11 uncommitted changes (news package, filing statements, period fix) as two local commits; keep the verified 2026-10-18 backup; add a private remote backup | ⛔ owner approval | `git status` clean; backup restores to an identical tree |
| F2 | **Display-rights gate.** Per-source matrix of what may be *shown publicly*, enforced in code (every record carries `display_rights`) | ⚪ design in [`ARCHITECTURE.md`](ARCHITECTURE.md) §6; ⛔ owner decisions D1–D3 | no page can render a `private` record — proved by tests |
| F3 | **Repository hygiene.** Move ~75 ignored probe scripts and captures out of the repository root (including `egx.cookies`) into a private archive; nothing deleted | ⚪ ⛔ owner approval | root holds only project files; archive checksummed |
| F4 | **Data provenance.** Import staged captures routinely; corporate-action ledger + quarantine; FX dating | ✅ mostly (FX ADR 0047, quarantine, ledger); 🟡 staged 2026-10-18 not yet imported | import step in the daily routine; quarantine rebuilt after each price update |
| F5 | **Quality baseline.** 1,558 tests, strict mypy, licence gate, run before every commit | ✅ (verified 2026-10-19) | the three gates green on `main` |
| F6 | **One set of planning documents** | ✅ this change | old plans link here; no duplicated roadmap |
| F7 | **Branch.** Fast-forward `main` to `provider-and-filing-intelligence` (main is 10 commits behind, 0 ahead) | ⛔ owner approval | one integration branch |

**Exit criteria:** F1, F2 (decided and specified), F3, F7 done; gates green.

## Phase 2 — Working MVP, running locally ⚪

Goal: the smallest end-to-end product. **A permitted source or an invited
contributor's submission flows through capture → extraction → validation →
a dated event record → a public-style event page with its evidence.**

| id | work | builds on | acceptance |
|---|---|---|---|
| M1 | Web app skeleton: `apps/web`, FastAPI + server-rendered Jinja2 + HTMX, Arabic (RTL) and English, mobile-first CSS | — | renders on a 360 px phone and desktop; `dir="rtl"` correct |
| M2 | Application database: SQLAlchemy + Alembic, SQLite locally (Postgres in Phase 3) — sources, items, submissions, claims, events, evidence, validations, corrections, audit log | `news.model` | migrations run from empty; schema documented |
| M3 | Ingestion job: EGX disclosures into the app DB with `display_rights` | `news.catcher` (built) | daily run recorded in source health; one request/day, stop on block |
| M4 | Submission flow (invite-only): URL + claim + optional note, captured as an item with first-seen time | `news.store` | a submission is readable as an item with provenance |
| M5 | Validation v1: an official disclosure with the same ISIN and a compatible event type within a time window *corroborates*; otherwise *unverified*; official sources are *official* | `news.reader`, `news.bridge` | each status has a test; nothing is "verified" without a linked official record |
| M6 | Event record: four dates, evidence links, status, correction history | `news.bridge` (built) | a correction creates a new version and the page shows both |
| M7 | Pages: latest events, event page, company timeline, source health, submit, owner review | M1–M6 | the end-to-end test below passes |
| M8 | Research context v1 on the event page: how often this event type occurred for the company and the market (counts from the disclosure history, dated), and links to relevant pre-registered studies | disclosure history | shows sample size and date range; respects F2 |

**End-to-end acceptance test (automated, synthetic):** a contributor submits
"Company X announced a rights issue" with a link → the item is stored with
first-seen time → the reader extracts ISIN, type, date and figure → an official
disclosure (fixture) corroborates it → the event page shows the claim, both
sources, four dates, status *corroborated*, and the base-rate context — and a
second test proves a `private` record never renders.

**Milestone M-1 "first event card":** one real EGX disclosure visible on the
owner's local site with evidence. **Milestone M-2 "MVP demo":** the
end-to-end test passes and a submission is corroborated live.

**Blockers:** F2 decisions (what may be displayed); approval to schedule the
EGX disclosure capture (D5).

## Phase 3 — Cloud alpha, invite-only ⚪

Goal: the website and jobs run without the owner's Mac, for invited users.

| id | work | default (recommended) | acceptance |
|---|---|---|---|
| C1 | Containers | one image, two processes: `web` and `worker` | `docker compose up` locally reproduces production |
| C2 | Hosting | a no-cost always-free VM (e.g. Oracle Cloud Free Tier, ARM) with Docker Compose and Caddy (automatic TLS); a ~€5/month VPS as the fallback — **requires the owner's account and approval** | site reachable over HTTPS |
| C3 | Database | PostgreSQL in the same Compose stack; Alembic migrations | migrations idempotent; data survives restarts |
| C4 | Secrets | environment files outside the repository, root-only; never in images or logs | secret scan of image and repo clean |
| C5 | Scheduled jobs | the worker's scheduler replaces `launchd`; same stop-on-block rules | 14 consecutive days of runs recorded |
| C6 | Monitoring | health endpoint, external uptime check (free tier), job-failure email, source-health page | a forced failure alerts within one hour |
| C7 | Backups | nightly `pg_dump` + raw documents to object storage, 30-day retention, encrypted | **a restore drill** rebuilds the site from backup |
| C8 | Access | invite-only accounts (email magic link), TLS everywhere, admin protected | no anonymous write endpoint exists |
| C9 | Private research data | EGX-derived data stays out of the public site; whether it may live on the cloud host at all is decision D4 (ADR 0046 says "the owner's machine") | ADR amendment recorded before any EGX data leaves the Mac |

**Milestone C-1 "Mac-off week":** seven days with the Mac off: jobs ran,
the site served, a backup was taken and restored.

## Phase 4 — Community and trust ⚪

Design: [`COMMUNITY_TRUST.md`](COMMUNITY_TRUST.md). Open sign-up is allowed
only when this phase's acceptance criteria hold.

| id | work | acceptance |
|---|---|---|
| T1 | Contributor accounts, profiles, terms of use, privacy notice (Egypt's Personal Data Protection Law 151/2020), content licence for contributions | legal pages published; consent recorded |
| T2 | Evidence standards and claim lifecycle | every public claim has a status and evidence tier |
| T3 | Independent review: random assignment, blind to submitter, quorum, conflict-of-interest declaration | no one reviews their own or a declared-conflict claim |
| T4 | Reputation from resolved outcomes (calibrated accuracy, evidence quality, per domain, decaying) — never from votes | reputation predicts accuracy on held-out claims |
| T5 | Corrections and disputes with a public log | every change to a public claim is visible with reason |
| T6 | Moderation: queues, sanctions ladder, appeals, transparency report | moderation actions logged and appealable |
| T7 | Anti-spam: rate limits, probation for new accounts, link and duplicate checks | simulated spam wave contained in tests |
| T8 | Anti-manipulation: coordination and burst detection, quarantine of unverified claims about a single stock, no amplification before corroboration | simulated coordinated campaign never reaches a public page |

**Milestone T-1 "first invited contributors":** 5–10 invited contributors,
100 resolved claims, reputation calibration measured. **Milestone T-2 "open
sign-up".**

## Phase 5 — Research intelligence (parallel track) 🟡

Each item feeds the website only through the F2 gate.

| id | work | status | next acceptance |
|---|---|---|---|
| R1 | News Catcher/Reader | 🟡 built and tested (26 tests); one genuine EGX sample validated; not scheduled | event-type precision ≥ 95% on a hand-labelled sample of 200 EGX disclosures; Masrawy/Mubasher classified (D6) |
| R2 | Filing extraction, Arabic/English | 🟡 digital path built (11 tests); scanned path measured 0/11 | ≥ 90% exact match on ≥ 10 text-native filings — needs documents (D7) |
| R3 | Corporate-actions coverage | 🟡 ledger + quarantine; 2 splits recovered; IEEC, POUL, 2008 break open | ledger auto-fed from EGX capital-change disclosures; every quarantined session explained or justified |
| R4 | Event detection | 🟡 reference-change detector built; disclosure events via the bridge | first live reference-change events from consecutive `stock-info` captures |
| R5 | Statistical impact studies | ✅ engine; four pre-registered studies run (mostly null) | each new study pre-registered; results published as aggregates only unless licensed |
| R6 | Company-exposure mapping | 🟡 market-side study null; fundamentals side blocked on R2 | exposure from filed segment/currency data for ≥ 20 companies |
| R7 | Macro inputs | 🟡 IMF + World Bank in the store; FRED/EIA need owner keys (D8) | FRED H.4.1 series in the store |
| R8 | Warehouse debt | ⚪ view specs + rebuild, store bridge, tie-break counter; 179 securities' price history to backfill | `omie-warehouse db rebuild` reflects every silver/gold dataset |

## Phase 6 — Public release ⚪

| id | work | acceptance |
|---|---|---|
| P1 | History rewrite — rehearsed and validated 2026-10-18 (227 values redacted, current tree byte-identical) | rewrite applied only after owner approval; backup verified first |
| P2 | Author identities in history (D9) | one public identity, or as decided |
| P3 | `LICENSE` copyright line (template placeholder today), `SECURITY.md`, `CONTRIBUTING.md` (DCO, per `GOVERNANCE.md`), code of conduct | files present and consistent |
| P4 | Data-free verification: no vendor or EGX data, secrets or personal data in any reachable object | independent scan clean |
| P5 | Public website launch | Phase 4 exit criteria met; F2 display rights hold |

The repository may be published before the website if the owner wishes; it
depends only on P1–P4.

## Phase 7 — Advanced research ⚪

* **Order flow** (volume profile, footprint, delta, absorption): code exists
  and is locked; it opens only with a permitted trade-level source
  ([`docs/data-sources/mubasher-orderflow.md`](docs/data-sources/mubasher-orderflow.md),
  [`docs/data-sources/egx-news.md`](docs/data-sources/egx-news.md)).
* **Other markets** only after EGX meets: ≥ 6 months of uninterrupted
  capture, R1 and R2 acceptance met, and Phase 4 live.

## Owner decisions, with recommended defaults

| id | decision | recommended default |
|---|---|---|
| D1 | What may the public site show from EGX disclosures? | metadata only (company, type, time, link to the official page), no text, no prices — and write to `info@egx.com.eg` for permission |
| D2 | EGX price-derived research on the public site? | not until permission or an EGID licence; aggregates in research notes only |
| D3 | Licence for community contributions | contributors grant OMIE a CC BY 4.0 licence to their own text; links to third-party content, never copies |
| D4 | May EGX-derived private data live on a cloud server? | keep it on the Mac until ADR 0046 is amended; the cloud runs the community product |
| D5 | Schedule the EGX disclosure capture? | yes — 1 request per day, existing stop-on-block rules |
| D6 | Open Masrawy/Mubasher feeds once to classify them? | yes, metadata only |
| D7 | Source of text-native filings | owner supplies 10 PDFs, or approves `data.feedgfm.com` after its terms are read |
| D8 | FRED and EIA keys | owner sets them locally; never in chat or the repository |
| D9 | Author identity for public history | one project identity |
| D10 | Hosting account | an always-free VM; no paid service without approval |
| D11 | Official macro events (CBE, CAPMAS, fuel) | manual entry by the owner, recorded with first-seen time |

## Exact implementation order

1. F1, F7, F3 (approvals only), then F2 specification.
2. M2 → M1 → M3 → M4 → M5 → M6 → M7 → M8, each with its tests.
3. C1 → C3 → C4 → C2 → C5 → C7 → C6 → C8 → Mac-off week.
4. T1 → T2 → T7 → T3 → T5 → T6 → T4 → T8 → invited contributors.
5. R1 → R4 → R3 → R2 → R6 → R5 → R7 → R8 alongside, as data rights allow.
6. P1–P4 when the owner chooses; P5 after Phase 4.
