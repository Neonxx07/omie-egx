# Forward journal v1: R3 and F5, watch-only (C5, registered 2026-11-16)

**Written before any forward signal exists.** The journal file does not exist yet; no
session after 2026-11-16 has been seen. ADR 0054 §1 and §8. Nothing here is shown as an
action and nothing is traded. A change is a new version (`cards_forward_v2`), never an
edit.

## 1. What is tracked

* Types **R3 "Cheap pullback in an uptrend"** (expects rise) and **F5 "Speculative spike"**
  (expects fall), exactly as registered in `cards_prereg.md` §3 and computed by
  `trader.situations` (C2).
* Episodes as rule 5: the first session a pool stock is in the type after ≥ 20 of its
  sessions outside it, and not within 60 market sessions of that stock's last entry
  in the same type.
* Prices: Mubasher daily closes after `clean_market_cap` (addendum 3) and the bad-print
  rule of §4.

## 2. Events (one hash-chained line each, `egx_data/journal/cards_forward.jsonl`)

| event | written | holds |
|---|---|---|
| `signal` | the night of signal session *t* | version, type, expects, ISIN, ticker, session *t*, close at *t*, the feature levels, `written_at` (UTC), `on_time`, `rules_sha256` (of `situations.py`, `case_count.py`, `card_journal.py` and this file), `data_sha256` (of the input rows used) |
| `entry` | the night the next market session *t+1* is in the data | entry session, entry close, round-trip cost (rule 13: fees + 2 × half-spread from the 20 sessions ending at *t*) |
| `mark` | for h = 5, 20, 40, 60 market sessions after entry (1, 4, 8, 12 weeks), once session h + 1 is in the data | horizon close; gross and net return; lowest and highest close in the window; `rise_hit` (any confirmed close ≥ entry × 1.10 × (1 + cost)); `fall_hit` (any confirmed close ≤ entry × 0.90 ÷ (1 + cost)); `stale_sessions` (market sessions without a trade); benchmarks over the same sessions (§3) |
| `correction` | when a written line is found wrong | the `seq` it corrects, what and why. The original line stays. |

`on_time` is true only when no market session after *t* was in the data at writing.
**Late signals are kept but excluded from evaluation.** If the stock has no trade on a
horizon session, its last close is used and counted in `stale_sessions`. If it has no trade
for 60 market sessions, the mark says `no_trade` and uses the last close.

## 3. Benchmarks in every mark (ADR 0054 §5)

* **T-bills:** the 91-day yield in force at entry (`reference/tbill_91d.csv`), accrued
  simply over the calendar days.
* **EGX30:** CASE30 price-index return over the same sessions; null with the reason if the
  index is not loaded for those days (audit A10).
* **Equal-weight pool:** the average close-to-close return of every pool stock at *t*,
  entry *t+1* to the same horizon.
* **Same-day usual:** the share of those pool stocks with `rise_hit` and `fall_hit` under
  the same rule and costs. This replaces the month-start usual chance (audit B10).

All benchmark returns are price-only until dividends exist (audit A6); every report says so.

## 4. Bad-print rule (audit A3)

A close that moves ≥ 10% from the previous close and is back within 3% of that previous
close at the next session is a bad print. For all marks it is replaced by the previous
close. This is why a mark waits for session h + 1.

## 5. Evaluation, fixed now

* **Primary horizon: 12 weeks (60 sessions) for both types.** 1, 4 and 8 weeks are
  reported and not tested.
* **First review:** when a type has ≥ 30 on-time entries matured at 12 weeks, in ≥ 12
  distinct entry months, and not before 2027-11-16. Then once a year in January
  (rule 21).
* **Pass**, all three at the review:
  1. The month-averaged hit rate (`rise_hit` for R3, `fall_hit` for F5) is ≥ 5 points above
     the month-averaged same-day usual, with the 90% month-bootstrap lower bound of the
     difference above 0 (10,000 draws, seed 20261116).
  2. Direction: R3's mean net 12-week return minus T-bill accrual is above 0 with a 90%
     month-bootstrap lower bound above 0. F5's median 12-week return is below the
     equal-weight pool's over the same entries, with a 90% lower bound of the shortfall
     above 0.
  3. Holm across the two types: the smaller one-sided p-value must be below 0.025, the
     other below 0.05.
* A pass makes the type eligible to be registered as a card version; under ADR 0054 §8 it
  is also the forward record that version needs. A fail is recorded and tracking goes on.
* At the review, 2 rows go into `trial_ledger.csv` (one per type, primary horizon only).

## 6. What the owner sees

One line in the brief: "Forward journal: R3 n open, m matured; F5 n open, m matured. Nothing
to act on." Matured entries are listed in `egx_data/cards/forward_YYYY-MM-DD.md` with their
numbers. No chance is printed before the first review.
