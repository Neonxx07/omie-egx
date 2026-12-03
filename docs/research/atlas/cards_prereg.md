# Card situations: the registered list (C1, registered 2026-11-14)

**Written before any case is counted.** No situation, episode or outcome has been computed:
the whole-market daily history (Mubasher) is not loaded yet, and the case counter (C3) does
not exist. Rules come from roadmap §11a (rules 1–26); this file fixes the list of situation
types and the exact feature definitions. A change is a new version with new ledger rows.

**Addendum 1 (same day, before counting):** three RSI types D1, D2, U1 and two price features,
[`cards_prereg_addendum1_rsi.md`](cards_prereg_addendum1_rsi.md); the C3 run counts 13 types, 26 rows.

## 1. Features (roadmap §11a rule 2, made exact)

All on a session *d* for a stock in the pool, using only data known at *d*'s close (rule 7).
Prices: Mubasher back-adjusted closes and value traded (`silver/mubasher_daily`); fundamentals:
`silver/fundamentals_annual` with B2-VQ's known date (fallback rows: year end + 120 days).

| feature | levels | definition |
|---|---|---|
| **VQ** | cheap / middle / expensive | B2-VQ composite (addendum 2 §1) computed at the last month-end ≤ *d* over the B2-VQ eligible universe; thirds by rank (top third = cheap). A stock outside that universe has no VQ level. |
| **Profit** | up / down / turned_up / turned_down | latest known annual net income N₁ vs the year before N₀: up = N₁ > N₀ > 0; down = 0 < N₁ < N₀; turned_up = N₀ ≤ 0 < N₁; turned_down = N₀ > 0 ≥ N₁; otherwise none. In force until the next year becomes known. |
| **Trend** | above / below | close vs its 200-session simple average (needs 200 sessions). |
| **Stretch** | high / normal / low | close ÷ 50-session average − 1: > +15% high, < −15% low. |
| **Volume** | spike / normal | 20-session median value traded ≥ 3 × its 250-session median (needs 250 sessions). |
| **Insider** | buy / sell / none | net buy (sell) notices in the last 90 days ≥ 2 (EGX disclosure archive). Forward-only (§3). |

## 2. Pool

Rule 4: one pool of non-financial stocks passing B2-VQ's liquidity rule (60-session median
value traded ≥ EGP 1m, ≥ 80% sessions traded) and with no quarantined session in the last 60
(gold quarantine + unexplained Mubasher steps, task 015). **The financial pool is not
registered now**; it gets its own list later, so it adds no tests here.

## 3. The situation types

Ten types are tested on history; two are forward-only (no insider history yet). Expected
direction and the reason are stated so a type cannot change sides after counting.

| id | name on the card | levels (all must hold) | expects | why (prior evidence) |
|---|---|---|---|---|
| R1 | Cheap and improving | VQ cheap · Profit up · Trend above | rise | value + profit growth + trend agree (Asness et al. value-momentum; Piotroski) |
| R2 | Cheap turnaround | VQ cheap · Profit turned_up | rise | earnings turning positive in cheap stocks (Piotroski F-score's profitability legs) |
| R3 | Cheap pullback in an uptrend | VQ cheap · Trend above · Stretch low | rise | short-term reversal inside a long uptrend (Egypt contrarian studies; trend filter) |
| R4 | Volume breakout | Volume spike · Trend above · Stretch high | rise | OMIE market-drivers study 2026-10-30: breakout provisional |
| R5 | Growing in an uptrend | Profit up · Trend above · VQ not expensive | rise | earnings growth with price confirmation |
| F1 | Expensive and weakening | VQ expensive · Profit down · Trend below | fall | glamour + deteriorating fundamentals (Lakonishok–Shleifer–Vishny) |
| F2 | Turned to loss, falling | Profit turned_down · Trend below | fall | loss onset with price confirmation (distress literature) |
| F3 | Expensive and overstretched | VQ expensive · Stretch high | fall | run-ups in expensive names mean-revert (EGX contrarian evidence) |
| F4 | Cheap but collapsing | VQ cheap · Profit down · Trend below | fall | value trap: cheapness explained by decline |
| F5 | Speculative spike | Volume spike · Stretch high · VQ expensive or no VQ level | fall | retail-driven spikes in poor fundamentals reverse |
| I1 | Insiders buying a cheap stock | Insider buy · VQ cheap | rise | forward-only (journal) |
| I2 | Insiders selling after a run | Insider sell · Stretch high | fall | forward-only (journal) |

"VQ not expensive" (R5) = cheap or middle. In F5, "no VQ level" means outside the B2-VQ universe
(for example a loss-maker); such a stock still must pass the pool's liquidity rule.

## 4. Counting (rules 5, 6, 9, 13, 14 made exact)

* **Episode:** the first session a stock satisfies all of a type's levels after at least 20
  sessions without satisfying them. One episode per stock per type at a time; a new episode
  cannot start before the previous one's 12-week window has ended.
* **Outcome window:** from the next close after the episode's first session; 4 weeks = 20
  sessions, 12 weeks = 60 sessions.
* **Event:** rise = any close ≥ entry × 1.10 × (1 + round-trip cost); fall = any close ≤
  entry × 0.90 / (1 + round-trip cost); round-trip cost = 2 × (Law 153 schedule on EGP 1,000
  + Corwin–Schultz half-spread over the 20 sessions before entry). A type counts only its
  expected event.
* **Chance:** the episodes are grouped by the calendar month of entry; chance = mean of the
  monthly hit rates (rule 6). Range: 10,000 resamples of whole months (seed 20261114).
* **Usual chance (rule 9):** for each month with at least one episode of the type, the hit
  rate of the same event over the same window for every pool stock on that month's first
  session; averaged over the type's episode months with the same month weights.
* **Minimums (rule 3):** ≥ 30 episodes, ≥ 12 months, ≥ 10 stocks in the period, else
  "not enough evidence".
* **Window (rule 14):** both windows are counted in the build period; the type keeps the one
  with the larger (chance − usual). Both are ledger rows.

## 5. Periods and pass (rule 10)

Build 2019–2022 (episodes need 250 sessions of history, so in practice from about 2020),
check 2023–2024, final 2025 onward untouched until one run with C3. A type **qualifies** if
in build its chance − usual ≥ 10 points, and **passes** if in check its chance is within 10
points of build, ≥ 5 points above usual, and the 90% lower bound of (chance − usual) is > 0.
The final period is then reported once; a type that passes check but fails final is not used.

## 6. Ledger

On the C3 run: 10 types × 2 windows = **20 rows** in `trial_ledger.csv` (batch `cards_v1`),
plus the variants of C7 when they run. The forward-only types add no rows until they are
tested on their own journal.

## 7. What this cannot know

Price returns without dividends; listed companies only; about 6 usable years with few
independent market regimes (the 2022–2024 devaluation dominates). Rule 12 halves every edge
shown to the owner and caps chances at 80% for these reasons.
