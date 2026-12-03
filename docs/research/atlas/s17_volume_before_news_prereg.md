# S17: does unusual volume come before EGX news? (preregistered 2026-11-28)

Owner request 2026-11-28: "high, fast-moving volume trades are faster than news; track this,
then watch the news". This file is fixed **before any count**. The tool is
`tools/omie_s17_volume_news.py`; its first run is the only run of v1.

## Question

When a stock trades far above its usual volume, (a) is an EGX results announcement more likely
in the next sessions than on an ordinary day, and (b) does the price keep moving after costs?
If both hold, step 2 (an intraday watcher, alerts only) is worth building; if not, it is not.

## Data (all on this laptop, no new requests)

* Prices and volume: `silver/mubasher_daily` (split-adjusted closes, volume, high, low),
  2020-02-01 → the last held session. Survivors only (D4: 32 leavers since 2020 have no prices).
* News: EGX **results announcements** (`silver/statement_announcements`, shape `results`,
  timestamp `announced_at`): the only EGX disclosure section held complete for the whole
  window (other sections start 2022 or 2026 and would bias the count). Day = the Cairo
  calendar day of `announced_at`; an announcement on a non-session day counts on the next session.
* D2 bad prints: a session D2 marks `corrected` is never a spike day.

## Definitions

* **Usual volume:** median volume of the 20 sessions before day t (t excluded), needing at least
  15 sessions with volume > 0 among them.
* **Spike day t:** volume ≥ 5 × usual volume, turnover on t ≥ EGP 100,000, close and previous
  close present. After a spike, the same stock cannot spike again for 10 sessions (one event per
  cluster).
* **News within k:** a results announcement for the stock on sessions t+1 … t+k (k = 1, 5).
  A spike on the announcement day itself is excluded from (a) (that is reaction, not lead).
* **Usual chance:** the same rate over all eligible non-spike stock-days in the same
  calendar month (results seasons differ), weighted to the spikes' month mix.
* **Lift** = rate after spikes / usual chance.
* **Direction:** sign of the spike day's close-to-close return (up / down); a 0 return is dropped
  from (b).
* **Outcome (b):** return from the close of t+1 (what a nightly system could do) to the close of
  t+1+h, h = 5 and 20 sessions, in the spike's direction (a down spike is scored as a short
  would be, as information; OMIE does not short), minus the round-trip cost
  (`case_count.round_trip_cost` over the 20 sessions to t). Also reported, not judged: from the
  close of t (an intraday watcher's best case).

## Inference

Month-block bootstrap (2,000 draws, seed 17) of the spike events: 95% intervals for the lift
(k = 5) and for the mean net outcome per direction and horizon.

## Pass rule (all of):

1. Lift (k = 5) ≥ 1.5 with the interval's lower bound above 1.0;
2. For at least one direction, mean net outcome at h = 5 or h = 20 above 0 with the lower bound
   above 0;
3. Both hold in each half: 2020-02 → 2022-12 and 2023-01 → end (same direction and horizon in
   both halves for rule 2).

Pass → step 2 is designed and registered (intraday watch, alerts to the journal, no orders).
Fail → recorded; step 2 is not built on this evidence. Two tests in the ledger: (a) and (b).

## Limits stated now

Survivors only; daily data cannot see intraday timing; results announcements are partly
scheduled (deadline seasons), which the month-matched usual chance is meant to absorb; other news
(deals, legal, ownership) is not counted until those sections are complete.
