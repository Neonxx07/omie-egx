# Batch 2 addendum 3: Mubasher data rules, fixed before the run (registered 2026-11-16)

**Written before any outcome is seen.** The whole-market Mubasher history is loaded (209
stocks, 341,136 sessions, 2019-01-02 → 2026-11-16). No portfolio return, group check or card
case has been computed. Addendum 2 §5 and cards_prereg §2 stay in force; this file fixes how
two of their data rules are applied, because the first check on the real data showed the rule
as built (task 015) could not work.

## What the data showed (no returns looked at)

* Task 015 flagged every session where implied shares (market value ÷ adjusted close) moved
  more than 1%: **2,912 steps in 200 of 209 stocks**, 8 explained. Applied literally, the
  quarantine would remove almost the whole market.
* Most are **one-day glitches in Mubasher's market value** that reverse the next session
  (2,717 sessions are more than 5% off their 10-session median; 1,749 flagged steps are
  undone by the next one). They are not price adjustments; the adjusted closes are unaffected.
* Lasting changes (10-session median after vs before, ≥ 5%) are much rarer: about 120 days
  in 72 stocks: share issues, or long market-value errors.
* 249 of 18,082 month-end market values (1.4%) are more than 5% off their 10-session median,
  enough to mis-rank a stock on E/P and CFO/P.

## The two rules

1. **Step (addendum 2 §5, task 015):** a session where implied shares change by ≥ 5% from the
   previous session **and** the 10-session median after (including that session) differs from
   the 10-session median before by ≥ 5%. One step per cluster (a flagged session within 10
   sessions of the last kept step is the same event). Matching to EGX corporate actions
   (± 3 sessions) and the quarantine of unexplained steps are unchanged.
   Code: `lasting_steps` in `tools/omie_mubasher_check_daily.py`.
2. **Market value M (addendum 2 §1, and the VQ feature of the cards):** M on a session =
   adjusted close × the median implied shares over the 10 sessions up to and including it
   (no later data). This removes one-day market-value glitches without moving a real price.
   Code: `clean_market_cap` in `trader.value_quality`, applied by `tools/omie_b2vq.py` and
   `tools/omie_cards_count.py` when they read `mubasher_daily`.

Nothing else changes: universe, scores, portfolio, costs, periods, gate, statistics and ledger
rows are as registered. The verdict will state this addendum.
