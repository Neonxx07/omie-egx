# Paper portfolio v2: value on filed earnings (rules frozen 2026-11-08, awaiting the owner's approval)

**What it is.** A second live paper portfolio beside v1, on its own
append-only ledger (`egx_data/paper/value_filed_top10_v2.jsonl`), run by
the same engine (`trader.paper`) every night. **It does not start until the
owner approves this exact rule set** (its SHA-256 below); its first
formation is then the first run of the following calendar month, so v1 and
v2 hold over the same sessions and compare month by month.

**Why.** v1 ranks on EGX's own P/E, which does not say which year it uses
and mixes years across companies: LCSW ranked first in November on P/E 3.1
(FY2024); on its filed twelve months it is 9.0. The Egypt factor with the
strongest evidence, `ni_me` (t = 4.6, JKP 1997–2025), is defined on the
latest **filed** twelve months. v2 changes that one thing, so that v2 − v1
measures it, and repairs what had to change with it.

## The rules

Rendered from `trader.value_v2.RULES_V2` (the code is the record; a change
is a v3, never an edit):

| rule | v2 (frozen) | same as v1? |
|---|---|---|
| `benchmarks` | EGX 30 (price), EGX 70 EWI (price), T-bills at the CBE/IMF yield (gross) | yes |
| `costs` | broker order fees + EGX/MCDR/FRA pass-through + 2026 stamp duty, read 2026-10-27 | yes |
| `data_date` | T = the latest market session held (a trade date with >= 50 stock-info rows); only results forms announced on or before T are seen | **new** |
| `dividend_tax` | 0.1 | yes |
| `earnings` | trader.filed_earnings at T: filed trailing-twelve-month net profit, group basis first, never a group judged on its own-company accounts, fiscal year as the company files it, US-dollar forms at the CBE rate on T; not ranked if it cannot be built, is <= 0, or its latest period ended more than 400 days before T | **new** |
| `entry` | close of the first session after the day the formation was decided (never a close already known when it was decided); sells before buys | yes |
| `exclude` | any of: filed P/E below 3; the latest results period (announced within 200 days before T, group figure first) is a loss or below its own comparative; the latest fiscal year's profit is above 3x the median of the up to four profitable years before it, or follows losses in 2 or more of the 4 years before it; last trade 10 or more days before T; close 25% or more below the close at the start of the 60-session window; a corporate-action quarantine dated within that window | **changed** |
| `fewer_than_10` | the empty slots stay in cash until the next formation | **new** |
| `formation` | the first run in each calendar month, from T; the first formation is the first run in the calendar month after the owner's written approval of this rule set's SHA-256 | **changed** |
| `initial_capital_egp` | 100000.0 | yes |
| `min_adjustment` | a continuing position is resized only if the change exceeds 5% of its target | yes |
| `name` | value top 10 on filed earnings, monthly, equal weight | **changed** |
| `rank` | filed earnings yield = filed TTM net profit / EGX market cap at T, highest first | **changed** |
| `reported_also` | returns in US dollars at the CBE rate; the same sessions as v1 (paired comparison) | **new** |
| `share_change_applied_if` | listed-shares ratio x price ratio within [0.8, 1.25] | yes |
| `slots` | 10 | yes |
| `universe` | EGX stock-info securities at T with a market cap, last traded within 30 days of T; over the last 60 market sessions held up to T (all held if fewer): median daily value traded >= EGP 1m and traded on >= 80% of those sessions | **changed** |
| `untraded_sale` | sold at the close of the first session it trades | yes |
| `untraded_selection` | its slot stays in cash until the next formation | yes |
| `version` | 2 | **changed** |
| `weighting` | equal: a tenth of portfolio value per slot, shares and their costs within it, whole shares, rebalanced at every formation | yes |

SHA-256: `8d30a07d79cbf92690f64ecafd693a5b206b15108922386b29ed17298ea8c658`

## What changed from v1, and why only this

1. **Ranking on filed earnings** (`trader.filed_earnings`, corrected
   2026-11-07: every fiscal year, one basis, restatements, point in time).
2. **Not ranked without fresh filed twelve months or with a loss.** Nothing
   is estimated.
3. **Fixed windows** (60 sessions) for liquidity, the price-fall flag and
   corporate actions: v1's price-fall window ran from the first snapshot
   ever held and grows forever.
4. **Liquidity as Batch 2's pre-registered universe** (median value traded
   ≥ EGP 1m and traded on ≥ 80% of sessions): a stock that rarely trades
   gives paper fills no one could get.
5. **The P/E-below-3 flag is applied to the filed P/E.** It also guards the
   top of the list against a unit slip that would overstate profit.

**Deliberately not in v2** (each would confound the v1 comparison, or
lacks data today):

* *Leverage* (debt/equity vs sector): no balance sheets are held yet. A v3
  candidate once the statement reader exists, tested first in Batch 2.
* *Dividend paid in the last two years*: computable from stock-info's last
  pay date, but untested as a filter on EGX; registered as a Batch 2
  variant instead (addendum).
* *A sector cap*: see the risk below; tested historically before any live use.

## Known risks, said now

* **Bank concentration.** Today's would-be selection holds six banks of ten.
  Banks' P/Es are structurally low; the paired comparison with v1 and the
  equal-weighted universe will show whether that is value or a sector bet.
* **Short history.** 15 full market sessions of stock-info are held
  (capture began mid-October); the 60-session windows use all held until
  then.
* **Data exclusions are conservative.** 23 of 255 filers have no filed
  twelve months (forms that disagree by a unit, a missing prior-year form,
  a group's half-year not yet held); they are never ranked, so the screen
  can miss, but not invent, a cheap stock.

## If it ran today (illustration only, no returns looked at)

Data date 2026-11-04, the same stock-info the November v1 formation used:

| # | ticker | sector | P/E on filed earnings | EGX P/E |
|---|---|---|---|---|
| 1 | VLMR | Non-bank financial services | 3.0 | 4.03 |
| 2 | MOIL | Energy & Support Services | 3.2 | 5.02 |
| 3 | QNBE | Banks | 3.4 | 3.8 |
| 4 | EXPA | Banks | 3.4 | 4.11 |
| 5 | SAUD | Banks | 3.9 | 3.68 |
| 6 | BONY | Real Estate | 4.1 | 4.1 |
| 7 | CIEB | Banks | 4.1 | 4.07 |
| 8 | COMI | Banks | 5.2 | 5.24 |
| 9 | HDBK | Banks | 5.2 | 5.5 |
| 10 | ORWE | Textile & Durables | 5.3 | 7.34 |

169 ranked, 91 without a flag; data date 2026-11-04

Four of v1's November picks are not here, each for a filed reason: LCSW
(filed P/E 9.0; profit −22% in H1 2026), MASR (profit −20%), ELKA (filed
P/E 2.7; 2025 profit 3.3× its usual), EGBE (filed P/E 3.0).

## How the owner approves

Read the rules above; then, in a session, say "approve v2". The session runs
`tools/omie_paper.py --approve-v2 "<your words>"`, which records the
approval once, with the hash and the date, in
`egx_data/reference/owner_settings.json`. `tools/omie_paper.py --v2` shows
the state at any time. The nightly brief reports v2 beside v1, in EGP and
US dollars.
