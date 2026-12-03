# C5 forward journal v1: implementation and validation (2026-11-17)

Implements `cards_forward_v1_prereg.md` without changing it. Watch-only: nothing is shown
as an action, nothing is traded; money stays in T-bills (ADR 0054 §7).

## What runs

| Piece | File | Notes |
|---|---|---|
| Events, chain, scoring | `trader/card_journal.py` (task 019, DeepSeek; reviewed) | signal / entry / mark, hash chain as ADR 0049 |
| Price history | `trader/eod_join.py` | Mubasher to the junction, EGX end of day after it, EGX ex-date factors ≥ 5%, unverifiable adjustment → 60-session quarantine |
| Nightly runner | `tools/omie_cards_forward.py` | signals from 2026-11-17 on (the session after registration); `rules_sha256`, `data_sha256`; benchmark notes |
| Schedule | `com.omie.prices.nightly` hourly 18:45–09:45 + at login; also in the 18:15 Eye | runs the journal only when a new session is held |
| Validation | `tools/omie_cards_forward_replay.py` | night-by-night replay into a separate `REPLAY_*` journal |

Journal: `egx_data/journal/cards_forward.jsonl` (created with its first event). Sample
records (private, EGX-derived prices): `egx_data/research/forward_replay/SAMPLES.md`.

Record fields — signal: version, type, expects, isin, ticker, session, close, features,
on_time, rules_sha256, data_sha256, written_at. Entry: signal_seq, session, close, cost,
status (`ok` / `no_trade`). Mark: entry_seq, horizon (5/20/40/60), session, close, gross,
net, low, high, rise_hit, fall_hit, stale_sessions, tbill, egx30 (+ note when missing),
pool_ew, usual_rise, usual_fall. Every line: seq, prev, hash.

## Guarantees and how each is checked

* **Recorded before the outcome.** A signal is written the night of its session; `on_time`
  is false when a later session was already held, and late signals are never evaluated.
  An entry is the next session's close; a mark waits for the session after its horizon.
* **No look-ahead.** Final replay 2026-09-15 → 2026-11-16 (44 nights, each in its own
  process with every input cut at that night, as the live job runs; 3.5 minutes): 16
  signals (R3 11, F5 5), 16 entries, 19 marks, 0 late. Signals recorded night by night =
  signals of one all-data run; all 19 marks recomputed with all data have identical
  values; every mark was written after the session following its horizon; every entry is
  the session after its signal; all 16 signals carry `rules_sha256` and `data_sha256`;
  the 8 marks without EGX30 say why. RESULT PASS
  (`egx_data/research/forward_replay/REPLAY_20261117T095210.jsonl`).
* **Idempotent.** Re-running a night writes nothing (checked by the replay); a signal is
  never re-signalled; an entry or mark is never written twice.
* **History preserved.** Append-only, hash-chained, file mode 0600; a broken chain stops
  all writing. Price rows are never overwritten (ADR 0057).
* **Signal performance apart from portfolio performance.** The journal holds per-signal
  marks against T-bills, EGX30, the equal-weight pool and the same-day usual; the paper
  portfolio ledgers are separate files and untouched.
* **Missing or invalid data is explicit.** No trade on the entry session → wait; 60
  sessions → `no_trade`, no close. A missing horizon close → last close and
  `stale_sessions`. Bad prints (prereg §4) replaced before marks. Recovered close-only
  values (a missed capture) are never used as prices. A stock whose split cannot be
  verified is quarantined.

## Bug found by the validation, fixed

The first replay FAILED: one R3 signal appeared night by night on 2026-10-15, but on
2026-10-29 in the all-data run. Cause: C2 (`situations`) took the latest session held in a
month as its month-end, so a mid-month run ranked VQ on a day the history never would —
a live/backtest mismatch against prereg rule "VQ at the last month-end ≤ d". Fixed with
`situations.month_ends` (a month-end only once the month is over). Proof the registered
results are unaffected: all 165,618 situation rows to 2026-10-31 are identical before and
after the fix (C3 used finished months only). The failing replay journal is kept.
Remaining live/backtest difference: when a holiday falls on a month's last Sunday–Thursday,
the live run learns the month-end one session late.

## Speed fix (device rule)

A later replay ran for hours: `situations.price_features` sorted a 250-session turnover
window in Python for each of ~341,000 stock-sessions, normally ~13 s a night, and up to
~2,000 s when the Mac was swapping (1.3 GB swap in use). The replay was stopped. The three
rolling windows (200- and 50-session averages, 20/250-session medians) now run in polars;
the output is identical on all 167,285 situation rows, and a full situations run takes ~7 s. The
slowdown also came from running many nights inside one long process (memory kept
growing while the Mac swapped); the replay now runs each night in a fresh process with a
180-second limit, as the live job already does (one night per process, ~9 s).

## Owner-visible output

One line in the nightly brief: "Forward journal: R3 n open, m matured; F5 n open,
m matured. Nothing to act on." Nightly detail in `egx_data/cards/forward_YYYY-MM-DD.md`.
No chance is printed before the first review (≥ 30 matured on-time entries in ≥ 12
months, not before 2027-11-16).

## Addendum 1 validation (2026-11-22)

Bad-print rule v2 (`cards_forward_v1_addendum1_badprint.md`), with the D3 tickers loaded
and the D6/D8 mark fields: replay 2026-09-15 → 2026-11-19, 47 nights, each in its own
process: 16 signals (all `cards_forward_v1.1`), 16 entries, 25 marks; all 25 marks
recomputed with all data have identical values (including `egx30_tr`, `net_egp`); every
mark records the rule (`v2 (addendum 1)`), `d2_file` and `d2_sha256`; idempotent; chain
intact. **RESULT PASS** (`egx_data/research/forward_replay/REPLAY_20261122T120134.jsonl`).
An earlier attempt the same day was stopped and is not evidence: the D3 load changed the
data while it ran, and the Mac was swapping.

## Addendum 2 validation (2026-11-25)

Addendum 2 (D7 `known_at`) registered by the owner on 2026-11-25 with 0 signals in the live
journal. `fundamentals_annual` rebuilt by `tools/omie_combine.py`: 1,572 dated company-years
(1,451 EGX announcement, 28 profit match, 93 own lag), 415 moved to
`fundamentals_annual_excluded.parquet`; the 2026-11-14 table is backed up in the session
scratchpad. Night-by-night replay 2026-09-15 → 2026-11-24 (`REPLAY_20261125T021602.jsonl`):
50 nights, 13 signals (all `cards_forward_v1.2`), 13 entries, 22 marks, every mark identical
when recomputed with all data, hash chain intact. **PASS.** Fewer signals than the addendum 1
replay (16) because rows that were dated before they were public no longer feed the features.
