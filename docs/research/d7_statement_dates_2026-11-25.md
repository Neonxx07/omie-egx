# D7: when each company-year became public (2026-11-25)

Plan (audit A8, `d1_c5_foundation_2026-11-18.md` §6): store each statement's publication day
from EGX's disclosure, not the fiscal period end; where none is found, the stock's own longest
past lag, or the market's p97 (registered as an addendum).

## What was found

`silver/fundamentals_annual` (built 2026-11-14 by `tools/omie_combine.py`): 1,866 company-years,
1,253 dated by an EGX results announcement, **613 by fiscal-year end + 100 days**
(`fallback_100d`; `value_quality.known_date` reads it as + 120).

1. **The archive has grown since.** Rebuilt today on the same code (scratch, not written):
   1,987 rows, 1,451 EGX-dated, 536 fallback; 126 dates change (101 earlier, 25 later), no
   figure changes. INFI 2016, announced 2017-03-12, now matches.
2. **The flat lag is too short.** On real announcements the lag is median 63 days, p90 107,
   p97 140, max 517; **12.6% come later than 100 days.**
3. **Every row is labelled 31 December, but 415 of the 536 fallback rows belong to companies
   whose fiscal year ends in another month** (by EGX's own full-year periods: June 379 of the
   first count, then August, March, January). For those, EGX's announcement for a period ending
   31 December is a half-year, so nothing matched. Where the row's net income could be tied to
   an EGX full-year profit (within 190 days), **24 of 28 times it was the year ending the
   following June**, published months after the 100-day date. Example: WKOL "2024-12-31" is
   the year to June 2025, published 2025-10-08, used from 2025-04-10 under the current rule.
   So these rows were most likely used before they were public: a larger look-ahead than the
   audit's 7% estimate, in every test that reads fundamentals (R1, R2, R3, R5, F1, F2, F4,
   B2-VQ, the paper portfolio's value screen, and the forward journal's inputs).

## The rule (registered 2026-11-25 as addendum 2, applied)

`trader.known_at_d7` (test `packages/trader/tests/test_known_at_d7.py`) adds
`known_at_d7` / `known_at_source_d7` beside the existing columns:

| source | rows today | rule |
|---|---|---|
| egx_announcement | 1,451 | EGX's results announcement for the period (unchanged) |
| egx_profit_match | 28 | net income equals an EGX full-year profit within 190 days: that announcement's day |
| own_lag | 93 | December-year company: label + max(its longest earlier lag, market p97 = 140 days) |
| unknown_fiscal_year | 415 | other fiscal year, no match: **no date, never used** |

Back-test of the December lag on 1,446 real December-year announcements, each using only
earlier years: earlier than the true publication on 36 (2.5%), against 182 (12.6%) for 100 days.

The cost: 415 company-years (21%) leave the fundamentals features, mostly June-year companies.
The addendum is `docs/research/atlas/cards_forward_v1_addendum2_known_at.md`; it changes
the forward journal's inputs and was registered by the owner on 2026-11-25 (before any signal).

## Applied

The live table is rebuilt with the rule (1,572 rows, 415 excluded); replay PASS (see the C5
validation doc).

## Not done

* A9 (EGX profit mismatches: 331 then, 387 on the rebuild) is not re-checked yet; the fiscal-year
  labels found here are a likely cause for part of it, and are the next step.
* Past results (C3, pilots, B2-VQ) are not re-scored; a re-run is a new registered test.
