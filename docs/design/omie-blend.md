# OMIE as a blend: agents in, results out (design, 2026-11-14)

Owner's drawing (2026-11-14): several AI agents feed one box, "OMIE blend", which
delivers results. This document fixes how, so it can be built task by task.

```
  FUNDAMENTALS     NEWS & EVENTS     MOVEMENT & VOLUME     MACRO & CASH
   (statements)    (disclosures)     (price, flows)        (T-bills, FX)
        │                │                  │                    │
        └──────── findings: one shared format, each with its source ┘
                                   │
                         ┌─────────▼──────────┐
                         │     OMIE BLEND      │  code, rules fixed in advance:
                         │  case file per stock│  value + quality, events, risk,
                         │  + the Time Machine │  cash vs stocks; no model sets
                         └─────────┬──────────┘  a number or a weight
                                   │
                ┌──────────────────┼────────────────────┐
           DAILY BRIEF      RANKED LIST +          PAPER PORTFOLIOS
          (what changed)    EVIDENCE CARDS         + JOURNAL SCORING
                                   │
                         every call scored after 20 sessions;
                         an agent's influence is earned by its record
```

## The rule that makes it trustworthy

Agents **gather and explain**; code **calculates**; the journal **grades**. A model
never supplies a figure, a weight or a verdict (ADR 0050/0052). An agent's output is
a *finding*, never a number it made up.

## The finding (the one format every agent writes)

| field | example |
|---|---|
| isin, ticker | EGS60121C018, COMI |
| kind | `fundamental`, `event`, `movement`, `macro` |
| claim | "operating cash flow below net income for 2 years" |
| figures | `{"cfo": 1.2e9, "net_income": 2.0e9}`, from code only |
| known_at | when the market could know it (no look-ahead) |
| source | URL or file + SHA-256 |
| evidence tier | direct / indirect / none (as `trader.intel`) |

Stored in one table, `silver/findings`; the blend reads only this table.

## The four agents

| agent | reads | code it calls | exists today |
|---|---|---|---|
| **Fundamentals** | Mubasher statements (owner's browser capture), EGX filed results | `filed_earnings`, combine table (next task), value + quality | data arriving tonight; engines partly built |
| **News & events** | EGX disclosures (nightly archive), ESTHMR via MCP (reading only, never into scores, ADR 0053) | `trader.intel` (explain moves, themes), corporate-action checks | `/omie-agent` built |
| **Movement & volume** | EGX daily stock info, investor flows, adjusted prices | movers, unusual volume, breadth, trend guard | in the Eye; to be emitted as findings |
| **Macro & cash** | T-bill auctions, FX, reserves, CPI | cash switch engine, T-bill benchmark | engines built; forward tracking |

A fifth, the **advisor** (`/omie-advisor`), sits *after* the blend: it reads a
stock's case file and writes the 11-part evidence card in plain words.

## The blend (code, not a model)

1. **Case file per stock:** every finding for it, newest first, with sources.
2. **Scores by registered rules:** value + quality rank (to be pre-registered),
   event flags (traps, corporate actions), risk (drawdown, liquidity, sector cap),
   cash or stocks (T-bills are the default).
3. **The Time Machine** checks any rule on history before it may influence money.
4. **Weights are earned:** a signal family enters the ranking only after it passes
   its backtest and its live journal record; until then it is shown, not used.

## Results

* **Daily brief:** what changed, per holding and per candidate.
* **Ranked list with evidence cards:** the top candidates, each with every finding
  behind it and its sources.
* **Paper portfolios + journal:** every call recorded before the outcome and scored;
  the monthly scoreboard says whether the whole machine beats T-bills.

## Build order

1. Combine table (fundamentals per company-year, publication dates, EGX cross-check).
2. The `findings` table and format; the movement and macro code emitting findings.
3. Value + quality: rules registered, then tested in the Time Machine.
4. The blend's case file and ranked list; the advisor reads it.
5. Nightly run: capture → load → findings → blend → brief, with no one at the keyboard.
