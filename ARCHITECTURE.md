# OMIE architecture

**2026-10-19.** How the website, backend, research engine, data pipeline,
databases, community layer and cloud deployment fit together. The existing
Python research engine is kept and wrapped, not rewritten. Plan:
[`ROADMAP.md`](ROADMAP.md). State: [`STATE_OF_PLAY.md`](STATE_OF_PLAY.md).
Component designs and decisions live in [`docs/`](docs/) and
[`docs/adr/`](docs/adr/) (47 ADRs) and are linked where relevant.

## 1. Shape

```
                        ┌───────────────────────── public ─────────────────────────┐
  browser (phone/desktop)  ──HTTPS──►  web (FastAPI + Jinja2 + HTMX, AR/EN)
                                          │  reads only through the display-rights gate (§6)
                                          ▼
                                   application services
                     submissions · validation · events · reviews · reputation · moderation
                                          │
                                          ▼
                              application database (PostgreSQL; SQLite locally)
                        ▲                                   ▲
         worker jobs ───┘                                   └─── findings (aggregates, with provenance)
   ┌──────────────── private ────────────────────────────────────────────────────────┐
   │ news catcher/reader · govdata · warehouse daily capture · pdf_reader + filings  │
   │ research engine: eventstudy · macro · research · microstructure · gold · core   │
   │ research warehouse: Parquet + DuckDB, bitemporal store — never served directly  │
   └────────────────────────────────────────────────────────────────────────────────┘
```

Two zones, one rule: **the public zone reads only the application database,
and only rows whose display rights allow it.** The private zone may hold
data OMIE may analyse but not publish (EGX under ADR 0046, personal-use news
metadata).

## 2. Website — `packages/web` (new, Phase 2)

* **FastAPI** with **server-rendered Jinja2 templates** and **HTMX** for
  partial updates. No single-page-app build chain: one language (Python),
  fast on low-end phones, simple to host. A JSON API (`/api/v1`) is exposed
  from the same services for future clients.
* **Languages:** Arabic and English, chosen per user; `dir="rtl"` layouts;
  numbers shown in the reader's preferred digits; dates with explicit time
  zones.
* **Styling:** a small CSS layer (e.g. Pico.css) with logical properties so
  RTL works without duplicated stylesheets.
* **Pages (MVP):** latest events · event page · company timeline · source
  health · submit · owner review. Phase 4 adds profiles, review queues,
  disputes and moderation.
* The Streamlit page (`apps/ui/app.py`) stays as an internal researcher tool;
  it is not the product website.

## 3. Application services and database

Services are plain Python modules in `packages/web` (later
`packages/platform` if they grow), using **SQLAlchemy 2** and **Alembic**.
SQLite (WAL mode) locally for the MVP; PostgreSQL from the cloud alpha. The
schema stays portable between the two.

| table | key columns |
|---|---|
| `sources` | name, kind, verdict, display_rights, evidence, health |
| `items` | source, source_item_id, version, url, language, title, summary, published_at, first_seen_at, content_sha256, display_rights |
| `submissions` | contributor, url, claim_text, note, submitted_at, item_id |
| `claims` | item_id+version, kind (reported_fact / extracted_claim), field, value, unit, status, evidence span, extractor_version |
| `events` | event_type, entity (ISIN), published_at, first_seen_at, event_at, effective_at, timestamp_basis, status, version |
| `event_evidence` | event_id, item_id, role (official / corroborating / contradicting) |
| `validations` | event_id, rule, outcome, decided_by (rule / reviewer), decided_at |
| `corrections` | event_id, from_version, to_version, reason, actor |
| `findings` | study, statement, sample size, interval, p-value, data range, display_rights, link to pre-registration |
| `audit_log` | actor, action, target, at, before/after hash |
| Phase 4 | `users`, `reviews`, `reputation_events`, `disputes`, `moderation_actions`, `reports` |

Times are stored in UTC with the source's stated offset kept beside them.
Nothing is updated in place where history matters: corrections and versions
are new rows.

## 4. Pipeline — existing packages, scheduled by a worker

| stage | package | state |
|---|---|---|
| capture of permitted sources, versions, first-seen, health | `news` (catcher, store) | tested; one genuine EGX sample |
| extraction of claims (AR/EN), ISIN check, event types, dates, figures | `news` (reader) | tested; v1.1 after the genuine sample |
| event records | `news.bridge` → `events` | tested |
| EGX market snapshots, prices, corporate actions | `warehouse` | runs (launchd, private) |
| government documents | `govdata` (fail-closed access registry) | tested; FRA blocked |
| PDF text, tables, OCR | `pdf_reader` | runs locally |
| statement facts, units, periods, validation | `filings` | tested; digital path only |

Design references: [`docs/design/news-and-filing-extraction.md`](docs/design/news-and-filing-extraction.md),
[`docs/architecture/filing-intelligence.md`](docs/architecture/filing-intelligence.md),
[`docs/DATA_ARCHITECTURE.md`](docs/DATA_ARCHITECTURE.md), ADRs 0043–0047.

## 5. Research engine — kept as is

`eventstudy` (market models, cleanliness, exposure, reference-change events),
`macro` (IMF, World Bank, distributed lags), `research` (catalog, lanes,
asset views), `microstructure` (gated order flow, liquidity), `gold`,
`inference`, and `core` (bitemporal store, numeraire, domain types). Studies
run as worker jobs and write **findings** — aggregates with sample size,
interval, data range and a link to the pre-registration — into the
application database. Per-security series stay in the private warehouse.

## 6. The display-rights gate

Every row that can reach a page carries `display_rights`:

| value | meaning | examples today |
|---|---|---|
| `public` | may be shown in full | contributors' own text (under the contribution licence), OMIE's own findings on open data (IMF, World Bank) |
| `metadata_only` | may show type, date, entity and a link to the original — no copied text or figures | EGX disclosures **if the owner decides D1 this way** |
| `private` | analysis only; never rendered | EGX prices and per-security series (ADR 0046), personal-use news metadata (Daily News Egypt) |

The value is derived from the source's access verdict and the owner's
decisions, never set by hand on a single row. Templates receive only objects
already filtered by the gate, and a test renders every page against a
database seeded with `private` rows and fails if any appears.

## 7. Community layer (Phase 4)

Accounts, review assignment, reputation, disputes and moderation as services
over the same database, following [`COMMUNITY_TRUST.md`](COMMUNITY_TRUST.md).
Reputation is computed from resolved outcomes by a worker job, never from
votes.

## 8. Deployment

| concern | local (Phase 2) | cloud alpha (Phase 3) |
|---|---|---|
| processes | `uvicorn` + the existing launchd job | Docker Compose: `caddy` (TLS) · `web` · `worker` · `postgres` |
| host | the owner's Mac | an always-free VM (recommended) or a small VPS — owner's account (D10) |
| jobs | launchd at 17:30 | the worker's scheduler; same politeness and stop-on-block rules |
| secrets | environment, OS keyring | env files outside the repo, root-only; never in images or logs |
| backups | the dated bundle + archive | nightly `pg_dump` and documents to object storage, encrypted, 30 days, restore drill |
| monitoring | source-health page | health endpoint, external uptime check, failure e-mails |
| private EGX data | stays on the Mac | stays off the public host unless ADR 0046 is amended (D4) |

Resource discipline continues to apply ([`docs/RESOURCE_BUDGET.md`](docs/RESOURCE_BUDGET.md)):
light jobs, polite collection, no heavy dependencies without need.

## 9. Security basics

Server-side sessions with secure cookies; CSRF protection on every form;
rate limits per account and per IP; a strict Content-Security-Policy; no
third-party scripts on pages that show user content; every write in the
audit log; least-privilege database roles; dependency licences checked by
`tools/license_gate.py`.
