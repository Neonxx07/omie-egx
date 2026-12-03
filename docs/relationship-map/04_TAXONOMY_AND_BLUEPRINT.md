# 04–05 — Taxonomy and relationship-spider blueprint

**2026-10-09.** Deliverables 4 and 5. The machine-readable source of truth is
[`relationships.json`](relationships.json) — 30 nodes, 26 edges. This page
explains it and draws it. If they disagree, the JSON wins.

## 1. Taxonomy [proposal]

### Node kinds

| kind | meaning | examples |
|---|---|---|
| `indicator` | a published statistic, usually with a publication lag | Fed assets, Egypt CPI, reserves |
| `policy_rate` / `rate` | an interest rate | Fed funds, CBE corridor, US 10y real yield |
| `fx` / `fx_index` | an exchange rate or index | EGP per USD, broad USD index |
| `commodity` | a traded commodity price | gold, Brent, wheat |
| `crypto` | crypto price or supply | BTC, stablecoin supply |
| `index` / `sector` | an equity aggregate | EGX30 (EGP and USD), EGX banks |
| `company` | one listed security, keyed by **ISIN** | COMI, JUFO … |
| `flow` | who bought and sold | foreigners' net T-bill and share trading |
| `event` | a dated occurrence | EGP devaluations, results announcements |
| `derived` | computed from other nodes, always labelled | US net liquidity proxy |
| `pattern` | a repeating behaviour with a hit rate | Thursday effect |

### Layers (left to right in the diagram)

global liquidity → global rates & FX → commodities & crypto → Egypt FX & rates
→ Egypt macro & flows → EGX market → EGX sectors → EGX companies

### Evidence classes (each edge has exactly one)

| class | claim it licenses | promotion rule |
|---|---|---|
| **M** mechanical | "is equal to, by construction" | must verify numerically on OMIE data; a failure means a data error |
| **E** economic | "a documented mechanism with a known sign" | stays E until tested; then gains S or C evidence |
| **S** statistical | "moves with, measured, no causal claim" | needs out-of-sample repetition and a trial count |
| **C** causal | "caused, under stated identification" | needs a dated shock or equivalent design |
| **H** hypothesis | "plausible, untested" | must name the data that would test it |

Status is separate from class: `verified_in_omie`, `literature`,
`unverified`, `refuted_in_omie`. A refuted edge stays in the registry — a
known null is information.

## 2. Graph schema — DuckDB tables, no graph database [proposal]

```sql
CREATE TABLE rel_node (
  node_id     VARCHAR PRIMARY KEY,   -- 'usd_egp', or an ISIN for companies
  kind        VARCHAR NOT NULL,
  layer       VARCHAR NOT NULL,
  label       VARCHAR NOT NULL
);

CREATE TABLE rel_node_series (        -- how a node is observed
  node_id     VARCHAR REFERENCES rel_node,
  source      VARCHAR NOT NULL,       -- 'FRED', 'IMF', 'EGX BFF' ...
  series_id   VARCHAR,
  frequency   VARCHAR,
  publication_lag_days INTEGER,       -- conservative, used to lag tests
  condition   VARCHAR                 -- licence or access condition, if any
);

CREATE TABLE rel_edge (
  edge_id     VARCHAR PRIMARY KEY,    -- 'E4'
  from_node   VARCHAR REFERENCES rel_node,
  to_node     VARCHAR REFERENCES rel_node,
  via_node    VARCHAR,                -- optional intermediate
  evidence_class VARCHAR CHECK (evidence_class IN ('M','E','S','C','H')),
  expected_sign VARCHAR,
  horizon     VARCHAR,
  mechanism   VARCHAR NOT NULL,
  status      VARCHAR NOT NULL
);

CREATE TABLE rel_evidence (           -- one row per test ever run
  evidence_id VARCHAR PRIMARY KEY,
  edge_id     VARCHAR REFERENCES rel_edge,
  run_id      VARCHAR NOT NULL,       -- experiment_log: trial counting
  method      VARCHAR NOT NULL,       -- 'event_study', 'granger', ...
  sample_from DATE, sample_to DATE,
  regime      VARCHAR,                -- e.g. 'post-2024-float'
  n           INTEGER NOT NULL,
  effect      DOUBLE, ci_low DOUBLE, ci_high DOUBLE,
  p_value     DOUBLE, p_adjusted DOUBLE,
  out_of_sample BOOLEAN NOT NULL,
  verdict     VARCHAR NOT NULL,       -- supports | contradicts | inconclusive
  document    VARCHAR                 -- the write-up
);
```

Nodes and edges are **knowledge**, versioned in git as `relationships.json`
and loaded into DuckDB. Evidence rows are **results**, written by test runs
into the warehouse's gold layer and linked to the experiment log, so every
test counts toward the multiple-testing correction.

A recursive SQL query answers "what paths lead from X to company Y" at this
scale. A graph database becomes worth considering only if paths are queried
interactively over tens of thousands of edges — far beyond the registry's
expected size.

## 3. The network [proposal over verified data]

Solid line = verified on OMIE data or mechanical. Dashed = literature or
economic mechanism, untested here. Dotted = hypothesis.
**Green** verified · **amber** literature · **grey** unverified ·
**red** refuted.

```mermaid
flowchart LR
  subgraph G[Global]
    FBS[Fed balance sheet<br/>QE/QT] --> NL[US net liquidity]
    FF[Fed funds] -.-> USD[USD index]
    RY[US real yield] -.-> GOLD[Gold USD]
    USD -.-> GOLD
    BRENT[Brent]
    WHEAT[Wheat]
    SC[Stablecoin supply] -.-> BTC[BTC]
    NL -..-> BTC
    EM[EM equities]
  end
  subgraph EG[Egypt]
    FX[EGP per USD]
    DEV((EGP devaluations))
    CBE[CBE policy rate]
    CPI[Egypt CPI]
    RES[FX reserves]
    BOP[Remittances, tourism, Suez]
    TB[Foreigners' T-bill flows]
    GEGP[Gold EGP/gram]
  end
  subgraph X[EGX]
    E30[EGX30 EGP]
    E30U[EGX30 USD]
    BANKS[Banks]
    EXP[FX earners]
    IMP[Importers / food]
    RE[Real estate]
    RES_EV((Results announcements))
  end
  GOLD --> GEGP
  FX --> GEGP
  FX --> E30U
  FF -.-> TB
  TB -.-> FX
  BRENT -.-> CPI
  WHEAT -.-> CPI
  FX -.-> CPI
  BOP -.-> RES
  DEV -.-> E30
  DEV -.-> E30U
  CBE -.-> E30
  CBE -.-> BANKS
  FX -.-> EXP
  FX -.-> IMP
  CPI -..-> RE
  GEGP -..-> E30
  BTC -..-> X
  EM -.-> E30U
  RES_EV --> RES_EV

  classDef verified fill:#d6f5d6,stroke:#2e7d32;
  classDef refuted fill:#fbd5d5,stroke:#c62828;
  class GEGP,FBS,NL verified;
  class RES_EV refuted;
```

The diagram is drawn from the registry by hand for now; generating it from
`relationships.json` is a roadmap item, so it cannot drift.

## 4. Company exposure model [proposal]

The brief's key distinction is built into the model as two separate tables
that are **never merged**.

**`company_exposure_fundamental`** — what the company's economics say.
Sources: filings and disclosures.

| field | example |
|---|---|
| `isin`, `factor_node` | EGS…, `usd_egp` |
| `channel` | revenue_fx_share, fx_debt_share, imported_input_share, energy_cost_share, rate_sensitive_assets |
| `value`, `unit`, `period` | 0.62, share, FY2025 |
| `source_document`, `page` | filing URL, page 14 |
| `evidence_class` | M where read from a statement; E where inferred from the business |

**`company_exposure_market`** — how the share price has actually reacted.
Sources: returns, estimated.

| field | example |
|---|---|
| `isin`, `factor_node` | EGS…, `usd_egp` |
| `method` | regime beta with Dimson lags · event-study CAR around dated shocks |
| `regime` | post-2024-float |
| `beta` / `car`, CI, `n` | −0.31 [−0.52, −0.10], n = 410 |
| `run_id` | experiment log |

A company can carry a strong positive fundamental exposure and a negative or
null market reaction. That gap is itself a research output — it is either
mispricing, or a channel the model is missing.
