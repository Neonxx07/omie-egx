# The EGX intelligence agent

**2026-11-06.** Adapts Jake Schincariol's Day Trader pack
([`day-trader-skill`](https://github.com/Jakeschincariol/day-trader-skill), MIT,
commit `3d0f4ef`, re-read in full today) into one research agent for the
Egyptian Exchange, built on OMIE. Governing question: **does the capability
help find better EGX opportunities, earlier, avoid losses or improve returns
after costs?** If not, it is not built.

## 1. The Day Trader pack, assessed

**What it is.** 11 Claude skills (`SKILL.md` + one stdlib Python tool each,
~13k lines with tests) over free US data: Yahoo charts, Nasdaq symbol lists,
SEC EDGAR, the House Clerk. Skills hand off through files in a `trader/`
folder: scanner → news → entry → exit → timemachine → budget → risk →
broker, with alerts while a trade is open and news / analyst / pelosi on a
schedule. No memory beyond those files; no learning loop; the "agent" is
Claude reading each skill's instructions and running its tool.

| skill | for OMIE | why |
|---|---|---|
| scanner (ORB, flags, oversold) | **modify**: daily setups exist (`trader.scan`) with false-discovery control Jake lacks; intraday ORB **rejected** | no permitted intraday EGX stock data; Batch 1: no price signal survives a ~1.2% round trip |
| news (headlines, 8-Ks, the day's move) | **adopt the idea, rebuilt** as move explanation with evidence tiers and timing | Jake lists news beside the move; it never asks whether the news came *before* the move or whether the market explains it |
| entry (bar-by-bar trigger) | **reject** | intraday, day-trading; not OMIE's edge |
| exit, budget, risk | **already in OMIE** (`trader.check`, `sizing`, `costs`) with EGX rules | — |
| timemachine | **defer** | i.i.d. resampling, no costs; a daily block-bootstrap version waits for full price history (roadmap X5) |
| broker | **reject** | no EGX broker API; the owner trades at their broker |
| alerts | **defer** | end-of-day only on EGX; the nightly brief already rings |
| analyst (XBRL facts) | **modify**: EGX has no XBRL; results forms (`statement_announcements`) and statement PDFs instead | — |
| pelosi (Congress trades) | **modify** → EGX insider/treasury disclosures | the reader types them; history not yet backfilled |

**Good in the pack:** plain tools, offline tests on real fixtures, the user's
"yes" before any order, honest "close to a coin flip" verdicts. **Missing
for an investment researcher:** point-in-time discipline, corporate-action
handling, base rates and multiple-testing control, a record of its own
predictions, fundamentals, and any notion of *why* a price moved.

## 2. The agent

**One agent with deterministic tools, not several cooperating agents.** The
binding constraint is data (prices for 47 of ~225 stocks, disclosures since
2026-10-18), not reasoning. More agents would add cost, latency and
confident error without adding facts. A second agent is justified only when
a task needs independent judgement (e.g. an adversarial reviewer of a
thesis) and has data to judge with.

```
                         ┌──────────────────────────────────────────────┐
  owner asks ───────────▶│  omie-agent (Claude, .claude/skills)          │
  "why did X move?"      │  investigates · reads disclosures (AR/EN) ·   │
  "opportunities?"       │  connects evidence · writes thesis · labels    │
                         │  fact / interpretation / hypothesis            │
                         └──────┬───────────────────────────────▲────────┘
                     runs tools │ (never computes a number)     │ printed facts
                                ▼                               │
  ┌───────────────── deterministic layer (Python, tested) ──────┴──────────┐
  │ trader.intel      explain · movers · themes · precursors      (new)    │
  │ trader.value      the undervaluation screen + trap flags      (reused) │
  │ trader.forecast   calibrated 80% ranges, fall probabilities   (reused) │
  │ trader.advisor    a call → journal prediction                 (reused) │
  │ trader.journal    record before outcome, score, verdicts      (reused) │
  │ trader.paper      live paper portfolio + daily assessment     (reused) │
  └────────────────────────────────┬───────────────────────────────────────┘
                                   │ reads (no EGX request)
  ┌────────────────────────────────▼───────────────────────────────────────┐
  │ egx_data: market-watch & stock-info daily captures · EGX price history │
  │ · results archive · disclosures (news store) · corporate actions &     │
  │ quarantine · EGX 30 / EGX 70 · macro (CBE/IMF rates, CPI, FX, World    │
  │ Bank commodities) — all collected by OMIE's existing jobs              │
  └────────────────────────────────────────────────────────────────────────┘
```

**Explaining a move** (`trader.intel.explain`), fixed rules in order:

```
move into day D ──▶ mechanical?  quarantine · vendor split/bonus ex-date ·
                    │            listed-shares change · beyond EGX's 20% limit
                    │ yes ──▶ "mechanical: not a move to explain"
                    ▼ no
             market explains ≥ half (same sign)?  ──▶ market-wide  (indirect)
             sector peers' median explains ≥ half? ──▶ sector-wide (indirect)
             otherwise                             ──▶ company-specific
                    ▼
             company disclosures, D−3 .. D:  before the 14:30 close ──▶ direct
                                             after the close        ──▶ "after" (never a cause)
             nothing at all ──▶ "OMIE holds nothing that explains this"
                    ▼
             long history? similar past moves, and what followed (described, not forecast)
```

**Themes** (`trader.intel.themes`): a three-word topic shared by several
movers' direct disclosures, which EGX's sector labels can split apart.

**Learning loop:** every buy/avoid is a journal prediction before the
outcome (`advisor:buy` / `advisor:avoid`, vs cash over 20 sessions, bar =
the stock's own history); the journal scores it and its verdict governs
(ADR 0049). The paper portfolio measures the value strategy itself. The
explanation rules are scored by `omie_intel.py eval` against corporate
actions documented from EGX filings. Rules change only in code, with tests,
never by editing a past record.

## 3. Components

**Reused:** the warehouse and its daily captures, `trader.value`,
`trader.forecast`, `trader.journal`, `trader.advisor`, `trader.paper` and its
monitor, `trader.data`, the news store and reader, the corporate-action
tables and quarantine, `omie_advise.py`, the Eye.

**New (2026-11-06):** `trader/intel.py` (explain, movers, themes,
precursors; 11 tests), `tools/omie_intel.py` (real-data tools and `eval`),
`.claude/skills/omie-agent/SKILL.md` (the agent's workflow and rules).

## 4. Evaluation on real OMIE data (2026-11-06)

| measure | result |
|---|---|
| corporate actions documented from EGX filings, on EGX's raw prices, called mechanical | **5 of 5** from independent rules (3 rights issues, 2 splits). First version: **1 of 5**: the other four would have been "explained" as real moves; fixed with vendor split tables and the 20% limit rule. Small sample, all large actions |
| 200 moves (10 biggest liquid moves × 20 sessions) | 90% company-specific, 10% sector-wide |
| strongest evidence, 150 moves since disclosures were first captured | **none 74%**, direct 15%, indirect 11%: most moves are not explained by data OMIE holds, and the agent says so |
| latency | ~0.5 ms per explanation; a full `movers` run ≈ 0.5 s; deterministic, no model cost. The agent's own reading and writing runs on the owner's Claude subscription |
| precursors, 44 long histories, 3,004 moves beyond 3σ | volume >2× median in the 5 prior sessions: lift 1.22×; 5-session run-up >5%: 1.39×; fall >5%: 1.35×. Weak, undirected, exploratory |

**Example: 2026-11-05.** Five fertilizer and chemical makers rose 7–20%
(FERC, SMFR, EFIC at the 20% limit). `movers` found the THEME: nine
companies had filed "natural gas supplies" releases on 2026-11-03. **Facts:**
all nine fell 0.2–6.1% on 2026-11-02, *before* the releases (EGX 30 −0.7%);
the stored text does not state the releases' content (in PDF attachments);
the 5 Nov surge had no company disclosure before the close. **Hypothesis
(unverified):** a supply disruption priced on 2 Nov and eased by 5 Nov
through news OMIE does not capture. Test: the release PDFs, ministry or
press statements.

**Example: opportunities.** The cheapest unflagged stocks (LCSW, EGBE,
SAUD, QNBE, MASR) carry no long price history, so no range, downside or
scorable call; MASR's +623% profit raised a one-off RISK. Of the scorable
ones, the agent declined ASCM (standalone losses vs consolidated profit) and
CEFM (FY profit up 45% while 9-month profit fell: a Q4 jump), and recorded
**one call: buy OLFI at 55%** (P/E 9.0 vs sector 26.3, H1 profit +6%,
dividend yield 9.1%), against a bar of 37%, scored after 20 sessions.

## 5. Limitations and blockers

1. **Price history: 47 of ~225 stocks.** Most opportunities cannot be
   scored, given a downside range, or studied before 2026-10-08. The binding
   constraint (opportunity #1: EODHD trial ready, key absent).
2. **Disclosure history starts 2026-10-18** (results back to 2024 Q3). The
   explanations, themes and any disclosure-pattern research are thin until
   the archive backfill covers sections 3–8 (corporate actions, assemblies,
   insider trades).
3. **Disclosure content is often in PDF attachments** on `www.egx.com.eg`,
   outside OMIE's automated scope (ADR 0046). The agent sees titles, not
   what a release says.
4. **No news beyond EGX disclosures.** Ministry statements, press, rumour:
   the 74% "none" is partly this.
5. **Macro is monthly** (rates, CPI, FX to 2026-10, commodities): useless
   for explaining a single day's move; fine for regime research.
6. **Precursor lifts are undirected and small**, and every profile is
   exploratory until pre-registered.
7. **Correctness of causal claims cannot be scored automatically.** Only the
   mechanical rule has an answer key.

## 6. Next steps, by expected investment value

1. **Full price history** (EODHD trial → paid month if it passes): unlocks
   scorable calls, downside ranges and backtests on the whole value screen.
2. **Disclosure archive backfill**, sections 3–8, from EGX's news-search
   (as for results): disclosure-pattern research, insider and buyback
   events, dividend history, share counts.
3. **Pre-register "a disclosure theme across ≥3 companies"** as an event
   study once months of disclosures exist. Today's example is one case.
4. **Nightly movers in the brief** (deterministic, no model cost): the
   owner sees each day's biggest moves explained, mechanical ones removed.
5. **A permitted news source** (licensed, or with terms that allow it) to
   cut the "none" share. Only if it measurably raises direct coverage.

**Not built, and why:** intraday entry/ORB (no data, no surviving signal);
a broker connector (none for EGX, and the owner trades); a multi-agent
"trading desk" (adds cost and confident error without adding facts);
Kronos-style price forecasting (price-only evidence is weak in Egypt).
